"""Quantita' d'acqua per il lavaggio."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EntitaRobot
from .robot import Robot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    if robot.mappa.get("cistern", {}).get("valori"):
        async_add_entities([Acqua(robot)])


class Acqua(EntitaRobot, SelectEntity):
    _attr_translation_key = "acqua"
    _codice = "cistern"

    def __init__(self, robot: Robot) -> None:
        super().__init__(robot, "acqua")
        self._attr_options = list(robot.mappa["cistern"]["valori"])

    @property
    def current_option(self) -> str | None:
        valore = self.robot.valore("cistern")
        return valore if valore in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        await self.robot.manda(cistern=option)
