"""L'integrazione dentro Home Assistant vero, collegata al robot finto."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.nexus_robot.const import DOMAIN
from tests.finto_robot import CHIAVE, ID

DATI = {
    "id": ID,
    "host": "127.0.0.1",
    "chiave_locale": CHIAVE,
    "nome": "Turbo",
    "prodotto": "oawvrmjltksr8ix8",
    "mappa": None,
    "versione": "3.3",
}


async def _aspetta(condizione, volte: int = 100) -> None:
    for _ in range(volte):
        if condizione():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condizione mai vera")


@pytest.fixture
async def voce(hass: HomeAssistant, finto):
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.async_block_till_done()
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def _eid(hass: HomeAssistant, piattaforma: str, chiave: str) -> str:
    eid = er.async_get(hass).async_get_entity_id(piattaforma, DOMAIN, f"{ID}_{chiave}")
    assert eid, f"{piattaforma} {chiave} non creata"
    return eid


def _stato(hass: HomeAssistant, piattaforma: str, chiave: str):
    return hass.states.get(_eid(hass, piattaforma, chiave))


async def test_stato_iniziale(hass: HomeAssistant, voce):
    robot = _stato(hass, "vacuum", "robot")
    assert robot.state == "docked"
    assert robot.attributes["fan_speed"] == "normal"
    assert robot.attributes["fan_speed_list"] == ["gentle", "normal", "strong"]
    assert robot.attributes["batteria"] == 100
    assert _stato(hass, "sensor", "batteria").state == "100"
    assert _stato(hass, "sensor", "stato").state == "charge_done"
    assert _stato(hass, "sensor", "avviso").state == "nessuno"
    assert _stato(hass, "binary_sensor", "problema").state == "off"
    assert _stato(hass, "select", "acqua").state == "middle"
    assert _stato(hass, "number", "volume").state == "95"
    assert _stato(hass, "switch", "non_disturbare").state == "off"
    assert _stato(hass, "switch", "riprendi_dopo_ricarica").state == "on"
    assert _stato(hass, "sensor", "pulizie_totali").state == "48"
    filtro = _stato(hass, "sensor", "ricambio_filtro")
    assert filtro.state == "81"
    assert filtro.attributes["minuti_residui"] == 7285
    assert filtro.attributes["minuti_totali"] == 9000
    assert _stato(hass, "sensor", "ricambio_spazzola_centrale").state == "90"
    # senza campioni la stima non c'e' ancora
    assert filtro.attributes["giorni_stimati"] is None


async def test_comandi(hass: HomeAssistant, voce, finto):
    robot = _eid(hass, "vacuum", "robot")

    async def servizio(dominio, nome, dati, atteso):
        await hass.services.async_call(dominio, nome, dati, blocking=True)
        await _aspetta(lambda: finto.comandi and finto.comandi[-1] == atteso)

    await servizio("vacuum", "start", {"entity_id": robot}, {"1": True})
    await servizio("vacuum", "pause", {"entity_id": robot}, {"2": True})
    await finto.spingi({"5": "paused"})
    await _aspetta(lambda: hass.states.get(robot).state == "paused")
    await servizio("vacuum", "start", {"entity_id": robot}, {"2": False})  # da pausa: riprende
    await servizio("vacuum", "return_to_base", {"entity_id": robot}, {"3": True})
    await servizio("vacuum", "stop", {"entity_id": robot}, {"1": False})
    await servizio("vacuum", "locate", {"entity_id": robot}, {"11": True})
    await servizio("vacuum", "clean_spot", {"entity_id": robot}, {"4": "part"})
    await servizio("vacuum", "set_fan_speed", {"entity_id": robot, "fan_speed": "strong"}, {"9": "strong"})
    await servizio("vacuum", "send_command", {"entity_id": robot, "command": "dps", "params": {"25": False}}, {"25": False})
    await servizio("vacuum", "send_command", {"entity_id": robot, "command": "volume_set", "params": {"value": 60}}, {"26": 60})
    await servizio("select", "select_option", {"entity_id": _eid(hass, "select", "acqua"), "option": "high"}, {"10": "high"})
    await servizio("number", "set_value", {"entity_id": _eid(hass, "number", "volume"), "value": 50}, {"26": 50})
    await servizio("switch", "turn_on", {"entity_id": _eid(hass, "switch", "non_disturbare")}, {"25": True})
    await servizio("button", "press", {"entity_id": _eid(hass, "button", "azzera_filtro")}, {"22": True})
    await hass.async_block_till_done()
    assert hass.states.get(robot).attributes["fan_speed"] == "strong"
    assert _stato(hass, "select", "acqua").state == "high"


async def test_velocita_non_prevista(hass: HomeAssistant, voce):
    from homeassistant.exceptions import HomeAssistantError

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "vacuum", "set_fan_speed", {"entity_id": _eid(hass, "vacuum", "robot"), "fan_speed": "turbo"}, blocking=True
        )


async def test_pulizia_e_avvisi(hass: HomeAssistant, voce, finto):
    robot = _eid(hass, "vacuum", "robot")
    await finto.spingi({"5": "cleaning", "6": 3, "7": 2, "8": 97})
    await _aspetta(lambda: hass.states.get(robot).state == "cleaning")
    assert _stato(hass, "sensor", "area_pulizia").state == "2"
    await finto.spingi({"5": "paused", "28": 1 << 19})
    await _aspetta(lambda: hass.states.get(robot).state == "error")
    assert _stato(hass, "sensor", "avviso").state == "trapped"
    assert _stato(hass, "binary_sensor", "problema").state == "on"
    assert hass.states.get(robot).attributes["avvisi"] == ["trapped"]
    await finto.spingi({"28": 0})
    await _aspetta(lambda: hass.states.get(robot).state == "paused")


async def test_grezzi_non_ridisegnano(hass: HomeAssistant, voce, finto):
    """Il canale della mappa (DP 15) arriva ogni 3 s: non deve riscrivere gli stati."""
    eid = _eid(hass, "sensor", "batteria")
    prima = hass.states.get(eid).last_reported
    await finto.spingi({"15": "qgACEwAT"})
    await finto.spingi({"15": "qgACGwAb", "41": "only_sweep"})  # anche un DP fuori mappa
    await asyncio.sleep(0.1)
    await hass.async_block_till_done()
    assert hass.states.get(eid).last_reported == prima


async def test_ultima_pulizia_e_campioni(hass: HomeAssistant, voce, finto):
    robot = hass.data[DOMAIN][voce.entry_id]
    assert _stato(hass, "sensor", "ultima_pulizia").state == "unknown"
    await finto.spingi({"30": 49, "31": 1790})
    await _aspetta(lambda: robot.valore("total_clean_count") == 49)
    await hass.async_block_till_done()
    assert _stato(hass, "sensor", "ultima_pulizia").state not in ("unknown", "unavailable")
    assert robot.ricordi["campioni"][dt_util.now().date().isoformat()] == 1790


async def test_perdita_del_collegamento(hass: HomeAssistant, voce, finto, monkeypatch):
    from custom_components.nexus_robot import robot as modulo

    monkeypatch.setattr(modulo, "TOLLERANZA_DISCONNESSIONE", 0.2)
    robot = hass.data[DOMAIN][voce.entry_id]
    eid = _eid(hass, "vacuum", "robot")
    await finto.ferma()
    await _aspetta(lambda: not robot.collegato)
    await asyncio.sleep(0.3)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == STATE_UNAVAILABLE


async def test_si_ricollega(hass: HomeAssistant, voce, finto, monkeypatch):
    """Il robot chiude il collegamento: l'integrazione si ricollega da sola."""
    import custom_components.nexus_robot.robot as modulo

    robot = hass.data[DOMAIN][voce.entry_id]
    query_prima = finto.query
    real_sleep = asyncio.sleep

    async def sonno_breve(secondi, *a, **k):
        await real_sleep(min(secondi, 0.05))

    monkeypatch.setattr(modulo.asyncio, "sleep", sonno_breve)
    await finto.scollega_tutti()
    await _aspetta(lambda: finto.query > query_prima and robot.collegato, volte=200)
    assert hass.states.get(_eid(hass, "vacuum", "robot")).state == "docked"


