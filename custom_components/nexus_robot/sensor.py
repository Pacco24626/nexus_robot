"""Sensori: batteria, stato, avviso, pulizia, totali, ricambi."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfArea, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, RICAMBI
from .entity import EntitaRobot
from .robot import Robot


@dataclass(frozen=True, kw_only=True)
class DescrizioneSensore(SensorEntityDescription):
    codice: str | None = None
    valore: Callable[[Robot], Any] | None = None


def _semplici(robot: Robot) -> list[DescrizioneSensore]:
    stati = robot.mappa.get("status", {}).get("valori") or []
    etichette = robot.mappa.get("fault", {}).get("etichette") or []
    descrizioni = [
        DescrizioneSensore(key="batteria", codice="electricity_left", device_class=SensorDeviceClass.BATTERY,
                           native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT),
        DescrizioneSensore(key="stato", codice="status", translation_key="stato", device_class=SensorDeviceClass.ENUM,
                           options=list(stati)),
        DescrizioneSensore(key="avviso", codice="fault", translation_key="avviso", device_class=SensorDeviceClass.ENUM,
                           options=["nessuno", *etichette, "sconosciuto"], valore=lambda r: r.avviso),
        DescrizioneSensore(key="area_pulizia", codice="clean_area", translation_key="area_pulizia",
                           device_class=SensorDeviceClass.AREA, native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
                           suggested_display_precision=0, state_class=SensorStateClass.MEASUREMENT),
        DescrizioneSensore(key="tempo_pulizia", codice="clean_time", translation_key="tempo_pulizia",
                           device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES,
                           suggested_display_precision=0, state_class=SensorStateClass.MEASUREMENT),
        DescrizioneSensore(key="area_totale", codice="total_clean_area", translation_key="area_totale",
                           device_class=SensorDeviceClass.AREA, native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
                           suggested_display_precision=0, state_class=SensorStateClass.TOTAL_INCREASING),
        DescrizioneSensore(key="tempo_totale", codice="total_clean_time", translation_key="tempo_totale",
                           device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES,
                           suggested_unit_of_measurement=UnitOfTime.HOURS, suggested_display_precision=0,
                           state_class=SensorStateClass.TOTAL_INCREASING),
        DescrizioneSensore(key="pulizie_totali", codice="total_clean_count", translation_key="pulizie_totali",
                           state_class=SensorStateClass.TOTAL_INCREASING),
        # l'ora la ricava l'integrazione da quando sale il contatore delle pulizie
        DescrizioneSensore(key="ultima_pulizia", codice="total_clean_count", translation_key="ultima_pulizia",
                           device_class=SensorDeviceClass.TIMESTAMP, valore=lambda r: r.ultima_pulizia),
    ]
    return [d for d in descrizioni if d.codice is None or robot.ha(d.codice)]


# Unita' che i robot dichiarano nella mappa del cloud -> unita' di Home Assistant,
# per i sensori di tempo e di superficie.
_UNITA_TEMPO = {"min": UnitOfTime.MINUTES, "mins": UnitOfTime.MINUTES, "minute": UnitOfTime.MINUTES,
                "minutes": UnitOfTime.MINUTES, "h": UnitOfTime.HOURS, "hour": UnitOfTime.HOURS,
                "hours": UnitOfTime.HOURS, "s": UnitOfTime.SECONDS, "sec": UnitOfTime.SECONDS,
                "second": UnitOfTime.SECONDS, "seconds": UnitOfTime.SECONDS}
_UNITA_AREA = {"㎡": UnitOfArea.SQUARE_METERS, "m²": UnitOfArea.SQUARE_METERS, "m2": UnitOfArea.SQUARE_METERS,
               "m^2": UnitOfArea.SQUARE_METERS, "sqm": UnitOfArea.SQUARE_METERS,
               "ft²": UnitOfArea.SQUARE_FEET, "ft2": UnitOfArea.SQUARE_FEET, "sqft": UnitOfArea.SQUARE_FEET}


def _unita(robot: Robot, d: DescrizioneSensore) -> str | None:
    """L'unita' dichiarata dal robot, se e' una che si capisce; se no quella prevista."""
    dichiarata = str(robot.mappa.get(d.codice or "", {}).get("unita") or "").strip().lower()
    if d.device_class == SensorDeviceClass.DURATION:
        return _UNITA_TEMPO.get(dichiarata, d.native_unit_of_measurement)
    if d.device_class == SensorDeviceClass.AREA:
        return _UNITA_AREA.get(dichiarata, d.native_unit_of_measurement)
    return d.native_unit_of_measurement


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    robot: Robot = hass.data[DOMAIN][entry.entry_id]
    entita: list[SensorEntity] = [SensoreRobot(robot, d) for d in _semplici(robot)]
    entita += [SensoreRicambio(robot, codice) for codice in RICAMBI if robot.ha(codice)]
    entita.append(SensoreFuoriRete(robot))
    async_add_entities(entita)


