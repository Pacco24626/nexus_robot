"""Azzeramento dei ricambi, da premere dopo averli cambiati."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, RICAMBI
from .entity import EntitaRobot
from .robot import Robot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    # solo per i ricambi che il robot conta davvero
    async_add_entities(
        AzzeraRicambio(robot, codice)
        for codice, (_chiave, azzera) in RICAMBI.items()
        if robot.ha(azzera) and robot.ha(codice)
    )


class AzzeraRicambio(EntitaRobot, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, robot: Robot, codice: str) -> None:
        chiave, azzera = RICAMBI[codice]
        super().__init__(robot, f"azzera_{chiave}")
        self._azzera = azzera
        self._attr_translation_key = f"azzera_{chiave}"

    async def async_press(self) -> None:
        await self.robot.manda(**{self._azzera: True})
