"""Costanti dell'integrazione Nexus Robot Vacuum."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "nexus_robot"
PLATFORMS: list[Platform] = [
    Platform.VACUUM,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.BUTTON,
]

CONF_ID = "id"
CONF_HOST = "host"
CONF_CHIAVE = "chiave_locale"
CONF_VERSIONE = "versione"
CONF_NOME = "nome"
CONF_PRODOTTO = "prodotto"
CONF_MAPPA = "mappa"
CONF_CODICE_UTENTE = "codice_utente"

CARD_URL_BASE = "/nexus_robot"
CARD_FILE = "nexus-robot-card.js"

# Ogni quanto si manda il battito, e dopo quanto silenzio il collegamento si
# considera perso (secondi).
BATTITO = 10
SILENZIO_MASSIMO = 35
# Per quanto, dopo aver perso il collegamento, le entita' restano disponibili
# mentre si ricollega: evita che un taglio di pochi secondi le faccia sparire.
TOLLERANZA_DISCONNESSIONE = 45
# Fallimenti di fila dopo i quali si riascoltano gli annunci (a ogni giro) per
# vedere se il robot ha cambiato indirizzo IP.
FALLIMENTI_PRIMA_DI_CERCARE = 3
# Un collegamento che regge almeno tanto (secondi), quando cade, fa ripartire
# dall'attesa breve; uno che cade subito no, cosi' non si ricollega a raffica.
DURATA_COLLEGAMENTO_BUONO = 60

# -----------------------------------------------------------------------------
# Mappa dei DP
# -----------------------------------------------------------------------------
# La mappa standard dei robot Tuya (categoria «sd»): codice -> DP, tipo e valori.
# E' quella che il cloud dichiara per il robot su cui e' nata l'integrazione;
# chi configura con l'app riceve quella del proprio robot, chi configura a mano
# usa questa.
MAPPA_STANDARD: dict[str, dict] = {
    "power_go": {"dp": "1", "tipo": "Boolean"},
    "pause": {"dp": "2", "tipo": "Boolean"},
    "switch_charge": {"dp": "3", "tipo": "Boolean"},
    "mode": {"dp": "4", "tipo": "Enum", "valori": ["smart", "zone", "pose", "part"]},
    "status": {
        "dp": "5",
        "tipo": "Enum",
        "valori": [
            "standby", "zone_clean", "part_clean", "cleaning", "paused", "goto_pos",
            "pos_arrived", "pos_unarrive", "goto_charge", "charging", "charge_done", "sleep",
        ],
    },
    "clean_time": {"dp": "6", "tipo": "Integer", "max": 9999},
    "clean_area": {"dp": "7", "tipo": "Integer", "max": 9999},
    "electricity_left": {"dp": "8", "tipo": "Integer", "max": 100},
    "suction": {"dp": "9", "tipo": "Enum", "valori": ["closed", "gentle", "normal", "strong"]},
    "cistern": {"dp": "10", "tipo": "Enum", "valori": ["closed", "low", "middle", "high"]},
    "seek": {"dp": "11", "tipo": "Boolean"},
    "direction_control": {"dp": "12", "tipo": "Enum", "valori": ["forward", "turn_left", "turn_right", "stop"]},
    "reset_map": {"dp": "13", "tipo": "Boolean"},
    "path_data": {"dp": "14", "tipo": "Raw"},
    "command_trans": {"dp": "15", "tipo": "Raw"},
    "request": {"dp": "16", "tipo": "Enum", "valori": ["get_map", "get_path", "get_both"]},
    "edge_brush": {"dp": "17", "tipo": "Integer", "max": 9000},
    "reset_edge_brush": {"dp": "18", "tipo": "Boolean"},
    "roll_brush": {"dp": "19", "tipo": "Integer", "max": 18000},
    "reset_roll_brush": {"dp": "20", "tipo": "Boolean"},
    "filter": {"dp": "21", "tipo": "Integer", "max": 9000},
    "reset_filter": {"dp": "22", "tipo": "Boolean"},
    "duster_cloth": {"dp": "23", "tipo": "Integer", "max": 9000},
    "reset_duster_cloth": {"dp": "24", "tipo": "Boolean"},
    "switch_disturb": {"dp": "25", "tipo": "Boolean"},
    "volume_set": {"dp": "26", "tipo": "Integer", "min": 0, "max": 100},
    "break_clean": {"dp": "27", "tipo": "Boolean"},
    "fault": {
        "dp": "28",
        "tipo": "Bitmap",
        "etichette": [
            "low_power", "poweroff", "wheel_trap", "cannot_upgrade", "collision_stuck",
            "dust_station_full", "tile_error", "lidar_speed_err", "lidar_cover", "lidar_point_err",
            "front_wall_dirty", "psd_dirty", "middle_sweep", "side_sweep", "fan_speed",
            "dustbox_out", "dustbox_full", "no_dust_box", "dustbox_fullout", "trapped",
            "pick_up", "no_dust_water_box", "water_box_empty", "forbid_area", "land_check",
            "findcharge_fail", "battery_err", "kit_wheel", "kit_lidar", "kit_water_pump",
        ],
    },
    "total_clean_area": {"dp": "29", "tipo": "Integer", "max": 99999},
    "total_clean_count": {"dp": "30", "tipo": "Integer", "max": 99999},
    "total_clean_time": {"dp": "31", "tipo": "Integer", "max": 99999},
    "device_timer": {"dp": "32", "tipo": "Raw"},
    "disturb_time_set": {"dp": "33", "tipo": "Raw"},
    "device_info": {"dp": "34", "tipo": "Raw"},
    "voice_data": {"dp": "35", "tipo": "Raw"},
    "language": {"dp": "36", "tipo": "Enum"},
    "dust_collection_num": {"dp": "37", "tipo": "Integer", "min": 0, "max": 4},
    "dust_collection_switch": {"dp": "38", "tipo": "Boolean"},
    "customize_mode_switch": {"dp": "39", "tipo": "Boolean"},
}

# DP grezzi che il robot spinge spesso (il canale della mappa): si tengono ma
# non fanno ridisegnare le entita'.
CODICI_GREZZI = {"command_trans", "path_data", "device_info", "device_timer", "disturb_time_set", "voice_data", "request"}

# DP di solo comando: spesso il robot non li mette nello stato, ma ci sono.
CODICI_SOLO_COMANDO = {
    "power_go", "pause", "switch_charge", "seek", "direction_control", "reset_map",
    "reset_edge_brush", "reset_roll_brush", "reset_filter", "reset_duster_cloth",
}

# -----------------------------------------------------------------------------
# Stati
# -----------------------------------------------------------------------------
# status del robot -> attivita' di Home Assistant. Oltre ai 12 della mappa
# standard, quelli che altri robot Tuya dichiarano (come li legge l'integrazione
# Tuya di Home Assistant).
STATO_ATTIVITA = {
    "standby": "idle",
    "sleep": "idle",
    "zone_clean": "cleaning",
    "part_clean": "cleaning",
    "cleaning": "cleaning",
    "goto_pos": "cleaning",
    "pos_arrived": "cleaning",
    "pos_unarrive": "cleaning",
    "smart_clean": "cleaning",
    "paused": "paused",
    "goto_charge": "returning",
    "charging": "docked",
    "charge_done": "docked",
    "adapter_charging": "docked",
    "adapter_sleeping": "docked",
    "base_charging": "docked",
    "base_sleeping": "docked",
    "chargecompleted": "docked",
    "chargego": "docked",
    "continuation_charging": "docked",
    "docking": "returning",
    "edge": "cleaning",
    "explore": "cleaning",
    "explore_clean": "cleaning",
    "mop_clean": "cleaning",
    "pick_zone_clean": "cleaning",
    "random": "cleaning",
    "smart": "cleaning",
    "spot_clean": "cleaning",
    "wall_clean": "cleaning",
    "wall_follow": "cleaning",
}

# I ricambi: codice del DP dei minuti residui -> (chiave, DP di azzeramento)
RICAMBI = {
    "filter": ("filtro", "reset_filter"),
    "edge_brush": ("spazzola_laterale", "reset_edge_brush"),
    "roll_brush": ("spazzola_centrale", "reset_roll_brush"),
    "duster_cloth": ("panno", "reset_duster_cloth"),
}

# Giorni minimi di campioni prima di stimare la durata dei ricambi, e finestra
# su cui si misura il ritmo d'uso.
STIMA_GIORNI_MINIMI = 3
STIMA_FINESTRA_GIORNI = 30