class SensoreRobot(EntitaRobot, SensorEntity):
    entity_description: DescrizioneSensore

    def __init__(self, robot: Robot, descrizione: DescrizioneSensore) -> None:
        super().__init__(robot, descrizione.key)
        self.entity_description = descrizione
        self._codice = descrizione.codice
        self._attr_native_unit_of_measurement = _unita(robot, descrizione)
        # superfici e minuti: interi, oppure i decimali che il robot dichiara
        # (12,5 m² con scale 1). Il tempo totale no: e' convertito in ore apposta.
        scala = robot.mappa.get(descrizione.codice or "", {}).get("scale")
        if scala and descrizione.suggested_display_precision == 0 and descrizione.suggested_unit_of_measurement is None:
            self._attr_suggested_display_precision = int(scala)

    @property
    def native_value(self) -> Any:
        d = self.entity_description
        if d.valore is not None:
            return d.valore(self.robot)
        valore = self.robot.valore(d.codice) if d.codice else None
        if d.device_class == SensorDeviceClass.ENUM and valore not in (d.options or []):
            return None
        return valore

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key == "avviso":
            return {"avvisi": self.robot.avvisi, "codice": self.robot.valore("fault")}
        return None


class SensoreFuoriRete(EntitaRobot, SensorEntity):
    """Da quando il robot non risponde: l'ora del suo ultimo dato.

    Sconosciuto finche' il robot risponde. Resta disponibile proprio quando il
    robot non lo e', e l'ora sopravvive ai riavvii di Home Assistant (la card la
    usa per «Non risponde dalle...», che col last_changed sbaglierebbe).
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "fuori_rete_dal"

    def __init__(self, robot: Robot) -> None:
        super().__init__(robot, "fuori_rete_dal")

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        return self.robot.fuori_rete_dal


class SensoreRicambio(EntitaRobot, SensorEntity):
    """Quanta vita resta a un ricambio, in percentuale, con la stima in giorni."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, robot: Robot, codice: str) -> None:
        chiave = RICAMBI[codice][0]
        super().__init__(robot, f"ricambio_{chiave}")
        self._codice = codice
        self._attr_translation_key = f"ricambio_{chiave}"

    @property
    def native_value(self) -> int | None:
        return self.robot.ricambio(self._codice)["percentuale"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.robot.ricambio(self._codice)
        giorni = r["giorni_stimati"]
        fine: datetime | None = dt_util.now() + timedelta(days=giorni) if giorni is not None else None
        return {
            "minuti_residui": r["minuti_residui"],
            "minuti_totali": r["minuti_totali"],
            "giorni_stimati": giorni,
            "data_stimata": fine.date().isoformat() if fine else None,
            "ritmo_minuti_al_giorno": round(self.robot.ritmo, 1) if self.robot.ritmo is not None else None,
        }
