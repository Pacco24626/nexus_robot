"""Diagnostica scaricabile: stato e DP del robot, senza chiave, identificativi, indirizzo e nome.

Chi segnala un problema la allega in pubblico: niente che riconduca al robot o alla casa.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_CHIAVE, CONF_HOST, CONF_ID, CONF_NOME, DOMAIN
from .robot import Robot

DA_NASCONDERE = {CONF_CHIAVE, CONF_ID, CONF_HOST, CONF_NOME, "device_info"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    robot: Robot | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    dati: dict[str, Any] = {"voce": async_redact_data(dict(entry.data), DA_NASCONDERE)}
    if robot is not None:
        dati["robot"] = async_redact_data({
            "collegato": robot.collegato,
            "host": robot.host,
            "ultimo_dato": robot.ultimo_dato.isoformat() if robot.ultimo_dato else None,
            "attivita": robot.attivita,
            "avvisi": robot.avvisi,
            "ritmo_minuti_al_giorno": robot.ritmo,
            "valori": dict(robot.valori),
            "ricordi": robot.ricordi,
        }, DA_NASCONDERE)
    return dati
