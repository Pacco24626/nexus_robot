"""Configurazione: con l'app Smart Life (codice QR) o a mano.

Con l'app si fa una volta sola il login a codice QR, lo stesso dell'integrazione
Tuya di Home Assistant: serve solo a leggere la chiave locale del robot e la sua
mappa dei dati. Il login non viene conservato: dopo, tutto passa dalla rete di
casa. L'indirizzo IP lo si trova ascoltando gli annunci che il robot manda da
solo; se non arriva, lo si chiede.

Se il robot viene riassociato all'app la chiave cambia: l'integrazione se ne
accorge e chiede di ricollegarlo (stessi passi, con l'app o scrivendo la
chiave). Rifare il collegamento con l'app su un robot gia' aggiunto aggiorna
chiave e mappa invece di fermarsi.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

try:
    from tuya_sharing import LoginControl, Manager
except ImportError:  # senza la libreria del cloud restano la via a mano e le voci gia' fatte
    LoginControl = Manager = None  # type: ignore[assignment,misc]

from homeassistant.config_entries import (
    SOURCE_IGNORE,
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CHIAVE,
    CONF_CODICE_UTENTE,
    CONF_HOST,
    CONF_ID,
    CONF_MAPPA,
    CONF_NOME,
    CONF_PRODOTTO,
    CONF_VERSIONE,
    DOMAIN,
    MAPPA_STANDARD,
)
from .logica import mappa_compatibile, mappa_da_cloud, mappa_ridotta
from .protocollo import VERSIONE, ChiaveSbagliata, ConnessioneTuya, ErroreTuya, ascolta_annunci

_LOGGER = logging.getLogger(__name__)

# Lo stesso client del login a codice QR dell'integrazione Tuya di Home Assistant.
TUYA_CLIENT_ID = "HA_3y9q4ak7g4ephrvke"
TUYA_SCHEMA = "haauthorize"
CATEGORIA_ROBOT = "sd"

_TESTO = selector.TextSelector()
_SEGRETO = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


async def prova_collegamento(dev_id: str, host: str, chiave: str) -> tuple[str | None, dict[str, Any]]:
    """(None, DP) se il robot risponde con quella chiave, altrimenti (chiave d'errore, {}).

    I DP sono tutti quelli arrivati durante la prova, non solo la prima risposta:
    un dato spinto dal robot proprio in quel momento puo' chiudere la richiesta
    di stato al posto della risposta completa. Se manca lo stato, si chiede ancora.
    """
    visti: dict[str, Any] = {}
    try:
        conn = ConnessioneTuya(dev_id, host, chiave, su_dati=visti.update)
    except ValueError:
        return "chiave_formato", {}
    try:
        await conn.apri()
        await conn.chiedi_stato()
        if MAPPA_STANDARD["status"]["dp"] not in visti:
            await conn.chiedi_stato()
    except ChiaveSbagliata:
        return "chiave_sbagliata", {}
    except ErroreTuya as err:
        if visti:  # la seconda richiesta non e' andata, ma i dati della prima ci sono
            return None, visti
        _LOGGER.debug("Prova di collegamento con %s non riuscita: %s", host, err)
        return "non_raggiungibile", {}
    finally:
        await conn.chiudi()
    return (None, visti) if visti else ("nessun_dato", {})


class NexusRobotConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._login: LoginControl | None = None
        self._codice_utente = ""
        self._qr = ""
        self._robot: dict[str, dict[str, Any]] = {}
        self._scelto: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NexusRobotOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        voci = ["app", "manuale"] if LoginControl is not None else ["manuale"]
        return self.async_show_menu(step_id="user", menu_options=voci)

    # -- la chiave e' cambiata ---------------------------------------------------------
    def _voce_da_ricollegare(self) -> ConfigEntry:
        voce = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        assert voce is not None
        return voce

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="reauth_confirm",
            menu_options=["app", "chiave"] if LoginControl is not None else ["chiave"],
            description_placeholders={"nome": self._voce_da_ricollegare().title},
        )

    async def async_step_chiave(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ricollegamento scrivendo la chiave nuova (e l'indirizzo, se e' cambiato)."""
        voce = self._voce_da_ricollegare()
        errori: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            chiave = user_input[CONF_CHIAVE].strip()
            errore, _dps = await prova_collegamento(voce.data[CONF_ID], host, chiave)
            if errore is None:
                self.hass.config_entries.async_update_entry(voce, data={**voce.data, CONF_HOST: host, CONF_CHIAVE: chiave})
                return self.async_abort(reason="reauth_successful")
            errori["base"] = errore
        return self.async_show_form(
            step_id="chiave",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=voce.data[CONF_HOST]): _TESTO,
                    vol.Required(CONF_CHIAVE): _SEGRETO,
                }
            ),
            errors=errori,
            description_placeholders={"nome": voce.title},
        )

    # -- con l'app -------------------------------------------------------------------
    async def async_step_app(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        segnaposto = {"msg": ""}
        if user_input is not None:
            self._codice_utente = user_input[CONF_CODICE_UTENTE].strip()
            risposta = await self._chiedi_qr()
            if risposta is None:
                return await self.async_step_scan()
            errori["base"] = "qr_rifiutato"
            segnaposto["msg"] = risposta
        return self.async_show_form(
            step_id="app",
            data_schema=vol.Schema({vol.Required(CONF_CODICE_UTENTE, default=self._codice_utente): _TESTO}),
            errors=errori,
            description_placeholders=segnaposto,
        )

    async def _chiedi_qr(self) -> str | None:
        """Chiede a Tuya un codice QR di login. None se va, altrimenti il messaggio d'errore."""
        if self._login is None:
            self._login = LoginControl()
        try:
            risposta = await self.hass.async_add_executor_job(
                self._login.qr_code, TUYA_CLIENT_ID, TUYA_SCHEMA, self._codice_utente
            )
        except Exception as err:  # noqa: BLE001 - rete o servizio
            return str(err) or type(err).__name__
        if not isinstance(risposta, dict) or not risposta.get("success"):
            dettaglio = risposta if isinstance(risposta, dict) else {}
            return str(dettaglio.get("msg") or dettaglio.get("code") or "?")
        self._qr = risposta["result"]["qrcode"]
        return None

    def _schema_qr(self) -> vol.Schema:
        return vol.Schema(
            {
                vol.Optional("qr"): selector.QrCodeSelector(
                    selector.QrCodeSelectorConfig(
                        data=f"tuyaSmart--qrLogin?token={self._qr}",
                        scale=5,
                        error_correction_level=selector.QrErrorCorrectionLevel.QUARTILE,
                    )
                )
            }
        )

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="scan", data_schema=self._schema_qr())
        assert self._login is not None
        try:
            ok, info = await self.hass.async_add_executor_job(
                self._login.login_result, self._qr, TUYA_CLIENT_ID, self._codice_utente
            )
        except Exception as err:  # noqa: BLE001 - rete o risposta non valida
            _LOGGER.debug("Conferma del login Tuya non riuscita: %s", err)
            return self.async_show_form(
                step_id="scan",
                data_schema=self._schema_qr(),
                errors={"base": "cloud_non_raggiungibile"},
                description_placeholders={"msg": str(err) or type(err).__name__},
            )
        if not ok:
            dettaglio = info if isinstance(info, dict) else {}
            msg = str(dettaglio.get("msg") or dettaglio.get("code") or "")
            # un codice nuovo: quello di prima potrebbe essere scaduto
            rinnovo = await self._chiedi_qr()
            return self.async_show_form(
                step_id="scan",
                data_schema=self._schema_qr(),
                errors={"base": "non_confermato" if rinnovo is None else "cloud_non_raggiungibile"},
                description_placeholders={"msg": msg if rinnovo is None else rinnovo},
            )
        try:
            self._robot = await self.hass.async_add_executor_job(self._leggi_robot, info)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Lettura dei dispositivi dal cloud Tuya non riuscita")
            return self.async_abort(reason="cloud_errore")
        if self.source == SOURCE_REAUTH:
            scelto = self._robot.get(self._voce_da_ricollegare().unique_id or "")
            if scelto is None:
                return self.async_abort(reason="robot_non_trovato")
            self._scelto = scelto
            return await self.async_step_indirizzo()
        if not self._robot:
            return self.async_abort(reason="nessun_robot")
        if len(self._robot) == 1:
            self._scelto = next(iter(self._robot.values()))
            return await self.async_step_indirizzo()
        return await self.async_step_scegli()

    def _leggi_robot(self, info: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """I robot dell'account, con chiave e mappa. Gira nell'executor."""
        manager = Manager(
            TUYA_CLIENT_ID,
            self._codice_utente,
            info["terminal_id"],
            info["endpoint"],
            {
                "t": info["t"],
                "uid": info["uid"],
                "expire_time": info["expire_time"],
                "access_token": info["access_token"],
                "refresh_token": info["refresh_token"],
            },
        )
        manager.update_device_cache()
        robot: dict[str, dict[str, Any]] = {}
        for d in manager.device_map.values():
            if d.category != CATEGORIA_ROBOT or not d.local_key:
                continue
            robot[d.id] = {
                CONF_ID: d.id,
                CONF_NOME: d.name,
                CONF_PRODOTTO: d.product_id,
                CONF_CHIAVE: d.local_key,
                # vuota se il cloud non da' la mappa locale: la si ricava poi dalla prova
                CONF_MAPPA: mappa_da_cloud(getattr(d, "local_strategy", None) or {}) or None,
            }
        return robot

    def _voce_esistente(self, dev_id: str) -> ConfigEntry | None:
        """La voce gia' configurata per questo robot (non quelle ignorate)."""
        voce = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, dev_id)
        return voce if voce is not None and voce.source != SOURCE_IGNORE else None

    async def async_step_scegli(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._scelto = self._robot[user_input[CONF_ID]]
            return await self.async_step_indirizzo()
        opzioni = []
        for dev_id, robot in self._robot.items():
            etichetta = f"{robot[CONF_NOME]} (…{dev_id[-4:]})"
            if self._voce_esistente(dev_id):
                etichetta += " ✓"  # gia' aggiunto: sceglierlo aggiorna chiave e mappa
            opzioni.append(selector.SelectOptionDict(value=dev_id, label=etichetta))
        return self.async_show_form(
            step_id="scegli",
            data_schema=vol.Schema({vol.Required(CONF_ID): selector.SelectSelector(selector.SelectSelectorConfig(options=opzioni))}),
        )

    async def async_step_indirizzo(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        dev_id = self._scelto[CONF_ID]
        await self.async_set_unique_id(dev_id)
        voce = self._voce_esistente(dev_id)
        errori: dict[str, str] = {}
        suggerito = voce.data.get(CONF_HOST, "") if voce else ""
        robot = self.hass.data.get(DOMAIN, {}).get(voce.entry_id) if voce else None
        if (
            user_input is None
            and voce is not None
            and getattr(robot, "collegato", False)
            and self._scelto[CONF_CHIAVE] == voce.data[CONF_CHIAVE]
        ):
            # gia' collegato con questa chiave: indirizzo e chiave vanno bene, niente
            # secondo collegamento (alcuni robot ne accettano uno solo)
            return self._concludi(voce, voce.data[CONF_HOST], {})
        if user_input is None:
            annunci = await ascolta_annunci(8, cerca_id=dev_id)
            annuncio = annunci.get(dev_id)
            if annuncio:
                if str(annuncio.get("version", VERSIONE)) != VERSIONE:
                    return self.async_abort(
                        reason="versione_non_supportata", description_placeholders={"versione": str(annuncio.get("version"))}
                    )
                suggerito = annuncio.get("ip") or suggerito
            if suggerito:
                errore, dps = await prova_collegamento(dev_id, suggerito, self._scelto[CONF_CHIAVE])
                if errore is None:
                    return self._concludi(voce, suggerito, dps)
                errori["base"] = errore
        else:
            suggerito = user_input[CONF_HOST].strip()
            errore, dps = await prova_collegamento(dev_id, suggerito, self._scelto[CONF_CHIAVE])
            if errore is None:
                return self._concludi(voce, suggerito, dps)
            errori["base"] = errore
        return self.async_show_form(
            step_id="indirizzo",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=suggerito): _TESTO}),
            errors=errori,
            description_placeholders={"nome": self._scelto[CONF_NOME]},
        )

    def _concludi(self, voce: ConfigEntry | None, host: str, dps: dict[str, Any]) -> ConfigFlowResult:
        """Crea la voce, o aggiorna quella che c'e' gia' (chiave nuova, mappa, indirizzo)."""
        mappa = self._scelto[CONF_MAPPA]
        if not mappa:
            # il cloud non ha dato la mappa: quella standard ridotta ai DP visti, se
            # il robot ne usa la numerazione, o quella che la voce aveva gia'
            if mappa_compatibile(dps):
                mappa = mappa_ridotta(set(dps))
            elif voce is not None:
                mappa = voce.data.get(CONF_MAPPA)
            else:
                return self.async_abort(reason="mappa_diversa")
        if voce is None:
            return self._crea({**self._scelto, CONF_HOST: host, CONF_MAPPA: mappa})
        self.hass.config_entries.async_update_entry(
            voce,
            data={
                **voce.data,
                CONF_HOST: host,
                CONF_CHIAVE: self._scelto[CONF_CHIAVE],
                CONF_MAPPA: mappa,
                CONF_PRODOTTO: self._scelto[CONF_PRODOTTO],
                CONF_VERSIONE: VERSIONE,
            },
        )
        return self.async_abort(reason="reauth_successful" if self.source == SOURCE_REAUTH else "dati_aggiornati")

    # -- a mano ----------------------------------------------------------------------
    async def async_step_manuale(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        valori = user_input or {}
        if user_input is not None:
            dati = {
                CONF_NOME: user_input[CONF_NOME].strip() or "Robot",
                CONF_ID: user_input[CONF_ID].strip(),
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_CHIAVE: user_input[CONF_CHIAVE].strip(),
            }
            await self.async_set_unique_id(dati[CONF_ID])
            self._abort_if_unique_id_configured()
            errore, dps = await prova_collegamento(dati[CONF_ID], dati[CONF_HOST], dati[CONF_CHIAVE])
            if errore is None:
                # senza la mappa del cloud: la standard, ridotta ai DP che il robot ha
                # mandato, e solo se il robot ne usa la numerazione
                if not mappa_compatibile(dps):
                    return self.async_abort(reason="mappa_diversa")
                return self._crea({**dati, CONF_PRODOTTO: None, CONF_MAPPA: mappa_ridotta(set(dps))})
            errori["base"] = errore
        return self.async_show_form(
            step_id="manuale",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NOME, default=valori.get(CONF_NOME, "Robot")): _TESTO,
                    vol.Required(CONF_ID, default=valori.get(CONF_ID, "")): _TESTO,
                    vol.Required(CONF_HOST, default=valori.get(CONF_HOST, "")): _TESTO,
                    vol.Required(CONF_CHIAVE, default=valori.get(CONF_CHIAVE, "")): _SEGRETO,
                }
            ),
            errors=errori,
        )

    def _crea(self, dati: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title=dati[CONF_NOME], data={**dati, CONF_VERSIONE: VERSIONE})


class NexusRobotOptionsFlow(OptionsFlow):
    """Indirizzo e chiave locale: da cambiare se il robot cambia rete o viene riassociato."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        voce = self.config_entry
        errori: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            chiave = user_input[CONF_CHIAVE].strip()
            robot = self.hass.data.get(DOMAIN, {}).get(voce.entry_id)
            invariati = host == voce.data[CONF_HOST] and chiave == voce.data[CONF_CHIAVE]
            if invariati and getattr(robot, "collegato", False):
                # niente da cambiare e il robot e' collegato: nessuna prova da fare
                return self.async_create_entry(data={})
            errore, _dps = await prova_collegamento(voce.data[CONF_ID], host, chiave)
            if errore is None:
                if not invariati:
                    self.hass.config_entries.async_update_entry(
                        voce, data={**voce.data, CONF_HOST: host, CONF_CHIAVE: chiave}
                    )
                return self.async_create_entry(data={})
            errori["base"] = errore
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=voce.data[CONF_HOST]): _TESTO,
                    vol.Required(CONF_CHIAVE, default=voce.data[CONF_CHIAVE]): _SEGRETO,
                }
            ),
            errors=errori,
        )
