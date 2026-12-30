"""Configurazione: a mano e con l'app (cloud finto), ricollegamento, opzioni."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.nexus_robot.const import DOMAIN
from tests.finto_robot import CHIAVE, ID

STRATEGIA = {
    5: {"status_code": "status", "config_item": {"valueType": "Enum", "valueDesc": '{"range":["standby","cleaning","charge_done"]}'}},
    8: {"status_code": "electricity_left", "config_item": {"valueType": "Integer", "valueDesc": '{"min":0,"max":100}'}},
    1: {"status_code": "power_go", "config_item": {"valueType": "Boolean", "valueDesc": "{}"}},
}
ALTRO_ROBOT = "bfd6d1altro0000robot"
CHIAVE_VECCHIA = "fedcba9876543210"


@pytest.fixture
def cloud_finto(monkeypatch):
    """Un cloud Tuya finto: QR, conferma e un account con due robot e una lampadina."""
    stato = {"confermato": True, "qr": 0, "eccezione": None, "qr_rifiuta": False, "robot": [ID, ALTRO_ROBOT]}

    class LoginControl:
        def qr_code(self, client_id, schema, codice):
            stato["qr"] += 1
            if codice == "sbagliato" or stato["qr_rifiuta"]:
                return {"success": False, "msg": "codice non valido"}
            return {"success": True, "result": {"qrcode": f"tok{stato['qr']}"}}

        def login_result(self, token, client_id, codice):
            if stato["eccezione"]:
                raise stato["eccezione"]
            if not stato["confermato"]:
                return False, {"msg": "in attesa", "code": 1}
            return True, {"t": 1, "uid": "u", "expire_time": 1, "access_token": "a", "refresh_token": "r",
                          "terminal_id": "term", "endpoint": "https://example.invalid"}

    class Dispositivo:
        def __init__(self, id_, categoria, nome):
            self.id, self.category, self.name = id_, categoria, nome
            self.product_id = "oawvrmjltksr8ix8"
            self.local_key = CHIAVE
            self.local_strategy = STRATEGIA

    class Manager:
        def __init__(self, *args):
            self.device_map = {}

        def update_device_cache(self):
            self.device_map = {i: Dispositivo(i, "sd", f"Robot {i[6:11]}") for i in stato["robot"]}
            self.device_map["lamp"] = Dispositivo("lamp", "dj", "Luce")

    monkeypatch.setattr("custom_components.nexus_robot.config_flow.LoginControl", LoginControl)
    monkeypatch.setattr("custom_components.nexus_robot.config_flow.Manager", Manager)
    return stato


def _annunci(ip="127.0.0.1", versione="3.3"):
    async def ascolta(durata, cerca_id=None):
        if ip is None:
            return {}
        return {cerca_id: {"gwId": cerca_id, "ip": ip, "version": versione}}

    return patch("custom_components.nexus_robot.config_flow.ascolta_annunci", ascolta)


async def _apri(hass: HomeAssistant, voce: str):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": voce})


async def _fino_alla_scelta(hass: HomeAssistant):
    r = await _apri(hass, "app")
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"codice_utente": "giusto"})
    assert r["step_id"] == "scan"
    return r


def _voce(hass: HomeAssistant, **dati) -> MockConfigEntry:
    base = {"id": ID, "host": "10.255.255.1", "chiave_locale": CHIAVE_VECCHIA, "nome": "Turbo",
            "prodotto": None, "mappa": None, "versione": "3.3"}
    voce = MockConfigEntry(domain=DOMAIN, unique_id=ID, title="Turbo", data={**base, **dati})
    voce.add_to_hass(hass)
    return voce


# -- a mano --------------------------------------------------------------------------
async def test_a_mano(hass: HomeAssistant, finto):
    r = await _apri(hass, "manuale")
    assert r["step_id"] == "manuale"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE_VECCHIA}
    )
    assert r["errors"] == {"base": "chiave_sbagliata"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": "corta"}
    )
    assert r["errors"] == {"base": "chiave_formato"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["title"] == "Turbo"
    assert r["data"]["host"] == "127.0.0.1" and r["data"]["versione"] == "3.3"
    # mappa standard ridotta ai DP che il robot finto manda
    mappa = r["data"]["mappa"]
    assert {"status", "filter", "duster_cloth", "reset_filter", "seek"} <= set(mappa)
    assert "language" not in mappa  # il DP 36 il robot finto non lo manda
    await hass.async_block_till_done()


async def test_a_mano_non_raggiungibile(hass: HomeAssistant, socket_enabled):
    from custom_components.nexus_robot import protocollo

    with patch.object(protocollo, "PORTA", 1):
        r = await _apri(hass, "manuale")
        r = await hass.config_entries.flow.async_configure(
            r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
        )
    assert r["errors"] == {"base": "non_raggiungibile"}


async def test_a_mano_gia_configurato(hass: HomeAssistant, finto):
    MockConfigEntry(domain=DOMAIN, unique_id=ID, data={}).add_to_hass(hass)
    r = await _apri(hass, "manuale")
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
    )
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "already_configured"


# -- con l'app -----------------------------------------------------------------------
async def test_con_app_e_annuncio(hass: HomeAssistant, finto, cloud_finto):
    cloud_finto["robot"] = [ID]
    r = await _apri(hass, "app")
    assert r["step_id"] == "app"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"codice_utente": "sbagliato"})
    assert r["errors"] == {"base": "qr_rifiutato"}
    assert r["description_placeholders"]["msg"] == "codice non valido"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"codice_utente": "giusto"})
    assert r["step_id"] == "scan"
    cloud_finto["confermato"] = False
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["errors"] == {"base": "non_confermato"}
    assert r["description_placeholders"]["msg"] == "in attesa"
    cloud_finto["confermato"] = True
    with _annunci():
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    assert r["data"]["chiave_locale"] == CHIAVE
    assert r["data"]["mappa"]["status"]["dp"] == "5"
    assert r["data"]["mappa"]["electricity_left"]["max"] == 100
    await hass.async_block_till_done()


async def test_cloud_che_non_risponde(hass: HomeAssistant, cloud_finto):
    r = await _fino_alla_scelta(hass)
    cloud_finto["eccezione"] = TimeoutError("tempo scaduto")
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "scan"
    assert r["errors"] == {"base": "cloud_non_raggiungibile"}
    assert "tempo scaduto" in r["description_placeholders"]["msg"]


async def test_codice_nuovo_rifiutato(hass: HomeAssistant, cloud_finto):
    """Non confermato e il rinnovo del QR fallisce: si chiede di riprovare, col motivo.

    Non «qr_rifiutato», che chiede di correggere il codice utente: qui non c'e' il
    campo, e il codice era appena stato accettato.
    """
    r = await _fino_alla_scelta(hass)
    cloud_finto["confermato"] = False
    cloud_finto["qr_rifiuta"] = True
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["errors"] == {"base": "cloud_non_raggiungibile"}
    assert r["description_placeholders"]["msg"] == "codice non valido"
    # la rete torna: il codice si rinnova e si aspetta la conferma
    cloud_finto["qr_rifiuta"] = False
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["errors"] == {"base": "non_confermato"}


async def test_scelta_fra_due_robot_e_senza_annuncio(hass: HomeAssistant, finto, cloud_finto):
    r = await _fino_alla_scelta(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["step_id"] == "scegli"
    etichette = {o["value"]: o["label"] for o in r["data_schema"].schema["id"].config["options"]}
    assert set(etichette) == {ID, ALTRO_ROBOT}
    assert "✓" not in etichette[ID]
    with _annunci(ip=None):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"id": ID})
    assert r["step_id"] == "indirizzo"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_versione_non_supportata(hass: HomeAssistant, cloud_finto):
    cloud_finto["robot"] = [ID]
    r = await _fino_alla_scelta(hass)
    with _annunci(ip="10.0.0.9", versione="3.4"):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "versione_non_supportata"


async def test_app_su_robot_gia_aggiunto_aggiorna_la_chiave(hass: HomeAssistant, finto, cloud_finto):
    voce = _voce(hass)
    with patch("custom_components.nexus_robot.async_setup_entry", return_value=True):
        r = await _fino_alla_scelta(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        etichette = {o["value"]: o["label"] for o in r["data_schema"].schema["id"].config["options"]}
        assert "✓" in etichette[ID] and "✓" not in etichette[ALTRO_ROBOT]
        with _annunci():
            r = await hass.config_entries.flow.async_configure(r["flow_id"], {"id": ID})
        await hass.async_block_till_done()
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "dati_aggiornati"
    assert voce.data["chiave_locale"] == CHIAVE and voce.data["host"] == "127.0.0.1"
    assert voce.data["mappa"]["status"]["dp"] == "5"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


# -- ricollegamento (la chiave e' cambiata) ----------------------------------------------
async def test_ricollega_scrivendo_la_chiave(hass: HomeAssistant, finto):
    voce = _voce(hass, host="127.0.0.1")
    with patch("custom_components.nexus_robot.async_setup_entry", return_value=True):
        r = await voce.start_reauth_flow(hass)
        assert r["type"] is FlowResultType.MENU and r["step_id"] == "reauth_confirm"
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "chiave"})
        assert r["step_id"] == "chiave"
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1", "chiave_locale": CHIAVE_VECCHIA})
        assert r["errors"] == {"base": "chiave_sbagliata"}
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1", "chiave_locale": CHIAVE})
        await hass.async_block_till_done()
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reauth_successful"
    assert voce.data["chiave_locale"] == CHIAVE


async def test_ricollega_con_app(hass: HomeAssistant, finto, cloud_finto):
    voce = _voce(hass)
    with patch("custom_components.nexus_robot.async_setup_entry", return_value=True):
        r = await voce.start_reauth_flow(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "app"})
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"codice_utente": "giusto"})
        with _annunci():
            # niente scelta: il robot da ricollegare e' quello della voce
            r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        await hass.async_block_till_done()
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reauth_successful"
    assert voce.data["chiave_locale"] == CHIAVE and voce.data["host"] == "127.0.0.1"


async def test_ricollega_con_app_di_un_altro_account(hass: HomeAssistant, cloud_finto):
    voce = _voce(hass)
    cloud_finto["robot"] = [ALTRO_ROBOT]
    r = await voce.start_reauth_flow(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "app"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"codice_utente": "giusto"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "robot_non_trovato"
    assert voce.data["chiave_locale"] == CHIAVE_VECCHIA


# -- opzioni -------------------------------------------------------------------------
async def test_opzioni(hass: HomeAssistant, finto):
    voce = _voce(hass, chiave_locale=CHIAVE)
    with patch("custom_components.nexus_robot.async_setup_entry", return_value=True):
        r = await hass.config_entries.options.async_init(voce.entry_id)
        assert r["step_id"] == "init"
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"host": "127.0.0.1", "chiave_locale": CHIAVE})
        assert r["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
    assert voce.data["host"] == "127.0.0.1"


async def test_a_mano_con_un_dato_spinto_durante_la_prova(hass: HomeAssistant, finto):
    """Il robot spinge command_trans mentre si aspetta lo stato: la mappa resta intera."""
    finto.spinta_prima_della_risposta = {"15": "qqq"}
    r = await _apri(hass, "manuale")
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    mappa = r["data"]["mappa"]
    assert {"status", "electricity_left", "filter", "fault", "volume_set"} <= set(mappa)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(r["result"].entry_id)
    await hass.async_block_till_done()


async def test_a_mano_senza_stato_rifiutato(hass: HomeAssistant, finto):
    """Se il robot non manda nemmeno lo stato non si sa a cosa vadano i comandi: no."""
    del finto.dps["5"]
    r = await _apri(hass, "manuale")
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
    )
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "mappa_diversa"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_a_mano_numerazione_giroscopio_rifiutata(hass: HomeAssistant, finto):
    """Un robot con la numerazione «giroscopio»: «Pausa» lo farebbe partire. Rifiutato."""
    finto.dps = {"1": True, "2": False, "3": "chargego", "5": "charging", "8": 87, "11": False}
    r = await _apri(hass, "manuale")
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"nome": "Turbo", "id": ID, "host": "127.0.0.1", "chiave_locale": CHIAVE}
    )
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "mappa_diversa"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_app_senza_mappa_dal_cloud(hass: HomeAssistant, finto, cloud_finto, monkeypatch):
    """Il cloud non da' la mappa locale: si usa la standard ridotta ai DP visti nella prova."""
    import custom_components.nexus_robot.config_flow as cf

    cloud_finto["robot"] = [ID]
    monkeypatch.setattr(cf, "mappa_da_cloud", lambda strategia: {})
    r = await _fino_alla_scelta(hass)
    with _annunci():
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    mappa = r["data"]["mappa"]
    assert mappa and {"status", "filter"} <= set(mappa) and "language" not in mappa
    await hass.async_block_till_done()


