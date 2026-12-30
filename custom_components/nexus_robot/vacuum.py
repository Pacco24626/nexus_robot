"""L'aspirapolvere: stato, comandi, potenza di aspirazione."""

from __future__ import annotations

import json
from typing import Any

from homeassistant.components.vacuum import StateVacuumEntity, VacuumActivity, VacuumEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EntitaRobot
from .robot import Robot


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Aspirapolvere(robot)])


class Aspirapolvere(EntitaRobot, StateVacuumEntity):
    _attr_name = None
    _attr_translation_key = "robot"
    _codice = "status"

    def __init__(self, robot: Robot) -> None:
        super().__init__(robot, "robot")
        funzioni = VacuumEntityFeature.STATE | VacuumEntityFeature.SEND_COMMAND
        if robot.ha("power_go"):
            funzioni |= VacuumEntityFeature.START | VacuumEntityFeature.STOP
        if robot.ha("pause"):
            funzioni |= VacuumEntityFeature.PAUSE
        if robot.ha("switch_charge"):
            funzioni |= VacuumEntityFeature.RETURN_HOME
        if robot.ha("seek"):
            funzioni |= VacuumEntityFeature.LOCATE
        if "part" in robot.mappa.get("mode", {}).get("valori", []):
            funzioni |= VacuumEntityFeature.CLEAN_SPOT
        velocita = [v for v in robot.mappa.get("suction", {}).get("valori", []) if v != "closed"]
        if velocita:
            funzioni |= VacuumEntityFeature.FAN_SPEED
            self._attr_fan_speed_list = velocita
        self._attr_supported_features = funzioni

    @property
    def activity(self) -> VacuumActivity | None:
        attivita = self.robot.attivita
        return VacuumActivity(attivita) if attivita else None

    @property
    def fan_speed(self) -> str | None:
        return self.robot.valore("suction")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Quello che serve alla card per disegnare senza cercare altre entita'."""
        return {
            "stato_robot": self.robot.valore("status"),
            "batteria": self.robot.valore("electricity_left"),
            "avvisi": self.robot.avvisi,
            "area_pulizia": self.robot.valore("clean_area"),
            "tempo_pulizia": self.robot.valore("clean_time"),
            "acqua": self.robot.valore("cistern"),
        }

    async def async_start(self, **kwargs: Any) -> None:
        # In pausa si riprende togliendo la pausa; altrimenti si avvia.
        if self.robot.valore("status") == "paused" and self.robot.ha("pause"):
            await self.robot.manda(pause=False)
        else:
            await self.robot.manda(power_go=True)

    async def async_stop(self, **kwargs: Any) -> None:
        await self.robot.manda(power_go=False)

    async def async_pause(self, **kwargs: Any) -> None:
        await self.robot.manda(pause=True)

    async def async_return_to_base(self, **kwargs: Any) -> None:
        await self.robot.manda(switch_charge=True)

    async def async_locate(self, **kwargs: Any) -> None:
        await self.robot.manda(seek=True)

    async def async_clean_spot(self, **kwargs: Any) -> None:
        await self.robot.manda(mode="part")

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        if fan_speed not in (self._attr_fan_speed_list or []):
            raise HomeAssistantError(f"Potenza «{fan_speed}» non prevista: {', '.join(self._attr_fan_speed_list or [])}")
        await self.robot.manda(suction=fan_speed)

    async def async_send_command(self, command: str, params: dict[str, Any] | list[Any] | None = None, **kwargs: Any) -> None:
        """Comandi grezzi, per chi sa cosa fa.

        - ``command: dps``, ``params: {"25": true}`` manda i DP per numero;
        - ``command: <codice>``, ``params: {"value": ...}`` (o ``[valore]``) manda un DP per nome.
        """
        if command == "dps":
            if not isinstance(params, dict) or not params:
                raise HomeAssistantError('Per «dps» servono i DP, es. params: {"25": true}')
            await self.robot.manda_dp({str(k): v for k, v in params.items()})
            return
        if isinstance(params, dict) and "value" in params:
            valore = params["value"]
        elif isinstance(params, list) and params:
            valore = params[0]
        else:
            raise HomeAssistantError(f"Per «{command}» serve un valore: params: {json.dumps({'value': '...'})}")
        await self.robot.manda(**{command: valore})
