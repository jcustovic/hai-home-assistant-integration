<img src="docs/logo.png" alt="HAI" height="64">

# HAI - Your home AI Agent: Home Assistant integration

Talk to **HAI**, your home AI agent, in **Assist**, typed or on a voice satellite, use it in your **automations**,
and see **how HAI is doing** as sensors. HAI itself runs as the add-on
[`jcustovic/hai-home-assistant-addon`](https://github.com/jcustovic/hai-home-assistant-addon) (or the same container
in Docker); this integration connects Home Assistant to it.

What it adds:

- **A conversation agent**, *HAI - Your home AI Agent*, to choose in a voice assistant.
- **A read-only agent**, *HAI - Your home AI Agent Read only*, for automations: it looks and answers, and can never
  change anything.
- **Sensors** on the **HAI** device (connection, budget, model, today's commands) and, with Builder (PRO), on a
  **HAI Builder (PRO)** device.

The integration only carries your words to HAI and its answer back. **Home Assistant sends no tools and no prompt**:
what HAI may do, what it asks you to confirm first and what it knows about your home are all decided by HAI.

<!-- ha-marketplace:exclude-start -->
## Install

[![Open this repository in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jcustovic&repository=hai-home-assistant-integration&category=integration) [![Set up HAI](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=hai_agent)

1. The first button opens this repository in your Home Assistant's Marketplace (HACS before Home Assistant 2026.11)
   and offers to add it. Or copy `custom_components/hai_agent/` into your configuration's `custom_components/`.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Set up

**With the HAI add-on:** nothing to type. **Settings → Devices & services** shows **Discovered: HAI - Your home AI
Agent**: press **Add**. The add-on supplies its address and chat password, and the new one after a password reset.

**With HAI in Docker:** **Settings → Devices & services → Add integration → HAI - Your home AI Agent**, then enter
its address (for example `http://192.168.1.20:8099`) and the **chat password** it showed once at setup. Both are
checked before anything is saved.

Then, in **Settings → Voice assistants**, choose **HAI - Your home AI Agent** as the conversation agent, leave
*Control Home Assistant* **off** (HAI does the controlling), and turn **off** *Prefer handling commands locally*, so
every command goes through HAI and its confirmations.

Requires Home Assistant **2026.10.1** or newer.

## Talk to it in Assist

Say or type anything you would ask HAI on its own page, in your language:

- *"Turn off all the lights downstairs"* · *"Set the bedroom to 21 degrees"*
- *"Which windows are open?"* · *"Why did the hall light come on?"*
- *"How much electricity did we use this month?"* · *"Will it rain tomorrow?"*
- *"Add milk to the shopping list"* · *"Remind me at 10pm to lock up"* · *"Is anything broken?"*

**Sensitive actions ask first.** For *"Unlock the front door"* HAI asks for your confirmation; answer *"yes"* (or
*"da"*, *"ja"*, *"oui"*… in your language) in the same conversation, anything else cancels.

**Camera pictures** can't be shown in Assist: ask *"show me the garden camera"* and HAI says which camera it took and
that the picture is on the HAI page, under **History**.

The full list of what HAI can do, with examples, is on the add-on's **Documentation** tab.

## Sensors

Updated every minute (the budget every few minutes), read only. Budgets are in **credits**, HAI's own unit.

| On the **HAI** device | Entity id (usually) |
|---|---|
| Connected to HAI Control | `binary_sensor.hai_your_home_ai_agent_connected_to_hai_control` |
| Home Assistant reachable | `binary_sensor.hai_your_home_ai_agent_home_assistant_reachable` |
| Support access open | `binary_sensor.hai_your_home_ai_agent_support_access_open` |
| Budget used (%) | `sensor.hai_your_home_ai_agent_budget_used` |
| Spent this period · Remaining budget | `sensor.hai_your_home_ai_agent_spent_this_period` · `…_remaining_budget` |
| Chat model (attribute: who set it) | `sensor.hai_your_home_ai_agent_chat_model` |
| Commands today · Failed commands today | `sensor.hai_your_home_ai_agent_commands_today` · `…_failed_commands_today` |
| Last command | `sensor.hai_your_home_ai_agent_last_command` |

The device also shows HAI's version.

**HAI Builder (PRO)**, only while your provider has enabled the Builder: *Builder ready*, *Job running*, *Builder budget
used*, *Builder spent this period*, *Proposals waiting for approval* and *Jobs in the last 24 hours* (with the limits
as attributes). The device is removed when the Builder is switched off, and comes back when it is on.

Check the exact entity ids on the device page. An older HAI has none of these sensors: update it, then restart Home
Assistant.

**Example: a warning before the budget runs out**

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.hai_your_home_ai_agent_budget_used
    above: 80
actions:
  - action: notify.notify
    data:
      message: "HAI has used {{ states('sensor.hai_your_home_ai_agent_budget_used') }}% of this month's budget."
```

**Example: tell me when the Builder has a draft for me**

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.hai_builder_pro_proposals_waiting_for_approval
    above: 0
actions:
  - action: notify.notify
    data:
      message: "HAI's Builder has a draft waiting for your approval."
```

## Use HAI in your automations

The read-only agent answers questions a plain condition can't: *"Should we close the window?"*, *"Is now a good time
to run the dishwasher?"*. Your automation asks, keeps the answer and acts on it; HAI's History shows which automation
asked, and your provider limits how often one may ask. See **[Using HAI in automations](docs/automations.md)** for an
example and the limits.

## If something is wrong

| You see | What to do |
|---|---|
| "Nothing answered at that address" | HAI is off, or the address or port is wrong. |
| "has not finished its setup yet" | HAI is still on its first-run page: finish it there, then enter the password it shows. |
| "older HAI container" | Update HAI. |
| "does not look like an HAI container" | Something else answers at that address. |
| Assist: "can't reach HAI" | HAI is off; the integration keeps trying by itself. |
| Home Assistant asks for the password again | It was reset. With the add-on this fixes itself; otherwise enter the new one under Settings → Devices & services. Lost it? HAI's page → **Account → Reset chat password**, or `docker exec <container> hai-agent reset-password`. |
| "too old for the read-only agent" | Update HAI; the normal agent works with the old one. |
| "started with the other HAI agent" | A `conversation_id` was reused between the two agents; start a new conversation. |
| The sensors are missing or unavailable | Update HAI and this integration, restart Home Assistant. *Unavailable* means HAI is not answering right now. |

## Status

Tried by hand in Home Assistant 2026.10.1: setup, commands in Assist, a held action released by "yes" (typed), the
read-only agent from a real automation, and the automation's name in HAI's History (3 December 2026).
**Not tried yet:** a voice satellite, and the sensors in a real Home Assistant (tested against Home Assistant
2026.10.1 in the test harness).

## Develop

```bash
uv sync && uv run ruff check . && uv run pytest     # Python 3.14 (required by Home Assistant 2026.10)
```

The tests run Home Assistant itself against a mocked container (no model call, no browser).

```
hacs.json                         name and minimum Home Assistant version
docs/automations.md               using HAI in automations
custom_components/hai_agent/      the integration: api.py (the container client), config_flow.py, conversation.py,
                                  callers.py (which automation or script a message came from),
                                  status.py, sensor.py, binary_sensor.py (the status sensors, from GET /api/status),
                                  brand/ (icon and logo, shown by Home Assistant 2026.3+)
contract/chat-api/                a copy of the chat API the container publishes; this client is tested against it
tests/                            config flow, set-up, conversation, status, contract and brand-image tests
```

`contract/chat-api/` is not edited here: it is copied from `hai-agent`, which owns the API, whenever that changes.
