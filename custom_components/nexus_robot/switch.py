"""Interruttori: non disturbare, riprendi dopo la ricarica, svuotamento automatico."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EntitaRobot
from .robot import Robot

# codice del DP -> (chiave, categoria)
INTERRUTTORI = {
    "switch_disturb": ("non_disturbare", None),
    "break_clean": ("riprendi_dopo_ricarica", EntityCategory.CONFIG),
    "dust_collection_switch": ("svuotamento_automatico", EntityCategory.CONFIG),
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(Interruttore(robot, codice) for codice in INTERRUTTORI if robot.ha(codice))


class Interruttore(EntitaRobot, SwitchEntity):
    def __init__(self, robot: Robot, codice: str) -> None:
        chiave, categoria = INTERRUTTORI[codice]
        super().__init__(robot, chiave)
        self._codice = codice
        self._attr_translation_key = chiave
        self._attr_entity_category = categoria

    @property
    def is_on(self) -> bool | None:
        valore = self.robot.valore(self._codice)
        return None if valore is None else bool(valore)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.robot.manda(**{self._codice: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.robot.manda(**{self._codice: False})