async def test_diagnostica_senza_chiave(hass: HomeAssistant, voce):
    from custom_components.nexus_robot.diagnostics import async_get_config_entry_diagnostics

    dati = await async_get_config_entry_diagnostics(hass, voce)
    testo = repr(dati)
    assert CHIAVE not in testo and ID not in testo
    # indirizzo e nome nemmeno: la diagnostica finisce nelle segnalazioni pubbliche
    assert voce.data["host"] not in testo and "Turbo" not in testo
    assert dati["robot"]["collegato"] is True


async def test_superfici_e_minuti_senza_decimali(hass: HomeAssistant, voce):
    """Senza indicazione HA mostra «1714,00 m²» e «42,00 min»: visto sull'HA vero il 30/12."""
    registro = er.async_get(hass)
    for chiave in ("area_pulizia", "area_totale", "tempo_pulizia"):
        voce_entita = registro.async_get(_eid(hass, "sensor", chiave))
        assert voce_entita.options["sensor"]["suggested_display_precision"] == 0, chiave


async def test_decimali_corretti_anche_su_una_installazione_esistente(hass: HomeAssistant, finto):
    """La 0.1.0 lasciava 2 decimali nel registro: dopo l'aggiornamento diventano 0."""
    import json

    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    registro = er.async_get(hass)
    for chiave in ("area_pulizia", "area_totale", "tempo_pulizia"):
        vecchia = registro.async_get_or_create(
            "sensor", DOMAIN, f"{ID}_{chiave}", config_entry=entry, suggested_object_id=f"turbo_{chiave}"
        )
        registro.async_update_entity_options(vecchia.entity_id, "sensor", {"suggested_display_precision": 2})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for chiave in ("area_pulizia", "area_totale", "tempo_pulizia"):
        voce_entita = registro.async_get(_eid(hass, "sensor", chiave))
        assert voce_entita.options["sensor"]["suggested_display_precision"] == 0, chiave
        assert json.loads(voce_entita.display_json_repr)["dp"] == 0, chiave
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_decimali_dalla_scala_del_robot(hass: HomeAssistant, finto):
    """Un robot che manda la superficie con un decimale (scale 1): 4,5 m², non 5."""
    from custom_components.nexus_robot.const import MAPPA_STANDARD

    mappa = {k: dict(v) for k, v in MAPPA_STANDARD.items()}
    mappa["clean_area"]["scale"] = 1
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "mappa": mappa}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.async_block_till_done()
    registro = er.async_get(hass)
    assert registro.async_get(_eid(hass, "sensor", "area_pulizia")).options["sensor"]["suggested_display_precision"] == 1
    assert registro.async_get(_eid(hass, "sensor", "area_totale")).options["sensor"]["suggested_display_precision"] == 0
    assert float(_stato(hass, "sensor", "area_pulizia").state) == 4.5  # il robot finto manda 45
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# -- dalla revisione del 29/12 --------------------------------------------------------
async def test_avviso_senza_nome(hass: HomeAssistant, voce, finto):
    """Un bit di fault senza etichetta: «errore», Avviso «sconosciuto», Problema acceso."""
    robot = _eid(hass, "vacuum", "robot")
    await finto.spingi({"5": "cleaning", "28": 1 << 30})
    await _aspetta(lambda: hass.states.get(robot).state == "error")
    assert _stato(hass, "sensor", "avviso").state == "sconosciuto"
    assert _stato(hass, "binary_sensor", "problema").state == "on"


