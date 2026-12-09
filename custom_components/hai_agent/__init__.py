"""HAI: use an HAI container as a conversation agent in Assist.

Home Assistant offers the model no tools and no entity context here: the text the user says is
forwarded to the container, whose own agent (its safety rules and knowledge of the home) answers.

The container's status (connected to HAI Control, the budget in credits, the model, the commands,
the Builder) becomes read-only sensors (status.py), when the container has GET /api/status.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BadResponse, CannotConnect, HaiAgentClient, InvalidAuth, RateLimited
from .callers import CallerTracker
from .const import DOMAIN
from .status import (
    STATUS_KEY,
    HaiStatus,
    HaiStatusCoordinator,
    ensure_main_device,
    follow_status,
)

PLATFORMS = (Platform.CONVERSATION, Platform.SENSOR, Platform.BINARY_SENSOR)

type HaiAgentConfigEntry = ConfigEntry[HaiAgentClient]


async def async_setup_entry(hass: HomeAssistant, entry: HaiAgentConfigEntry) -> bool:
    client = HaiAgentClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_PASSWORD]
    )
    try:
        await client.async_check()
    except InvalidAuth as err:
        raise ConfigEntryAuthFailed from err
    except (CannotConnect, RateLimited, BadResponse) as err:
        # Down, or briefly locked out: Home Assistant retries by itself with growing pauses.
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = client
    # Which automation or script a message comes from (the container's History shows it).
    tracker = CallerTracker()
    for stop in tracker.start(hass):
        entry.async_on_unload(stop)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = tracker
    # The sensors: asked once now (a failure only makes them unavailable; the agents still load)
    coordinator = HaiStatusCoordinator(hass, entry, client)
    await coordinator.async_refresh()
    if coordinator.supported:
        status = HaiStatus(coordinator, ensure_main_device(hass, entry))
        hass.data.setdefault(STATUS_KEY, {})[entry.entry_id] = status
        entry.async_on_unload(follow_status(hass, entry, status))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HaiAgentConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        hass.data.get(STATUS_KEY, {}).pop(entry.entry_id, None)
    return unloaded
