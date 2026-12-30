"""La base comune delle entita' di Nexus Robot Vacuum."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .robot import Robot


class EntitaRobot(Entity):
    """Un'entita' che segue un robot: si ridisegna quando il robot cambia."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # Il DP da cui dipende l'entita': senza valore l'entita' non e' disponibile.
    _codice: str | None = None

    def __init__(self, robot: Robot, chiave: str) -> None:
        self.robot = robot
        self._attr_unique_id = f"{robot.dev_id}_{chiave}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, robot.dev_id)},
            name=robot.nome,
            manufacturer="Tuya",
            model=robot.prodotto,
        )

    @property
    def available(self) -> bool:
        if not self.robot.disponibile:
            return False
        return self._codice is None or self.robot.valore(self._codice) is not None

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.robot.ascolta(self.async_write_ha_state))