async def test_ultima_pulizia_dipende_dal_contatore(hass: HomeAssistant, voce):
    stato = _stato(hass, "sensor", "ultima_pulizia")
    assert stato.state == "unknown"  # disponibile, ma senza una pulizia vista


async def test_comandi_insieme_su_tutto_il_dispositivo(hass: HomeAssistant, voce, finto):
    """Un'azione su piu' interruttori insieme: arrivano tutti."""
    eids = [_eid(hass, "switch", k) for k in ("non_disturbare", "riprendi_dopo_ricarica", "svuotamento_automatico")]
    await hass.services.async_call("switch", "turn_on", {"entity_id": eids}, blocking=True)
    await _aspetta(lambda: len(finto.comandi) >= 3)
    assert {next(iter(c)) for c in finto.comandi} == {"25", "27", "38"}


async def test_chiave_cambiata_chiede_di_ricollegare(hass: HomeAssistant, finto):
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "chiave_locale": "fedcba9876543210"}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _aspetta(lambda: any(entry.async_get_active_flows(hass, {"reauth"})))
    flussi = list(entry.async_get_active_flows(hass, {"reauth"}))
    assert flussi and flussi[0]["step_id"] == "reauth_confirm"
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_cerca_il_robot_a_ogni_giro_fallito(hass: HomeAssistant, finto, monkeypatch):
    """Robot sparito: dal terzo fallimento si riascoltano gli annunci a ogni giro, non una volta sola."""
    import custom_components.nexus_robot.robot as modulo

    ricerche = []
    real_sleep = asyncio.sleep

    async def sonno_breve(secondi, *a, **k):
        await real_sleep(min(secondi, 0.01))

    async def cerca(self):
        ricerche.append(1)

    monkeypatch.setattr(modulo.asyncio, "sleep", sonno_breve)
    monkeypatch.setattr(modulo.Robot, "_cerca_nuovo_indirizzo", cerca)
    await finto.ferma()
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _aspetta(lambda: len(ricerche) >= 3, volte=300)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_trova_il_nuovo_indirizzo(hass: HomeAssistant, finto, monkeypatch):
    """L'annuncio porta un indirizzo nuovo: la voce si aggiorna e il robot si ricollega li'."""
    import custom_components.nexus_robot.robot as modulo

    real_sleep = asyncio.sleep

    async def sonno_breve(secondi, *a, **k):
        await real_sleep(min(secondi, 0.01))

    async def annunci(durata, cerca_id=None):
        return {cerca_id: {"gwId": cerca_id, "ip": "127.0.0.1", "version": "3.3"}}

    class SoloSulNuovo(modulo.ConnessioneTuya):
        """Al vecchio indirizzo non risponde nessuno."""

        async def apri(self, attesa: float = 8.0) -> None:
            if self.host != "127.0.0.1":
                raise modulo.ErroreTuya("nessuno a questo indirizzo")
            await super().apri(attesa)

    monkeypatch.setattr(modulo.asyncio, "sleep", sonno_breve)
    monkeypatch.setattr(modulo, "ascolta_annunci", annunci)
    monkeypatch.setattr(modulo, "ConnessioneTuya", SoloSulNuovo)
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "host": "10.0.0.250"}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _aspetta(lambda: entry.data["host"] == "127.0.0.1", volte=300)
    await hass.async_block_till_done()
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato, volte=300)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_un_battito_perso_non_scollega(hass: HomeAssistant, finto, monkeypatch):
    """Battiti senza risposta, ma il robot non e' muto da SILENZIO_MASSIMO: resta collegato."""
    import custom_components.nexus_robot.robot as modulo
    from custom_components.nexus_robot import protocollo

    vero = protocollo.ConnessioneTuya.battito

    async def battito_breve(self, attesa=6.0):
        await vero(self, attesa=0.1)

    monkeypatch.setattr(modulo, "BATTITO", 0.05)
    monkeypatch.setattr(protocollo.ConnessioneTuya, "battito", battito_breve)
    finto.risponde_al_battito = False
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    conn = robot._conn
    await _aspetta(lambda: finto.battiti >= 3, volte=300)
    assert robot.collegato and robot._conn is conn and finto.query == 1
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_eliminare_la_voce_toglie_i_ricordi(hass: HomeAssistant, finto):
    from custom_components.nexus_robot.robot import store_dei_ricordi

    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.config_entries.async_unload(entry.entry_id)  # salva i ricordi
    await hass.async_block_till_done()
    assert await store_dei_ricordi(hass, entry.entry_id).async_load() is not None
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await store_dei_ricordi(hass, entry.entry_id).async_load() is None


