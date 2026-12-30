"""Volume della voce del robot."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EntitaRobot
from .robot import Robot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    if robot.ha("volume_set"):
        async_add_entities([Volume(robot)])


class Volume(EntitaRobot, NumberEntity):
    _attr_translation_key = "volume"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_native_step = 1
    _codice = "volume_set"

    def __init__(self, robot: Robot) -> None:
        super().__init__(robot, "volume")
        riga = robot.mappa["volume_set"]
        self._attr_native_min_value = riga.get("min", 0)
        self._attr_native_max_value = riga.get("max", 100)

    @property
    def native_value(self) -> float | None:
        return self.robot.valore("volume_set")

    async def async_set_native_value(self, value: float) -> None:
        await self.robot.manda(volume_set=int(round(value)))
