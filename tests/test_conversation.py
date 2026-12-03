"""The conversation agent: what goes to the container, what comes back, what is never sent."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aiohttp
import jsonschema
import pytest
from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from tests.conftest import PASSWORD, URL

CHECK = f"{URL}/api/auth/check"
CHAT = f"{URL}/api/chat"
AGENT = "conversation.hai_your_home_ai_agent"  # named after the entry title
CONTRACT = Path(__file__).resolve().parents[1] / "contract" / "chat-api"


def _schema(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((CONTRACT / name).read_text())
    return data


@pytest.fixture
async def container(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> AiohttpClientMocker:
    """A set-up entry; tests then say how the container answers /api/chat."""
    aioclient_mock.get(CHECK, json={"status": "ok"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return aioclient_mock


def _chat_requests(mock: AiohttpClientMocker) -> list[dict[str, Any]]:
    return [call[2] for call in mock.mock_calls if str(call[1]) == CHAT]


async def _say(
    hass: HomeAssistant, text: str, conversation_id: str | None = None, language: str = "en"
) -> conversation.ConversationResult:
    return await conversation.async_converse(
        hass, text, conversation_id, Context(), language=language, agent_id=AGENT
    )


def _spoken(result: conversation.ConversationResult) -> str:
    return str(result.response.speech["plain"]["speech"])


async def test_the_agent_is_registered_and_speaks_every_language(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    state = hass.states.get(AGENT)
    assert state is not None
    agent = conversation.async_get_agent(hass, AGENT)
    assert agent is not None and agent.supported_languages == "*"


async def test_the_text_goes_to_the_container_and_its_reply_comes_back(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "The kitchen light is on."})

    result = await _say(hass, "turn on the kitchen light", language="de")

    assert _spoken(result) == "The kitchen light is on."
    (sent,) = _chat_requests(container)
    assert sent["text"] == "turn on the kitchen light"
    assert sent["source"] == "ha" and sent["language"] == "de"
    assert sent["session_id"] == result.conversation_id  # Home Assistant's id is the session
    jsonschema.validate(sent, _schema("chat_request.schema.json"))  # what the container accepts
    chat_call = next(c for c in container.mock_calls if str(c[1]) == CHAT)
    assert chat_call[3]["Authorization"] == f"Bearer {PASSWORD}"


async def test_a_follow_up_is_the_same_session_so_a_yes_can_release_a_held_action(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(
        CHAT, json={"session_id": "x", "text": "Do you want me to unlock the front door?"}
    )
    first = await _say(hass, "unlock the front door")
    assert first.continue_conversation is True  # a voice satellite keeps listening for the answer

    container.clear_requests()
    container.post(CHAT, json={"session_id": "x", "text": "Done, the door is unlocked."})
    second = await _say(hass, "yes", conversation_id=first.conversation_id)

    assert second.conversation_id == first.conversation_id
    assert _chat_requests(container)[0]["session_id"] == first.conversation_id
    assert second.continue_conversation is False


async def test_two_conversations_are_two_sessions(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    a = await _say(hass, "one")
    b = await _say(hass, "two")
    ids = [r["session_id"] for r in _chat_requests(container)]
    assert ids == [a.conversation_id, b.conversation_id] and ids[0] != ids[1]


async def test_a_provider_failure_is_read_out_like_any_other_reply(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    reply = {"session_id": "x", "text": "I'm out of credits.", "error_kind": "out_of_credits",
             "error_detail": "spend cap reached"}
    jsonschema.validate(reply, _schema("chat_response.schema.json"))
    container.post(CHAT, json=reply)
    assert _spoken(await _say(hass, "hello")) == "I'm out of credits."


async def test_home_assistant_never_sends_its_tools_or_prompt(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    await _say(hass, "hello")
    (sent,) = _chat_requests(container)
    assert set(sent) <= {"session_id", "text", "language", "source", "caller"}  # contract fields
    assert "mode" not in sent  # the normal agent says nothing about a mode: older containers work


@pytest.mark.parametrize("language", ["en", "pt-BR", "zh-Hans", "de"])
async def test_languages_home_assistant_uses_pass_the_containers_check(
    hass: HomeAssistant, container: AiohttpClientMocker, language: str
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    await _say(hass, "hi", language=language)
    jsonschema.validate(_chat_requests(container)[0], _schema("chat_request.schema.json"))


async def test_a_very_long_message_is_cut_to_what_the_container_accepts(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    await _say(hass, "a" * 6000)
    sent = _chat_requests(container)[0]
    assert len(sent["text"]) == 4000
    jsonschema.validate(sent, _schema("chat_request.schema.json"))


async def test_a_very_long_conversation_id_is_replaced_by_a_stable_short_one(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    long_id = "c" * 300
    await _say(hass, "one", conversation_id=long_id)
    await _say(hass, "two", conversation_id=long_id)
    first, second = _chat_requests(container)
    assert first["session_id"] == second["session_id"] and len(first["session_id"]) <= 100
    jsonschema.validate(first, _schema("chat_request.schema.json"))


@pytest.mark.parametrize(
    ("mock", "expected"),
    [
        ({"exc": aiohttp.ClientConnectionError()}, "I can't reach HAI right now"),
        ({"exc": TimeoutError()}, "I can't reach HAI right now"),
        ({"status": 429, "json": {"detail": "slow down"}, "headers": {"Retry-After": "12"}},
         "Try again in 12 seconds"),
        ({"status": 422, "json": {"detail": "x"}}, "Something went wrong"),
        ({"status": 500, "text": "boom"}, "Something went wrong"),
        ({"status": 200, "json": {"unexpected": True}}, "Something went wrong"),
    ],
)
async def test_every_failure_is_told_to_the_user_in_plain_words_without_a_question(
    hass: HomeAssistant, container: AiohttpClientMocker, mock: dict[str, Any], expected: str
) -> None:
    container.post(CHAT, **mock)
    result = await _say(hass, "hello")
    assert expected in _spoken(result)
    assert result.continue_conversation is False  # an error must not keep a satellite listening


async def test_a_refused_password_is_told_and_asks_for_a_new_one(
    hass: HomeAssistant, container: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    container.post(CHAT, status=401, json={"detail": "invalid or missing chat token"})
    result = await _say(hass, "hello")
    assert "did not accept the saved password" in _spoken(result)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler("hai_agent")
    assert [f["context"]["source"] for f in flows] == ["reauth"]


@pytest.mark.parametrize(
    ("health", "expected"),
    [
        ({"json": {"status": "setup"}}, "is not set up yet"),  # re-enrolled: back on its setup page
        ({"json": {"status": "ok"}}, "Something went wrong"),  # running but no /api/chat: odd
        ({"exc": aiohttp.ClientConnectionError()}, "Something went wrong"),
    ],
)
async def test_a_container_sent_back_to_setup_says_so_instead_of_something_went_wrong(
    hass: HomeAssistant, container: AiohttpClientMocker, health: dict[str, Any], expected: str
) -> None:
    container.post(CHAT, status=404, json={"detail": "Not Found"})
    container.get(f"{URL}/healthz", **health)
    result = await _say(hass, "hello")
    assert expected in _spoken(result)
    assert result.continue_conversation is False


async def test_an_automation_gets_the_reply_back_from_conversation_process(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    """What an automation does: call `conversation.process` and keep the answer in a variable."""
    container.post(CHAT, json={"session_id": "x", "text": "true"})

    response = await hass.services.async_call(
        "conversation",
        "process",
        {"text": "Should we close the window? Answer only true or false.", "agent_id": AGENT},
        blocking=True,
        return_response=True,
    )

    assert response is not None
    assert response["response"]["speech"]["plain"]["speech"] == "true"
    assert response["response"]["response_type"] == "action_done"
    (sent,) = _chat_requests(container)
    assert sent["text"] == "Should we close the window? Answer only true or false."


READ_ONLY_AGENT = "conversation.hai_your_home_ai_agent_read_only"


async def _say_read_only(
    hass: HomeAssistant, text: str, conversation_id: str | None = None
) -> conversation.ConversationResult:
    return await conversation.async_converse(
        hass, text, conversation_id, Context(), language="en", agent_id=READ_ONLY_AGENT
    )


async def test_there_are_two_agents_the_normal_one_and_a_read_only_one(
    hass: HomeAssistant, container: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    normal = conversation.async_get_agent(hass, AGENT)
    read_only = conversation.async_get_agent(hass, READ_ONLY_AGENT)
    assert normal is not None and read_only is not None and normal is not read_only
    # the entry-keyed registration (how older voice assistants refer to it) is the normal agent's
    assert conversation.async_get_agent(hass, entry.entry_id) is normal
    assert read_only.supported_languages == "*"
    # one device, two entities, and the normal one is still the entry-keyed agent
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    a, b = registry.async_get(AGENT), registry.async_get(READ_ONLY_AGENT)
    assert a is not None and b is not None and a.device_id == b.device_id
    assert a.unique_id != b.unique_id


async def test_the_read_only_agent_tells_the_container_so_and_the_normal_one_does_not(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "true"})
    result = await _say_read_only(hass, "Should we close it? Answer only true or false.")
    assert _spoken(result) == "true"
    await _say(hass, "turn on the kitchen light")
    read_only_body, normal_body = _chat_requests(container)
    assert read_only_body["mode"] == "read_only" and "mode" not in normal_body
    jsonschema.validate(read_only_body, _schema("chat_request.schema.json"))


async def test_an_automation_can_call_the_read_only_agent_and_get_its_answer(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "false"})
    response = await hass.services.async_call(
        "conversation", "process",
        {"text": "automation.window_alert fired. Close the window? true or false",
         "agent_id": READ_ONLY_AGENT},
        blocking=True, return_response=True,
    )
    assert response is not None
    assert response["response"]["speech"]["plain"]["speech"] == "false"
    assert _chat_requests(container)[0]["mode"] == "read_only"


async def test_an_older_container_that_does_not_know_the_mode_is_told_plainly(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, status=422, json={"detail": "extra fields not permitted"})
    result = await _say_read_only(hass, "hello")
    assert "too old" in _spoken(result) and "?" not in _spoken(result)


async def test_a_refused_body_is_not_blamed_on_the_mode_for_the_normal_agent(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, status=422, json={"detail": "something else"})
    assert "Something went wrong" in _spoken(await _say(hass, "hello"))


async def test_a_conversation_started_with_the_other_agent_is_told_plainly(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, status=409, json={"detail": "started in the other mode"})
    result = await _say_read_only(hass, "hello")
    assert "other HAI agent" in _spoken(result) and result.continue_conversation is False


async def test_removing_the_integration_removes_both_agents(
    hass: HomeAssistant, container: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for agent in (AGENT, READ_ONLY_AGENT):
        state = hass.states.get(agent)
        assert state is not None and state.state == "unavailable"


async def test_a_message_from_an_automation_says_which_one(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "true"})
    # what Home Assistant does when an automation starts: it fires this with the run's context,
    # and the actions (here a conversation call) then run with that same context
    context = Context()
    hass.bus.async_fire(
        "automation_triggered",
        {"name": "Close the window when it rains", "entity_id": "automation.close_window"},
        context=context,
    )
    await hass.async_block_till_done()

    await conversation.async_converse(
        hass, "close it?", None, context, language="en", agent_id=AGENT + "_read_only"
    )

    (sent,) = _chat_requests(container)
    assert sent["caller"] == {
        "kind": "automation",
        "entity_id": "automation.close_window",
        "name": "Close the window when it rains",
    }
    jsonschema.validate(sent, _schema("chat_request.schema.json"))


async def test_a_script_is_named_unless_an_automation_started_it(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    alone, from_automation = Context(), Context()
    hass.bus.async_fire(
        "script_started", {"name": "Night", "entity_id": "script.night"}, context=alone
    )
    hass.bus.async_fire(  # an automation, then the script it calls: the same context
        "automation_triggered", {"name": "Bedtime", "entity_id": "automation.bedtime"},
        context=from_automation,
    )
    hass.bus.async_fire(
        "script_started", {"name": "Night", "entity_id": "script.night"}, context=from_automation
    )
    await hass.async_block_till_done()

    await _say_with(hass, "one", alone)
    await _say_with(hass, "two", from_automation)

    first, second = _chat_requests(container)
    assert first["caller"]["kind"] == "script" and first["caller"]["name"] == "Night"
    assert second["caller"]["kind"] == "automation" and second["caller"]["name"] == "Bedtime"


async def test_a_person_in_assist_is_not_an_automation(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    await _say_with(hass, "hello", Context(user_id="a-person"))
    await _say_with(hass, "hello again", Context(parent_id="something-we-did-not-see"))
    await _say_with(hass, "and again", Context())

    person, unknown, nothing = _chat_requests(container)
    assert person["caller"] == {"kind": "assist"}
    assert unknown["caller"] == {"kind": "other"}
    assert "caller" not in nothing  # nothing known: the container shows only "Home Assistant"
    for sent in (person, unknown, nothing):
        jsonschema.validate(sent, _schema("chat_request.schema.json"))


async def test_the_caller_is_never_part_of_what_the_model_reads(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    context = Context()
    hass.bus.async_fire(
        "automation_triggered", {"name": "Secret name", "entity_id": "automation.s"},
        context=context,
    )
    await hass.async_block_till_done()
    await _say_with(hass, "hello", context)
    (sent,) = _chat_requests(container)
    assert sent["text"] == "hello"  # the name travels beside the text, not inside it


async def test_old_runs_are_forgotten_so_the_list_stays_small(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    from custom_components.hai_agent.callers import REMEMBER

    first = Context()
    hass.bus.async_fire(
        "automation_triggered", {"name": "Old", "entity_id": "automation.old"}, context=first
    )
    for i in range(REMEMBER):
        hass.bus.async_fire(
            "automation_triggered",
            {"name": f"n{i}", "entity_id": f"automation.n{i}"},
            context=Context(),
        )
    await hass.async_block_till_done()
    container.post(CHAT, json={"session_id": "x", "text": "ok"})
    await _say_with(hass, "hello", first)
    (sent,) = _chat_requests(container)
    assert "caller" not in sent


async def _say_with(
    hass: HomeAssistant, text: str, context: Context
) -> conversation.ConversationResult:
    return await conversation.async_converse(
        hass, text, None, context, language="en", agent_id=AGENT
    )


async def test_an_automation_over_its_limit_hears_why(
    hass: HomeAssistant, container: AiohttpClientMocker
) -> None:
    # the container refuses an automation that asked too often with a normal reply (roadmap P6)
    reply = {
        "session_id": "x",
        "text": 'The automation "Rain" has asked HAI 12 times in the last hour, the most allowed '
        "(12). It can ask again in 10 min.",
        "error_kind": "automation_limit",
        "error_detail": "per_automation_per_hour: 12 of 12; again in 600 s",
    }
    jsonschema.validate(reply, _schema("chat_response.schema.json"))
    container.post(CHAT, json=reply)
    assert _spoken(await _say(hass, "close it?")) == reply["text"]
