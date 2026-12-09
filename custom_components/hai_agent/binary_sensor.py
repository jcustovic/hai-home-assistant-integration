"""Binary sensors of the container's status (read only): connected to HAI Control, Home
Assistant reachable, support access open, and, while the Builder is enabled, whether it is ready
and whether a job is running."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .status import STATUS_KEY, HaiStatus, HaiStatusEntity, builder_enabled


@dataclass(frozen=True, kw_only=True)
class HaiBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[HaiStatusEntity], bool | None]
    attributes: Callable[[HaiStatusEntity], dict[str, Any]] | None = None


MAIN: tuple[HaiBinaryDescription, ...] = (
    HaiBinaryDescription(
        key="control_connected", device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value=lambda e: bool(e.part("control", "connected")),
        attributes=lambda e: {
            "state": e.part("control", "state"), "since": e.part("control", "since"),
            "last_error": e.part("control", "last_error") or None,
        },
    ),
    HaiBinaryDescription(
        key="home_assistant_reachable", device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value=lambda e: e.part("home_assistant", "reachable"),
        attributes=lambda e: {
            "since": e.part("home_assistant", "since"),
            "reason": e.part("home_assistant", "reason") or None,
        },
    ),
    HaiBinaryDescription(
        key="support_access_open",
        value=lambda e: bool(e.part("support", "open")),
        attributes=lambda e: {"allowed": e.part("support", "allowed")},
    ),
)
BUILDER: tuple[HaiBinaryDescription, ...] = (
    HaiBinaryDescription(
        key="builder_ready",
        value=lambda e: bool(e.part("builder", "ready")),
        attributes=lambda e: {
            "waiting": e.part("builder", "waiting") or None, "model": e.part("builder", "model"),
        },
    ),
    HaiBinaryDescription(
        key="builder_job_running", device_class=BinarySensorDeviceClass.RUNNING,
        value=lambda e: bool(e.part("builder", "running")),
    ),
)


class HaiBinarySensor(HaiStatusEntity, BinarySensorEntity):
    entity_description: HaiBinaryDescription

    def __init__(self, status: HaiStatus, entry: ConfigEntry, description: HaiBinaryDescription,
                 *, builder: bool) -> None:  # fmt: skip
        super().__init__(status, entry, description.key, builder=builder)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        make = self.entity_description.attributes
        return make(self) if make is not None and self.coordinator.data else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    status: HaiStatus | None = hass.data.get(STATUS_KEY, {}).get(entry.entry_id)
    if status is None:
        return
    async_add_entities(HaiBinarySensor(status, entry, d, builder=False) for d in MAIN)

    @callback
    def add_builder() -> None:
        if "binary_sensor" in status.builder_added:
            return
        status.builder_added.add("binary_sensor")
        async_add_entities(HaiBinarySensor(status, entry, d, builder=True) for d in BUILDER)

    status.builder_adders.append(add_builder)
    if builder_enabled(status.coordinator.data):
        add_builder()
