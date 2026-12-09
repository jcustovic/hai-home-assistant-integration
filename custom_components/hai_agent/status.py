"""The container's status as sensors: one coordinator that asks GET /api/status once a minute,
and the two devices its entities belong to.

* **HAI** is the device the conversation agents already have; the main sensors join it.
* **HAI Builder (PRO)** is a second device, linked to the first, that exists only while the
  operator has enabled the Builder for this customer. When the container says the Builder is off,
  the device is removed with its entities, so nothing lingers as "unavailable"; when it comes back,
  the platforms add them again.

A container from before /api/status gets no sensors and is not asked again until the entry is
reloaded; the conversation agents work as before. Nothing here can change anything: read only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import HaiAgentClient, HaiError, InvalidAuth, StatusUnsupported
from .const import DOMAIN, STATUS_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)

STATUS_KEY = f"{DOMAIN}_status"  # hass.data[STATUS_KEY][entry_id] -> HaiStatus


class HaiStatusCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: HaiAgentClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="HAI status",
            update_interval=timedelta(seconds=STATUS_INTERVAL_SECONDS),
        )
        self._client = client
        self.supported = True

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._client.async_status()
        except StatusUnsupported:
            self.supported = False
            self.update_interval = None  # an older container: do not ask again
            raise UpdateFailed("the container has no status endpoint") from None
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed from err
        except HaiError as err:
            raise UpdateFailed(str(err)) from err


@dataclass
class HaiStatus:
    """Per entry: the coordinator, and which platforms have added their Builder entities."""

    coordinator: HaiStatusCoordinator
    main_device_id: str  # the HAI device's registry id: the Builder device hangs from it
    builder_added: set[str] = field(default_factory=set)
    builder_adders: list[Callable[[], None]] = field(default_factory=list)


def main_device(entry: ConfigEntry) -> dr.DeviceInfo:
    """The same device the conversation agents belong to."""
    return dr.DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="HAI",
        entry_type=dr.DeviceEntryType.SERVICE,
    )


def builder_identifier(entry: ConfigEntry) -> tuple[str, str]:
    return (DOMAIN, f"{entry.entry_id}_builder")


def builder_device(entry: ConfigEntry, main_device_id: str) -> dr.DeviceInfo:
    return dr.DeviceInfo(
        identifiers={builder_identifier(entry)},
        name="HAI Builder (PRO)",
        manufacturer="HAI",
        entry_type=dr.DeviceEntryType.SERVICE,
        via_device_id=main_device_id,
    )


@callback
def ensure_main_device(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The HAI device, created now if it is not there yet; its registry id."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **main_device(entry)
    )
    return device.id


def builder_enabled(data: dict[str, Any] | None) -> bool:
    return bool(data and (data.get("builder") or {}).get("enabled"))


@callback
def follow_status(hass: HomeAssistant, entry: ConfigEntry, status: HaiStatus) -> Callable[[], None]:
    """Keep the devices in step with the container: its version on the HAI device, and the
    Builder device present only while the Builder is enabled."""

    @callback
    def changed() -> None:
        data = status.coordinator.data
        if not data:
            return
        registry = dr.async_get(hass)
        main = registry.async_get(status.main_device_id)
        version = str(data.get("version") or "") or None
        if main is not None and version and main.sw_version != version:
            registry.async_update_device(main.id, sw_version=version)
        if builder_enabled(data):
            for add in status.builder_adders:
                add()
            return
        builder = registry.async_get_device_by_identifier(builder_identifier(entry), entry.entry_id)
        if builder is not None:
            registry.async_remove_device(builder.id)  # its entities go with it
        status.builder_added.clear()

    changed()  # what the first ask said: the version now, and a Builder device left from before
    return status.coordinator.async_add_listener(changed)


class HaiStatusEntity(CoordinatorEntity[HaiStatusCoordinator]):
    """An entity that shows one part of the status."""

    _attr_has_entity_name = True

    def __init__(self, status: HaiStatus, entry: ConfigEntry, key: str, *, builder: bool) -> None:
        super().__init__(status.coordinator)
        self._builder = builder
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = (
            builder_device(entry, status.main_device_id) if builder else main_device(entry)
        )

    @property
    def available(self) -> bool:
        if not super().available or not self.coordinator.data:
            return False
        return builder_enabled(self.coordinator.data) if self._builder else True

    def part(self, *path: str) -> Any:
        """A value of the status by its path, or None."""
        value: Any = self.coordinator.data or {}
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        return value