async def test_mappa_ridotta_niente_entita_morte(hass: HomeAssistant, finto):
    """Configurazione a mano: senza il DP del panno, niente sensore ne' pulsante del panno."""
    from custom_components.nexus_robot.logica import mappa_ridotta

    visti = set(finto.dps) - {"23"}
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "mappa": mappa_ridotta(visti)}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registro = er.async_get(hass)
    assert registro.async_get_entity_id("sensor", DOMAIN, f"{ID}_ricambio_panno") is None
    assert registro.async_get_entity_id("button", DOMAIN, f"{ID}_azzera_panno") is None
    assert registro.async_get_entity_id("sensor", DOMAIN, f"{ID}_ricambio_filtro") is not None
    assert registro.async_get_entity_id("button", DOMAIN, f"{ID}_azzera_filtro") is not None
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_unita_e_scala_dal_cloud(hass: HomeAssistant, finto):
    """Unita' e scala dichiarate dal robot: la superficie in decimi, il tempo in secondi."""
    from custom_components.nexus_robot.logica import mappa_da_cloud

    strategia = {
        5: {"status_code": "status", "config_item": {"valueType": "Enum", "valueDesc": '{"range":["charge_done","cleaning"]}'}},
        6: {"status_code": "clean_time", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"s","max":99999}'}},
        7: {"status_code": "clean_area", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"㎡","max":9999,"scale":1}'}},
    }
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "mappa": mappa_da_cloud(strategia)}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.async_block_till_done()
    area = _stato(hass, "sensor", "area_pulizia")
    assert float(area.state) == 4.5 and area.attributes["unit_of_measurement"] == "m²"
    tempo = _stato(hass, "sensor", "tempo_pulizia")
    assert tempo.attributes["unit_of_measurement"] == "s" and float(tempo.state) == 42
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# -- dalla verifica delle correzioni (30/12) ---------------------------------------------
async def test_robot_muto_cade_allo_scadere_del_silenzio(hass: HomeAssistant, finto, monkeypatch):
    """Il robot sparisce senza chiudere: si cade a SILENZIO_MASSIMO, non un giro di battito dopo."""
    import custom_components.nexus_robot.robot as modulo

    monkeypatch.setattr(modulo, "BATTITO", 10)  # come in esercizio: il giro lungo non deve contare
    monkeypatch.setattr(modulo, "SILENZIO_MASSIMO", 1.0)
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    finto.muto = True
    inizio = asyncio.get_running_loop().time()
    await _aspetta(lambda: not robot.collegato, volte=200)
    assert asyncio.get_running_loop().time() - inizio < 2.5
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def _ricordi_prima(hass: HomeAssistant, entry: MockConfigEntry, **ricordi) -> None:
    from custom_components.nexus_robot.robot import store_dei_ricordi

    await store_dei_ricordi(hass, entry.entry_id).async_save({"campioni": {"2026-12-01": 100}, "ultima_pulizia": None, **ricordi})