async def test_app_senza_mappa_dal_cloud_numerazione_diversa(hass: HomeAssistant, finto, cloud_finto, monkeypatch):
    """Il cloud non da' la mappa e il robot numera i dati in un altro modo: niente voce."""
    import custom_components.nexus_robot.config_flow as cf

    cloud_finto["robot"] = [ID]
    monkeypatch.setattr(cf, "mappa_da_cloud", lambda strategia: {})
    finto.dps = {"1": True, "2": False, "3": "chargego", "5": "charging", "8": 87}
    r = await _fino_alla_scelta(hass)
    with _annunci():
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "mappa_diversa"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_app_su_robot_gia_collegato_niente_secondo_collegamento(hass: HomeAssistant, finto, cloud_finto):
    """Stessa chiave e robot gia' collegato: nessuna prova (alcuni robot accettano un solo collegamento)."""
    voce = _voce(hass, host="127.0.0.1", chiave_locale=CHIAVE)
    assert await hass.config_entries.async_setup(voce.entry_id)
    robot = hass.data[DOMAIN][voce.entry_id]
    import asyncio

    for _ in range(100):
        if robot.collegato:
            break
        await asyncio.sleep(0.02)
    query_prima = finto.query

    async def nessun_annuncio(durata, cerca_id=None):
        raise AssertionError("non doveva cercare il robot")

    r = await _fino_alla_scelta(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    with patch("custom_components.nexus_robot.config_flow.ascolta_annunci", nessun_annuncio):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"id": ID})
    await hass.async_block_till_done()
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "dati_aggiornati"
    assert finto.query == query_prima or finto.query == query_prima + 1  # +1: la ricarica della voce
    assert voce.data["mappa"]["status"]["dp"] == "5"
    await hass.config_entries.async_unload(voce.entry_id)
    await hass.async_block_till_done()


async def test_opzioni_invariate_col_robot_collegato(hass: HomeAssistant, finto):
    """Niente da cambiare e robot collegato: nessuna prova, quindi nessun secondo collegamento."""
    voce = _voce(hass, host="127.0.0.1", chiave_locale=CHIAVE)
    assert await hass.config_entries.async_setup(voce.entry_id)
    robot = hass.data[DOMAIN][voce.entry_id]
    for _ in range(100):
        if robot.collegato:
            break
        import asyncio

        await asyncio.sleep(0.02)
    query_prima = finto.query
    r = await hass.config_entries.options.async_init(voce.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"host": "127.0.0.1", "chiave_locale": CHIAVE})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert finto.query == query_prima
    await hass.config_entries.async_unload(voce.entry_id)
    await hass.async_block_till_done()
