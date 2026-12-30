"""Le regole, a tavolino."""

from __future__ import annotations

from datetime import date

from custom_components.nexus_robot import logica
from custom_components.nexus_robot.const import MAPPA_STANDARD


def test_attivita():
    assert logica.attivita("cleaning", 0) == "cleaning"
    assert logica.attivita("charge_done", 0) == "docked"
    assert logica.attivita("goto_charge", 0) == "returning"
    assert logica.attivita("standby", 0) == "idle"
    assert logica.attivita("paused", 0) == "paused"
    assert logica.attivita("paused", 1 << 19) == "error"  # incastrato
    assert logica.attivita("charging", 1) == "docked"  # in base un avviso non e' un guasto
    assert logica.attivita(None, 0) is None
    assert logica.attivita("sconosciuto", 0) is None


def test_avvisi_in_ordine():
    etichette = MAPPA_STANDARD["fault"]["etichette"]
    assert logica.avvisi(0, etichette) == []
    assert logica.avvisi((1 << 19) | (1 << 2), etichette) == ["wheel_trap", "trapped"]
    assert logica.avvisi(1 << 29, etichette) == ["kit_water_pump"]
    assert logica.avvisi(1 << 40, etichette) == []  # bit fuori elenco: ignorato


def test_percentuale():
    assert logica.percentuale(7285, 9000) == 81
    assert logica.percentuale(16270, 18000) == 90
    assert logica.percentuale(0, 9000) == 0
    assert logica.percentuale(9500, 9000) == 100
    assert logica.percentuale(None, 9000) is None
    assert logica.percentuale(10, None) is None


def test_ritmo_e_stima():
    oggi = date(2026, 12, 30)
    assert logica.ritmo_giornaliero({}, oggi) is None
    assert logica.ritmo_giornaliero({"2026-12-29": 1700, "2026-12-30": 1748}, oggi) is None  # meno di 3 giorni
    campioni = {"2026-12-20": 1628, "2026-12-25": 1700, "2026-12-30": 1748}
    ritmo = logica.ritmo_giornaliero(campioni, oggi)
    assert ritmo == 12.0
    assert logica.giorni_rimasti(7285, ritmo) == 607
    assert logica.giorni_rimasti(7285, 0.0) is None
    # campioni oltre la finestra di 30 giorni non contano
    assert logica.ritmo_giornaliero({"2026-10-01": 0, "2026-12-30": 1748}, oggi) is None
    assert logica.ritmo_giornaliero({"2026-12-20": 1748, "2026-12-30": 1748}, oggi) == 0.0
    assert logica.ritmo_giornaliero({"non-una-data": 5, "2026-12-20": 1628, "2026-12-30": 1748}, oggi) == 12.0


def test_pota_campioni():
    oggi = date(2026, 12, 30)
    assert logica.pota_campioni({"2026-01-01": 1, "2026-12-01": 2}, oggi) == {"2026-12-01": 2}


def test_mappa_da_cloud():
    """La forma che tuya_sharing mette in local_strategy."""
    strategia = {
        5: {"status_code": "status", "config_item": {"valueType": "Enum", "valueDesc": '{"range":["standby","cleaning"]}'}},
        28: {"status_code": "fault", "config_item": {"valueType": "Bitmap", "valueDesc": '{"label":["low_power","trapped"]}'}},
        21: {"status_code": "filter", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"min","min":0,"max":9000,"scale":0,"step":1}'}},
        99: {"config_item": {}},
    }
    mappa = logica.mappa_da_cloud(strategia)
    assert mappa["status"] == {"dp": "5", "tipo": "Enum", "valori": ["standby", "cleaning"]}
    assert mappa["fault"]["etichette"] == ["low_power", "trapped"]
    assert mappa["filter"]["max"] == 9000 and mappa["filter"]["dp"] == "21"
    assert len(mappa) == 3


def test_converti():
    assert logica.converti({"tipo": "Integer"}, "42") == 42
    assert logica.converti({"tipo": "Integer"}, "x") is None
    assert logica.converti({"tipo": "Boolean"}, "true") is True
    assert logica.converti({"tipo": "Boolean"}, 0) is False
    assert logica.converti({"tipo": "Enum"}, "smart") == "smart"
    assert logica.converti({}, "grezzo") == "grezzo"


