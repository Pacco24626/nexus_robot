"""Il robot visto da Home Assistant: collegamento, valori, comandi, ricordi.

Un compito in sottofondo tiene aperto il collegamento locale: lo apre, chiede
tutti i DP, poi manda un battito ogni ``BATTITO`` secondi e riceve quello che
il robot spinge da solo. Se cade, si ricollega con attese crescenti; dopo
alcuni fallimenti riascolta gli annunci per vedere se il robot ha cambiato
indirizzo, e se si' aggiorna la voce di configurazione.

I «ricordi» (campioni del contatore di lavoro per la stima dei ricambi, ora
dell'ultima pulizia, ora dell'ultimo dato ricevuto) stanno in uno Store, cosi'
sopravvivono ai riavvii.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logica
from .const import (
    BATTITO,
    CODICI_GREZZI,
    CONF_CHIAVE,
    CONF_HOST,
    CONF_ID,
    CONF_MAPPA,
    CONF_NOME,
    CONF_PRODOTTO,
    DOMAIN,
    DURATA_COLLEGAMENTO_BUONO,
    FALLIMENTI_PRIMA_DI_CERCARE,
    RICAMBI,
    SILENZIO_MASSIMO,
    TOLLERANZA_DISCONNESSIONE,
)
from .protocollo import ChiaveSbagliata, ConnessioneTuya, ErroreTuya, ascolta_annunci

_LOGGER = logging.getLogger(__name__)

VERSIONE_STORE = 1


def store_dei_ricordi(hass: HomeAssistant, entry_id: str) -> Store[dict]:
    """Lo Store dei ricordi di una voce (campioni, ultima pulizia)."""
    return Store(hass, VERSIONE_STORE, f"{DOMAIN}.{entry_id}")


class Robot:
    """Stato e comandi di un robot."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.dev_id: str = entry.data[CONF_ID]
        self.nome: str = entry.data.get(CONF_NOME) or "Robot"
        self.prodotto: str | None = entry.data.get(CONF_PRODOTTO)
        self.mappa = logica.mappa_completa(entry.data.get(CONF_MAPPA))
        self._dp_codice = {riga["dp"]: codice for codice, riga in self.mappa.items()}
        self.valori: dict[str, Any] = {}
        self.ultimo_dato: datetime | None = None
        self.collegato = False
        self._perso_da: float | None = None
        self._conn: ConnessioneTuya | None = None
        self._compito: asyncio.Task | None = None
        self._ascoltatori: set[Callable[[], None]] = set()
        self._annulla_tolleranza: CALLBACK_TYPE | None = None
        self._store = store_dei_ricordi(hass, entry.entry_id)
        self.ricordi: dict[str, Any] = {
            "campioni": {}, "ultima_pulizia": None, "unita_campioni": None, "ultimo_dato": None,
        }

    # -- ciclo di vita -------------------------------------------------------------
    async def async_start(self) -> None:
        dati = await self._store.async_load()
        if isinstance(dati, dict):
            self.ricordi.update(dati)
        # I campioni sono in minuti, convertiti con l'unita' della mappa di allora:
        # se la mappa ora dichiara un'altra unita' (voce aggiornata dall'app), i
        # vecchi non sono confrontabili con i nuovi e si riparte.
        unita = self.mappa.get("total_clean_time", {}).get("unita")
        if self.ricordi.get("campioni") and self.ricordi.get("unita_campioni") != unita:
            self.ricordi["campioni"] = {}
        self.ricordi["unita_campioni"] = unita

        # Allo spegnimento di Home Assistant le voci non vengono scaricate:
        # l'ora dell'ultimo dato si salva qui, nella scrittura finale.
        @callback
        def _allo_spegnimento(_evento: Event) -> None:
            self._store.async_delay_save(self._da_salvare, 0)

        self.entry.async_on_unload(self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _allo_spegnimento))
        self._compito = self.entry.async_create_background_task(
            self.hass, self._ciclo(), f"{DOMAIN} {self.nome}"
        )

    async def async_stop(self) -> None:
        if self._compito:
            self._compito.cancel()
            try:
                await self._compito
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - si chiude comunque tutto il resto
                _LOGGER.exception("%s: il collegamento si era fermato con un errore", self.nome)
        if self._conn:
            await self._conn.chiudi()
        if self._annulla_tolleranza:
            self._annulla_tolleranza()
        await self._store.async_save(self._da_salvare())

    @property
    def host(self) -> str:
        return self.entry.data[CONF_HOST]

    @property
    def disponibile(self) -> bool:
        """Collegato, o scollegato da meno di ``TOLLERANZA_DISCONNESSIONE`` secondi."""
        if self.collegato:
            return True
        return self._perso_da is not None and time.monotonic() - self._perso_da < TOLLERANZA_DISCONNESSIONE

    # -- ascoltatori ---------------------------------------------------------------
    @callback
    def ascolta(self, funzione: Callable[[], None]) -> Callable[[], None]:
        self._ascoltatori.add(funzione)

        @callback
        def _togli() -> None:
            self._ascoltatori.discard(funzione)

        return _togli

    @callback
    def _avvisa(self) -> None:
        for funzione in list(self._ascoltatori):
            funzione()

    # -- collegamento --------------------------------------------------------------
    async def _ciclo(self) -> None:
        attesa = 5.0
        fallimenti = 0
        chiave_avvisata = False
        while True:
            chiuso = asyncio.Event()
            conn = ConnessioneTuya(
                self.dev_id,
                self.host,
                self.entry.data[CONF_CHIAVE],
                su_dati=self._su_dati,
                su_chiusura=lambda _err: chiuso.set(),
            )
            collegato_da: float | None = None
            try:
                await conn.apri()
                self._conn = conn
                dps = await conn.chiedi_stato()
                if not dps:
                    raise ErroreTuya("il robot ha risposto senza dati")
                self._su_dati(dps)
                self._segna_collegato(True)
                collegato_da = time.monotonic()
                fallimenti = 0
                chiave_avvisata = False
                await self._mantieni(conn, chiuso)
            except ChiaveSbagliata as err:
                # Succede se il robot e' stato riassociato all'app: la chiave cambia.
                if not chiave_avvisata:
                    chiave_avvisata = True
                    _LOGGER.warning(
                        "%s risponde ma non con questa chiave locale (%s): se l'hai riassociato all'app, "
                        "ricollegalo dalla notifica di Home Assistant o aggiorna la chiave dalle opzioni",
                        self.nome, err,
                    )
                    self.entry.async_start_reauth(self.hass)
            except ErroreTuya as err:
                _LOGGER.debug("%s: collegamento con %s non riuscito o caduto: %s", self.nome, self.host, err)
            except Exception:  # noqa: BLE001 - il ciclo non deve morire
                _LOGGER.exception("%s: errore inatteso nel collegamento", self.nome)
            finally:
                self._conn = None
                await conn.chiudi()
                self._segna_collegato(False)
            if collegato_da is not None and time.monotonic() - collegato_da > DURATA_COLLEGAMENTO_BUONO:
                # e' caduto un collegamento che reggeva: si riparte dall'attesa breve
                attesa = 5.0
            fallimenti += 1
            if fallimenti >= FALLIMENTI_PRIMA_DI_CERCARE:
                # A ogni giro fallito: se il robot torna in rete piu' tardi con un
                # altro indirizzo (blackout, router riavviato), lo si ritrova.
                try:
                    await self._cerca_nuovo_indirizzo()
                except Exception:  # noqa: BLE001 - il ciclo non deve morire
                    _LOGGER.exception("%s: ricerca del nuovo indirizzo non riuscita", self.nome)
            await asyncio.sleep(attesa)
            attesa = min(attesa * 2, 60.0)

    async def _mantieni(self, conn: ConnessioneTuya, chiuso: asyncio.Event) -> None:
        """Battito ogni BATTITO secondi finche' il collegamento regge.

        Un battito senza risposta da solo non fa cadere il collegamento: cade se
        il robot lo chiude o se non manda niente per SILENZIO_MASSIMO secondi.
        Le attese si accorciano verso la scadenza, cosi' il silenzio si vede in
        tempo e non al giro dopo.
        """
        while True:
            rimasto = SILENZIO_MASSIMO - (time.monotonic() - conn.ultimo_dato)
            try:
                await asyncio.wait_for(chiuso.wait(), max(0.5, min(BATTITO, rimasto)))
                raise ErroreTuya("collegamento chiuso dal robot")
            except TimeoutError:
                pass
            rimasto = SILENZIO_MASSIMO - (time.monotonic() - conn.ultimo_dato)
            if rimasto <= 0:
                raise ErroreTuya("nessun dato dal robot da troppo tempo")
            try:
                await conn.battito(attesa=max(0.5, min(6.0, rimasto)))
            except ErroreTuya:
                if not conn.aperta:
                    raise
                _LOGGER.debug("%s: battito senza risposta", self.nome)

    @callback
    def _segna_collegato(self, collegato: bool) -> None:
        if collegato == self.collegato:
            return
        self.collegato = collegato
        if self._annulla_tolleranza:
            self._annulla_tolleranza()
            self._annulla_tolleranza = None
        if collegato:
            self._perso_da = None
            _LOGGER.info("%s collegato in rete locale (%s)", self.nome, self.host)
        else:
            self._perso_da = time.monotonic()
            _LOGGER.info("%s scollegato: provo a ricollegarmi", self.nome)

            @callback
            def _scaduta(_ora: Any) -> None:
                self._annulla_tolleranza = None
                # da qui il robot e' «fuori rete»: l'ora dell'ultimo dato si
                # salva subito, cosi' resta giusta anche se HA si interrompe
                self._store.async_delay_save(self._da_salvare, 5)
                self._avvisa()

            self._annulla_tolleranza = async_call_later(self.hass, TOLLERANZA_DISCONNESSIONE + 1, _scaduta)
        self._avvisa()

    async def _cerca_nuovo_indirizzo(self) -> None:
        annunci = await ascolta_annunci(8, cerca_id=self.dev_id)
        annuncio = annunci.get(self.dev_id)
        nuovo = annuncio.get("ip") if annuncio else None
        if nuovo and nuovo != self.host:
            _LOGGER.warning("%s ha cambiato indirizzo: %s -> %s", self.nome, self.host, nuovo)
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, CONF_HOST: nuovo})

    # -- dati ----------------------------------------------------------------------
    @callback
    def _su_dati(self, dps: dict[str, Any]) -> None:
        cambiati: set[str] = set()
        for dp, grezzo in dps.items():
            codice = self._dp_codice.get(dp, f"dp_{dp}")
            valore = logica.converti(self.mappa.get(codice, {}), grezzo)
            if self.valori.get(codice) != valore:
                vecchio = self.valori.get(codice)
                self.valori[codice] = valore
                cambiati.add(codice)
                self._ricorda(codice, vecchio, valore)
        self.ultimo_dato = dt_util.utcnow()
        # Ridisegna solo per i DP che le entita' usano: non per i grezzi ne' per
        # quelli fuori mappa (dp_NN), che nessuna entita' mostra.
        if any(c in self.mappa and c not in CODICI_GREZZI for c in cambiati):
            self._avvisa()

    @callback
    def _ricorda(self, codice: str, vecchio: Any, nuovo: Any) -> None:
        """Tiene i campioni per la stima e l'ora dell'ultima pulizia."""
        if codice == "total_clean_time" and isinstance(nuovo, (int, float)) and not isinstance(nuovo, bool):
            minuti = logica.in_minuti(nuovo, self.mappa.get(codice, {}).get("unita"))
            oggi = dt_util.now().date()
            campioni = dict(self.ricordi.get("campioni") or {})
            campioni[oggi.isoformat()] = minuti
            self.ricordi["campioni"] = logica.pota_campioni(campioni, oggi)
            self._store.async_delay_save(self._da_salvare, 60)
        elif codice == "total_clean_count" and isinstance(vecchio, int) and isinstance(nuovo, int) and nuovo > vecchio:
            self.ricordi["ultima_pulizia"] = dt_util.utcnow().isoformat()
            self._store.async_delay_save(self._da_salvare, 5)

    def valore(self, codice: str) -> Any:
        return self.valori.get(codice)

    def ha(self, codice: str) -> bool:
        return codice in self.mappa

    # -- grandezze ricavate --------------------------------------------------------
    @property
    def attivita(self) -> str | None:
        return logica.attivita(self.valore("status"), self.valore("fault"))

    @property
    def avvisi(self) -> list[str]:
        return logica.avvisi(self.valore("fault"), self.mappa.get("fault", {}).get("etichette"))

    @property
    def avviso(self) -> str:
        """Il primo avviso acceso, «nessuno», o «sconosciuto» per un bit senza nome."""
        return logica.avviso_principale(self.valore("fault"), self.mappa.get("fault", {}).get("etichette"))

    @property
    def ritmo(self) -> float | None:
        return logica.ritmo_giornaliero(self.ricordi.get("campioni") or {}, dt_util.now().date())

    def ricambio(self, codice: str) -> dict[str, Any]:
        """Percentuale, minuti residui e stima di un ricambio."""
        riga = self.mappa.get(codice, {})
        residuo = self.valore(codice)
        massimo = riga.get("max")
        unita = riga.get("unita")
        # i minuti in minuti davvero, anche se il robot conta in ore o secondi
        residuo_minuti = logica.in_minuti(residuo, unita)
        totali_minuti = logica.in_minuti(massimo, unita)
        return {
            "percentuale": logica.percentuale(residuo, massimo),
            "minuti_residui": round(residuo_minuti) if residuo_minuti is not None else None,
            "minuti_totali": round(totali_minuti) if totali_minuti is not None else None,
            "giorni_stimati": logica.giorni_rimasti(residuo_minuti, self.ritmo),
            "chiave": RICAMBI[codice][0],
        }

    @property
    def ultima_pulizia(self) -> datetime | None:
        testo = self.ricordi.get("ultima_pulizia")
        return dt_util.parse_datetime(testo) if testo else None

    @callback
    def _da_salvare(self) -> dict[str, Any]:
        """I ricordi da scrivere, con l'ora dell'ultimo dato aggiornata.

        Lo Store la chiama al momento di scrivere. Se in questo avvio il robot
        non ha mai risposto resta l'ora salvata prima: e' ancora la piu' recente
        che si conosca.
        """
        if self.ultimo_dato is not None:
            self.ricordi["ultimo_dato"] = self.ultimo_dato.isoformat()
        return self.ricordi

    @property
    def fuori_rete_dal(self) -> datetime | None:
        """Da quando il robot non risponde (l'ora del suo ultimo dato); None se risponde.

        Diverso dal last_changed dell'aspirapolvere, che dopo un riavvio di Home
        Assistant diventa l'ora del riavvio.
        """
        if self.disponibile:
            return None
        if self.ultimo_dato is not None:
            return self.ultimo_dato
        testo = self.ricordi.get("ultimo_dato")
        return dt_util.parse_datetime(testo) if testo else None

    # -- comandi -------------------------------------------------------------------
    async def manda(self, **codici: Any) -> None:
        """Manda uno o piu' DP per codice: ``await robot.manda(pause=True)``."""
        dps: dict[str, Any] = {}
        for codice, valore in codici.items():
            riga = self.mappa.get(codice)
            if riga is None:
                raise HomeAssistantError(f"{self.nome} non ha il comando «{codice}»")
            dps[riga["dp"]] = logica.grezzo(riga, valore)
        await self.manda_dp(dps)

    async def manda_dp(self, dps: dict[str, Any]) -> None:
        """Manda DP per numero, cosi' come sono."""
        conn = self._conn
        if conn is None or not self.collegato:
            raise HomeAssistantError(f"{self.nome} non e' raggiungibile in rete locale")
        try:
            await conn.manda_dp(dps)
        except ErroreTuya as err:
            raise HomeAssistantError(f"{self.nome} non ha accettato il comando: {err}") from err
