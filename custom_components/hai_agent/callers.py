"""Who started a message: an automation, a script, a person using Assist.

Home Assistant gives a conversation agent no name for the automation that called it, only the
`Context` of the call. That context is the one the automation (or script) was started with, and
Home Assistant fires `automation_triggered` / `script_started` with the same context when the
actions begin, so remembering the last few of those events tells which automation a call came from.

What is found is sent to the container as `caller` and shown in its History tab, so the owner can
see that an automation spent a command and which one. It is never part of what the model reads.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from homeassistant.core import Context, Event, HomeAssistant, callback

AUTOMATION_TRIGGERED = "automation_triggered"
SCRIPT_STARTED = "script_started"
REMEMBER = 256  # runs kept; an automation's actions start before it asks, so a short list is enough
MAX_NAME_CHARS = 200
MAX_ENTITY_ID_CHARS = 255


@dataclass(frozen=True)
class Caller:
    """What started a message. `kind` is "automation", "script", "assist" or "other"."""

    kind: str
    entity_id: str = ""
    name: str = ""

    def as_body(self) -> dict[str, str]:
        body = {"kind": self.kind}
        if self.entity_id:
            body["entity_id"] = self.entity_id[:MAX_ENTITY_ID_CHARS]
        if self.name:
            body["name"] = self.name[:MAX_NAME_CHARS]
        return body


class CallerTracker:
    """Remembers which automation or script each recent run belongs to, by context id."""

    def __init__(self) -> None:
        self._runs: OrderedDict[str, Caller] = OrderedDict()

    def start(self, hass: HomeAssistant) -> list[Any]:
        """Begin listening. Returns the functions that stop it."""
        return [
            hass.bus.async_listen(AUTOMATION_TRIGGERED, self._on_automation),
            hass.bus.async_listen(SCRIPT_STARTED, self._on_script),
        ]

    @callback
    def _on_automation(self, event: Event) -> None:
        self._remember(event, "automation", replace=True)

    @callback
    def _on_script(self, event: Event) -> None:
        # A script an automation calls shares the automation's context: the automation stays
        # the answer, because it is what the owner set up.
        self._remember(event, "script", replace=False)

    def _remember(self, event: Event, kind: str, *, replace: bool) -> None:
        entity_id = event.data.get("entity_id")
        name = event.data.get("name")
        if not isinstance(entity_id, str):
            return
        key = event.context.id
        if key in self._runs and not replace:
            return
        self._runs[key] = Caller(kind, entity_id, name if isinstance(name, str) else "")
        self._runs.move_to_end(key)
        while len(self._runs) > REMEMBER:
            self._runs.popitem(last=False)

    def who(self, context: Context) -> Caller | None:
        """The caller of a message made with this context, or None when nothing is known (the
        container then shows only that it came from Home Assistant)."""
        for key in (context.id, context.parent_id):
            if key is not None and (found := self._runs.get(key)) is not None:
                return found
        if context.user_id:
            return Caller("assist")  # a person, in Assist's chat or by voice
        if context.parent_id:
            return Caller("other")  # started by something Home Assistant did, not by a person
        return None
