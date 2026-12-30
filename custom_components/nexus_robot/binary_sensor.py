"""Il robot ha un problema: uno o piu' avvisi accesi."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EntitaRobot
from .robot import Robot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    if robot.ha("fault"):
        async_add_entities([Problema(robot)])


class Problema(EntitaRobot, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problema"
    _codice = "fault"

    def __init__(self, robot: Robot) -> None:
        super().__init__(robot, "problema")

    @property
    def is_on(self) -> bool:
        # il DP intero, non solo i bit con un nome: un avviso senza nome e' sempre un avviso
        return bool(self.robot.valore("fault"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"avvisi": self.robot.avvisi}