async def test_campioni_di_un_altra_unita_si_azzerano(hass: HomeAssistant, finto):
    """La voce aggiornata dall'app dichiara ore: i campioni vecchi (in minuti di allora) si buttano."""
    from custom_components.nexus_robot.logica import mappa_da_cloud

    strategia = {
        31: {"status_code": "total_clean_time", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"h","max":99999}'}},
    }
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "mappa": mappa_da_cloud(strategia)}, unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    await _ricordi_prima(hass, entry, unita_campioni=None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.async_block_till_done()
    assert "2026-12-01" not in robot.ricordi["campioni"]
    assert robot.ricordi["unita_campioni"] == "h"
    assert robot.ricordi["campioni"][dt_util.now().date().isoformat()] == 1748 * 60
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_campioni_della_stessa_unita_restano(hass: HomeAssistant, finto):
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    await _ricordi_prima(hass, entry)  # come le voci di prima: nessuna unita' salvata
    assert await hass.config_entries.async_setup(entry.entry_id)
    robot = hass.data[DOMAIN][entry.entry_id]
    await _aspetta(lambda: robot.collegato)
    await hass.async_block_till_done()
    assert robot.ricordi["campioni"]["2026-12-01"] == 100
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_ricerca_che_si_rompe_non_ferma_il_ciclo(hass: HomeAssistant, finto, monkeypatch):
    """Un errore imprevisto nella ricerca dell'indirizzo: il ciclo continua e lo scaricamento riesce."""
    import custom_components.nexus_robot.robot as modulo

    real_sleep = asyncio.sleep
    ricerche = 0

    async def sonno_breve(secondi, *a, **k):
        await real_sleep(min(secondi, 0.01))

    async def annunci_rotti(durata, cerca_id=None):
        nonlocal ricerche
        ricerche += 1
        raise RuntimeError("imprevisto")

    monkeypatch.setattr(modulo.asyncio, "sleep", sonno_breve)
    monkeypatch.setattr(modulo, "ascolta_annunci", annunci_rotti)
    await finto.ferma()
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _aspetta(lambda: ricerche >= 2, volte=300)  # la seconda: il ciclo e' sopravvissuto alla prima
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# -- «Fuori rete dal» per la card (30/12) -------------------------------------------------
def _istante(testo: str):
    return dt_util.parse_datetime(testo)


async def test_fuori_rete_dal_segue_il_collegamento(hass: HomeAssistant, voce, finto, monkeypatch):
    """Sconosciuto finche' il robot risponde; poi l'ora del suo ultimo dato, salvata nei ricordi."""
    import custom_components.nexus_robot.robot as modulo

    monkeypatch.setattr(modulo, "TOLLERANZA_DISCONNESSIONE", 0.2)
    robot = hass.data[DOMAIN][voce.entry_id]
    sensore = _eid(hass, "sensor", "fuori_rete_dal")
    assert hass.states.get(sensore).state == "unknown"
    await finto.ferma()
    await _aspetta(lambda: not robot.collegato)
    ultimo = robot.ultimo_dato
    await asyncio.sleep(0.3)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))  # tolleranza e salvataggio
    await hass.async_block_till_done()
    assert hass.states.get(_eid(hass, "vacuum", "robot")).state == STATE_UNAVAILABLE
    stato = hass.states.get(sensore)
    assert stato.state != STATE_UNAVAILABLE  # disponibile proprio quando il robot non lo e'
    assert abs((_istante(stato.state) - ultimo).total_seconds()) < 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=30))  # il salvataggio, 5 s dopo
    await hass.async_block_till_done()
    assert robot.ricordi["ultimo_dato"] == ultimo.isoformat()


