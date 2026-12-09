"""Sensors of the container's status (read only): the budget in credits, the model, the commands,
and, on the HAI Builder (PRO) device while the Builder is enabled, its budget and its jobs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CREDITS
from .status import STATUS_KEY, HaiStatus, HaiStatusEntity, builder_enabled


def _budget(prefix: tuple[str, ...]) -> Callable[[HaiStatusEntity], dict[str, Any]]:
    def attributes(entity: HaiStatusEntity) -> dict[str, Any]:
        return {"cap": entity.part(*prefix, "cap"), "source": entity.part(*prefix, "source")}

    return attributes


def _time(value: Any) -> datetime | None:
    return dt_util.parse_datetime(value) if isinstance(value, str) and value else None


@dataclass(frozen=True, kw_only=True)
class HaiSensorDescription(SensorEntityDescription):
    path: tuple[str, ...]
    convert: Callable[[Any], Any] = lambda value: value
    attributes: Callable[[HaiStatusEntity], dict[str, Any]] | None = None


MAIN: tuple[HaiSensorDescription, ...] = (
    HaiSensorDescription(
        key="budget_used", path=("budget", "used_percent"),
        native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0, attributes=_budget(("budget",)),
    ),
    HaiSensorDescription(
        key="budget_spent", path=("budget", "used"), native_unit_of_measurement=CREDITS,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
        attributes=_budget(("budget",)),
    ),
    HaiSensorDescription(
        key="budget_remaining", path=("budget", "remaining"), native_unit_of_measurement=CREDITS,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
    ),
    HaiSensorDescription(
        key="chat_model", path=("model", "id"),
        attributes=lambda entity: {"set_by": entity.part("model", "set_by")},
    ),
    HaiSensorDescription(
        key="commands_today", path=("commands", "today"), state_class=SensorStateClass.MEASUREMENT,
    ),
    HaiSensorDescription(
        key="failed_commands_today", path=("commands", "failed_today"),
        state_class=SensorStateClass.MEASUREMENT,
    ),
    HaiSensorDescription(
        key="last_command", path=("commands", "last_at"),
        device_class=SensorDeviceClass.TIMESTAMP, convert=_time,
    ),
)
BUILDER: tuple[HaiSensorDescription, ...] = (
    HaiSensorDescription(
        key="builder_budget_used", path=("builder", "budget", "used_percent"),
        native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0, attributes=_budget(("builder", "budget")),
    ),
    HaiSensorDescription(
        key="builder_budget_spent", path=("builder", "budget", "used"),
        native_unit_of_measurement=CREDITS, state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2, attributes=_budget(("builder", "budget")),
    ),
    HaiSensorDescription(
        key="builder_proposals_waiting", path=("builder", "proposals_waiting"),
        state_class=SensorStateClass.MEASUREMENT,
    ),
    HaiSensorDescription(
        key="builder_jobs_last_day", path=("builder", "jobs_last_day"),
        state_class=SensorStateClass.MEASUREMENT,
        attributes=lambda entity: {
            "jobs_last_hour": entity.part("builder", "jobs_last_hour"),
            "jobs_per_hour_limit": entity.part("builder", "limits", "jobs_per_hour"),
            "jobs_per_day_limit": entity.part("builder", "limits", "jobs_per_day"),
        },
    ),
)


class HaiSensor(HaiStatusEntity, SensorEntity):
    entity_description: HaiSensorDescription

    def __init__(self, status: HaiStatus, entry: ConfigEntry, description: HaiSensorDescription,
                 *, builder: bool) -> None:  # fmt: skip
        super().__init__(status, entry, description.key, builder=builder)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.convert(self.part(*self.entity_description.path))

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        make = self.entity_description.attributes
        return make(self) if make is not None and self.coordinator.data else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    status: HaiStatus | None = hass.data.get(STATUS_KEY, {}).get(entry.entry_id)
    if status is None:
        return  # an older container: no status, no sensors
    async_add_entities(HaiSensor(status, entry, d, builder=False) for d in MAIN)

    @callback
    def add_builder() -> None:
        if "sensor" in status.builder_added:
            return
        status.builder_added.add("sensor")
        async_add_entities(HaiSensor(status, entry, d, builder=True) for d in BUILDER)

    status.builder_adders.append(add_builder)
    if builder_enabled(status.coordinator.data):
        add_builder()
