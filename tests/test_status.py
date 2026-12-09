"""The container's status as read-only sensors: on the HAI device, and on a HAI Builder (PRO)
device only while the Builder is enabled; nothing for an older container."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import jsonschema
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.hai_agent.const import DOMAIN
from tests.conftest import URL

CHECK = f"{URL}/api/auth/check"
STATUS = f"{URL}/api/status"
SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1] / "contract" / "chat-api" / "status_response.schema.json")
    .read_text()
)


def status(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "version": "0.1.0", "build": "abc123",
        "control": {"connected": True, "state": "connected", "since": "2026-12-09T08:00:00+00:00",
                    "last_error": ""},
        "home_assistant": {"reachable": True, "since": None, "reason": ""},
        "budget": {"source": "hai_control", "used": 1.25, "remaining": 3.75, "cap": 5.0,
                   "used_percent": 25.0},
        "model": {"id": "vendor/cheap", "set_by": "hai_control"},
        "commands": {"today": 7, "failed_today": 1, "last_at": "2026-12-09T08:30:00+00:00"},
        "support": {"allowed": True, "open": False},
        "builder": {"enabled": False},
    }  # fmt: skip
    body.update(over)
    jsonschema.validate(body, SCHEMA)  # the fake keeps to the pinned contract
    return body


BUILDER_ON = {
    "enabled": True, "ready": True, "waiting": "", "model": "vendor/smart",
    "budget": {"source": "hai_control", "used": 2.0, "remaining": 8.0, "cap": 10.0,
               "used_percent": 20.0},
    "proposals_waiting": 2, "running": 1, "jobs_last_hour": 1, "jobs_last_day": 3,
    "limits": {"jobs_per_hour": 5, "jobs_per_day": 20},
}  # fmt: skip


def entity(hass: HomeAssistant, entry: MockConfigEntry, key: str, domain: str = "sensor") -> str:
    found = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None, key
    return found


def builder_device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry | None:
    return dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, f"{entry.entry_id}_builder"), entry.entry_id
    )


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()


async def test_the_main_sensors_show_the_status(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CHECK, json={"status": "ok"})
    aioclient_mock.get(STATUS, json=status())
    await setup(hass, entry)

    used = hass.states.get(entity(hass, entry, "budget_used"))
    assert used is not None and float(used.state) == 25.0 and used.attributes["cap"] == 5.0
    spent = hass.states.get(entity(hass, entry, "budget_spent"))
    assert spent is not None and float(spent.state) == 1.25
    assert spent.attributes["unit_of_measurement"] == "credits"
    assert spent.attributes["source"] == "hai_control"
    remaining = hass.states.get(entity(hass, entry, "budget_remaining"))
    assert remaining is not None and float(remaining.state) == 3.75
    model = hass.states.get(entity(hass, entry, "chat_model"))
    assert model is not None and model.state == "vendor/cheap"
    assert model.attributes["set_by"] == "hai_control"
    today = hass.states.get(entity(hass, entry, "commands_today"))
    assert today is not None and today.state == "7"
    failed = hass.states.get(entity(hass, entry, "failed_commands_today"))
    assert failed is not None and failed.state == "1"
    last = hass.states.get(entity(hass, entry, "last_command"))
    assert last is not None and last.state.startswith("2026-12-09T08:30:00")

    control = hass.states.get(entity(hass, entry, "control_connected", "binary_sensor"))
    assert control is not None and control.state == STATE_ON
    reach = hass.states.get(entity(hass, entry, "home_assistant_reachable", "binary_sensor"))
    assert reach is not None and reach.state == STATE_ON
    support = hass.states.get(entity(hass, entry, "support_access_open", "binary_sensor"))
    assert support is not None and support.state == STATE_OFF
    assert support.attributes["allowed"] is True

    # they belong to the HAI device, which shows the container's version
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None and device.sw_version == "0.1.0"
    assert er.async_get(hass).async_get(entity(hass, entry, "budget_used")).device_id == device.id
    # and no Builder device while the Builder is off
    assert builder_device(hass, entry) is None


async def test_the_builder_device_comes_and_goes_with_the_builder(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CHECK, json={"status": "ok"})
    aioclient_mock.get(STATUS, json=status(builder=BUILDER_ON))
    await setup(hass, entry)
    devices = dr.async_get(hass)
    builder = builder_device(hass, entry)
    assert builder is not None and builder.name == "HAI Builder (PRO)"
    main = devices.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert main is not None and builder.via_device_id == main.id

    waiting = hass.states.get(entity(hass, entry, "builder_proposals_waiting"))
    assert waiting is not None and waiting.state == "2"
    jobs = hass.states.get(entity(hass, entry, "builder_jobs_last_day"))
    assert jobs is not None and jobs.state == "3" and jobs.attributes["jobs_per_day_limit"] == 20
    spent = hass.states.get(entity(hass, entry, "builder_budget_spent"))
    assert spent is not None and float(spent.state) == 2.0
    ready = hass.states.get(entity(hass, entry, "builder_ready", "binary_sensor"))
    assert ready is not None and ready.state == STATE_ON
    running = hass.states.get(entity(hass, entry, "builder_job_running", "binary_sensor"))
    assert running is not None and running.state == STATE_ON
    assert er.async_get(hass).async_get(entity(hass, entry, "builder_ready", "binary_sensor")
                                        ).device_id == builder.id  # fmt: skip

    # the operator switches the Builder off: the device goes, with its entities
    aioclient_mock.clear_requests()
    aioclient_mock.get(STATUS, json=status())
    await tick(hass)
    assert builder_device(hass, entry) is None
    registry = er.async_get(hass)
    assert registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_builder_proposals_waiting"
    ) is None
    assert hass.states.get(entity(hass, entry, "budget_used")) is not None  # the rest stays

    # and on again: it comes back
    aioclient_mock.clear_requests()
    aioclient_mock.get(STATUS, json=status(builder=BUILDER_ON))
    await tick(hass)
    assert builder_device(hass, entry) is not None
    waiting = hass.states.get(entity(hass, entry, "builder_proposals_waiting"))
    assert waiting is not None and waiting.state == "2"


async def test_an_older_container_gets_no_sensors_and_is_not_asked_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CHECK, json={"status": "ok"})
    aioclient_mock.get(STATUS, status=404, json={"detail": "Not Found"})
    await setup(hass, entry)
    assert er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_budget_used"
    ) is None
    asked = sum(1 for call in aioclient_mock.mock_calls if str(call[1]).endswith("/api/status"))
    await tick(hass)
    await tick(hass)
    again = sum(1 for call in aioclient_mock.mock_calls if str(call[1]).endswith("/api/status"))
    assert asked == 1 and again == 1
    assert hass.states.get("conversation.hai_your_home_ai_agent") is not None  # still an agent


async def test_a_container_that_is_away_makes_the_sensors_unavailable_then_back(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CHECK, json={"status": "ok"})
    aioclient_mock.get(STATUS, json=status())
    await setup(hass, entry)
    used = entity(hass, entry, "budget_used")
    aioclient_mock.clear_requests()
    aioclient_mock.get(STATUS, status=500, text="down")
    await tick(hass)
    state = hass.states.get(used)
    assert state is not None and state.state == STATE_UNAVAILABLE
    aioclient_mock.clear_requests()
    aioclient_mock.get(STATUS, json=status(budget={
        "source": "estimate", "used": 0.5, "remaining": None, "cap": None, "used_percent": None,
    }))  # fmt: skip
    await tick(hass)
    spent = hass.states.get(entity(hass, entry, "budget_spent"))
    assert spent is not None and float(spent.state) == 0.5 and spent.attributes["cap"] is None
    state = hass.states.get(used)
    assert state is not None and state.state == "unknown"  # no cap known: no share