# -- dalla revisione del 29/12 --------------------------------------------------------
def test_mappa_da_cloud_scala_unita_e_dati_strani():
    strategia = {
        7: {"status_code": "clean_area", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"㎡","min":0,"max":9999,"scale":1,"step":1}'}},
        6: {"status_code": "clean_time", "config_item": {"valueType": "Integer", "valueDesc": '{"unit":"min","max":9999,"scale":0}'}},
        5: {"status_code": "status", "config_item": {"valueType": "Enum", "valueDesc": "null"}},
        4: {"status_code": "mode", "config_item": {"valueType": "Enum", "valueDesc": "[1,2]"}},
        3: {"status_code": "switch_charge", "config_item": "non un dizionario"},
    }
    mappa = logica.mappa_da_cloud(strategia)
    assert mappa["clean_area"] == {"dp": "7", "tipo": "Integer", "scale": 1, "min": 0.0, "max": 999.9, "step": 0.1, "unita": "㎡"}
    assert mappa["clean_time"] == {"dp": "6", "tipo": "Integer", "max": 9999, "unita": "min"}
    assert mappa["status"] == {"dp": "5", "tipo": "Enum"}
    assert mappa["mode"] == {"dp": "4", "tipo": "Enum"}
    assert mappa["switch_charge"] == {"dp": "3", "tipo": "Raw"}


def test_converti_e_grezzo_con_scala():
    riga = {"tipo": "Integer", "scale": 1}
    assert logica.converti(riga, 125) == 12.5
    assert logica.converti(riga, "125") == 12.5
    assert logica.grezzo(riga, 12.5) == 125
    assert logica.grezzo({"tipo": "Integer"}, 50.0) == 50
    assert logica.grezzo({"tipo": "Boolean"}, True) is True
    assert logica.converti({"tipo": "Bitmap", "scale": 1}, 3) == 3  # le bitmap non hanno scala


def test_in_minuti():
    assert logica.in_minuti(90, "min") == 90
    assert logica.in_minuti(2, "h") == 120
    assert logica.in_minuti(120, "s") == 2
    assert logica.in_minuti(30, None) == 30
    assert logica.in_minuti(None, "h") is None


def test_avviso_principale():
    etichette = MAPPA_STANDARD["fault"]["etichette"]
    assert logica.avviso_principale(0, etichette) == "nessuno"
    assert logica.avviso_principale(None, etichette) == "nessuno"
    assert logica.avviso_principale(1 << 19, etichette) == "trapped"
    assert logica.avviso_principale(1 << 30, etichette) == "sconosciuto"
    assert logica.avviso_principale(5, None) == "sconosciuto"


def test_mappa_ridotta():
    mappa = logica.mappa_ridotta({"1", "5", "8", "21"})
    assert {"power_go", "status", "electricity_left", "filter"} <= set(mappa)
    assert "reset_filter" in mappa and "seek" in mappa  # solo comando
    assert "command_trans" in mappa  # grezzi
    assert "duster_cloth" not in mappa and "language" not in mappa and "cistern" not in mappa


# disposizione «giroscopio», comune fra i robot Tuya: 1 alimentazione, 2 avvio,
# 3 modo (testo, con chargego), 5 stato, 8 vita della spazzola, 11 azzeramento
GIROSCOPIO = {"1": True, "2": False, "3": "chargego", "5": "charging", "8": 87, "11": False, "13": False}


def test_mappa_compatibile():
    from tests.finto_robot import DPS_INIZIALI

    # il robot di riferimento, con le sue letture vere (DP 4 «goto_charge» fuori elenco compreso)
    assert logica.mappa_compatibile(DPS_INIZIALI)
    assert not logica.mappa_compatibile(GIROSCOPIO)  # DP 3 e' testo, non si'/no
    assert not logica.mappa_compatibile({**DPS_INIZIALI, "5": "3"})  # stato numerico
    assert not logica.mappa_compatibile({k: v for k, v in DPS_INIZIALI.items() if k != "5"})  # niente stato
    assert not logica.mappa_compatibile({**DPS_INIZIALI, "8": True})  # batteria si'/no
    assert not logica.mappa_compatibile({**DPS_INIZIALI, "2": 0})  # pausa numero


def test_stati_degli_altri_robot():
    assert logica.attivita("spot_clean", 0) == "cleaning"
    assert logica.attivita("docking", 0) == "returning"
    assert logica.attivita("base_charging", 0) == "docked"
    assert logica.attivita("inventato", 0) is None