async def test_fuori_rete_dal_dopo_un_riavvio(hass: HomeAssistant, finto, monkeypatch):
    """HA riparte col robot spento: l'ora e' quella salvata prima, non quella del riavvio."""
    import custom_components.nexus_robot.robot as modulo

    async def nessun_annuncio(durata, cerca_id=None):
        return {}

    monkeypatch.setattr(modulo, "ascolta_annunci", nessun_annuncio)
    await finto.ferma()
    entry = MockConfigEntry(domain=DOMAIN, data=dict(DATI), unique_id=ID, title="Turbo")
    entry.add_to_hass(hass)
    await _ricordi_prima(hass, entry, ultimo_dato="2026-12-29T22:12:00+00:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(_eid(hass, "vacuum", "robot")).state == STATE_UNAVAILABLE
    stato = hass.states.get(_eid(hass, "sensor", "fuori_rete_dal"))
    assert _istante(stato.state) == _istante("2026-12-29T22:12:00+00:00")
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    # lo scaricamento non cancella l'ora conosciuta: il robot non ha mai risposto
    from custom_components.nexus_robot.robot import store_dei_ricordi

    salvati = await store_dei_ricordi(hass, entry.entry_id).async_load()
    assert salvati["ultimo_dato"] == "2026-12-29T22:12:00+00:00"


async def test_lo_spegnimento_di_ha_salva_l_ultimo_dato(hass: HomeAssistant, voce, hass_storage):
    """Allo spegnimento le voci non si scaricano: l'ora dell'ultimo dato va scritta lo stesso."""
    from homeassistant.const import EVENT_HOMEASSISTANT_STOP

    robot = hass.data[DOMAIN][voce.entry_id]
    chiave = f"{DOMAIN}.{voce.entry_id}"
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert hass_storage[chiave]["data"]["ultimo_dato"] == robot.ultimo_dato.isoformat()
