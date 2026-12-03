"""The conversation agent: forwards what the user says to the container and returns its reply.

The LLM API of Home Assistant is deliberately never requested (no `async_provide_llm_data`), so
the model gets no tools, no system prompt and no entity context from Home Assistant. The
container's agent decides, acts through its own safety policy, and asks the user to confirm
sensitive actions. Such a question ends in "?", so a voice satellite keeps listening, and the
answer arrives in the same Home Assistant conversation, which is the container's session.
"""

from __future__ import annotations

import logging
from typing import Literal

from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HaiAgentConfigEntry
from .api import (
    BadResponse,
    CannotConnect,
    ContainerInSetup,
    HaiError,
    InvalidAuth,
    ModeConflict,
    RateLimited,
    ReadOnlyUnsupported,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# What the user hears when something is wrong. No question marks: that would keep a satellite
# listening.
MESSAGE_CANNOT_CONNECT = "I can't reach HAI right now. Check that it is running."
MESSAGE_INVALID_AUTH = (
    "HAI did not accept the saved password. Please enter it again in Home Assistant."
)
MESSAGE_UNEXPECTED = "Something went wrong while talking to HAI."
MESSAGE_IN_SETUP = (
    "HAI is not set up yet. Finish its setup on its own page, then try again."
)
MESSAGE_READ_ONLY_UNSUPPORTED = (
    "This HAI container is too old for the read-only agent. Update the container."
)
MESSAGE_MODE_CONFLICT = (
    "That conversation was started with the other HAI agent. Start a new conversation."
)


def message_rate_limited(retry_after: int | None) -> str:
    wait = f" Try again in {retry_after} seconds." if retry_after else " Try again in a moment."
    return f"HAI is busy.{wait}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaiAgentConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [HaiAgentConversationEntity(entry), HaiAgentConversationEntity(entry, read_only=True)]
    )


class HaiAgentConversationEntity(
    conversation.ConversationEntity, conversation.AbstractConversationAgent
):
    """The agent. With `read_only` it is the second one: the container's read-only agent, which
    looks things up and answers but changes nothing (for an automation that asks "should we?").
    Both belong to the same device and the same container; they differ in the `mode` sent."""

    _attr_has_entity_name = True

    def __init__(self, entry: HaiAgentConfigEntry, read_only: bool = False) -> None:
        self.entry = entry
        self._read_only = read_only
        self._attr_name = "Read only" if read_only else None
        self._attr_unique_id = f"{entry.entry_id}_read_only" if read_only else entry.entry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="HAI",
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if not self._read_only:
            # The entry-keyed registration is for the normal agent only: a second one under the
            # same key would replace it. The read-only agent is found by its entity id.
            conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        if not self._read_only:
            conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL  # the container's model answers in whatever language it is spoken to

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        text = await self._ask(chat_log.conversation_id, user_input)
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=text)
        )
        return conversation.async_get_result_from_chat_log(user_input, chat_log)

    def _caller(self, user_input: conversation.ConversationInput) -> dict[str, str] | None:
        """What started this message (an automation, a script, a person), for the container's
        History; None when Home Assistant does not say."""
        tracker = self.hass.data.get(DOMAIN, {}).get(self.entry.entry_id)
        caller = tracker.who(user_input.context) if tracker is not None else None
        return caller.as_body() if caller is not None else None

    async def _ask(self, conversation_id: str, user_input: conversation.ConversationInput) -> str:
        """The reply to speak: the container's answer, or a plain explanation of what failed."""
        try:
            reply = await self.entry.runtime_data.async_chat(
                conversation_id,
                user_input.text,
                user_input.language,
                read_only=self._read_only,
                caller=self._caller(user_input),
            )
        except InvalidAuth:
            self.entry.async_start_reauth(self.hass)
            return MESSAGE_INVALID_AUTH
        except CannotConnect:
            return MESSAGE_CANNOT_CONNECT
        except RateLimited as err:
            return message_rate_limited(err.retry_after)
        except ContainerInSetup:
            return MESSAGE_IN_SETUP
        except ReadOnlyUnsupported:
            return MESSAGE_READ_ONLY_UNSUPPORTED
        except ModeConflict:
            return MESSAGE_MODE_CONFLICT
        except BadResponse:
            _LOGGER.warning("HAI answered in an unexpected way", exc_info=True)
            return MESSAGE_UNEXPECTED
        except HaiError:
            _LOGGER.exception("Unexpected error from HAI")
            return MESSAGE_UNEXPECTED
        if reply.error_kind:
            _LOGGER.debug("The AI provider failed: %s (%s)", reply.error_kind, reply.error_detail)
        return reply.text or MESSAGE_UNEXPECTED
