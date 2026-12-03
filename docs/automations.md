# Using HAI in automations

Let an automation ask HAI a question and act on the answer, for decisions a plain condition can't make:
*"Should we close the window?"*, *"Is now a good time to run the dishwasher?"*, *"Why didn't the hallway light
come on?"*

## The read-only agent

The integration adds **HAI - Your home AI Agent Read only** (usually `conversation.hai_your_home_ai_agent_read_only`).
It answers and **changes nothing**. Your automation does the acting.

It knows your home, reads the current state and history (up to 7 days) of what the message is about, and can read
the latest run of the automation that asks, if the message names it.

## Example: should we close the window?

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.bedroom_window
    to: "on"
    for: { minutes: 30 }
actions:
  - action: conversation.process
    data:
      agent_id: conversation.hai_your_home_ai_agent_read_only
      text: >-
        The bedroom window has been open for 30 minutes. Outside it is
        {{ states('sensor.outside_temperature') }} °C. Should we close it? Answer only true or false.
    response_variable: answer
  - if:
      - condition: template
        value_template: "{{ answer.response.speech.plain.speech | trim | lower | replace('.', '') == 'true' }}"
    then:
      - action: cover.close_cover
        target: { entity_id: cover.bedroom_window }
```

For a text answer (a report, an explanation), send `answer.response.speech.plain.speech` in a notification.

## Let HAI write it

With the **Builder (PRO)** on HAI's page, describe the automation in a sentence, for example *"when the bedroom window
has been open for 30 minutes, ask the assistant whether to close it and close it only if it says true"*. HAI writes
it, shows a preview, and saves it only when you approve.

## Good to know

- **Act only on an exact `true`.** If HAI is unreachable, busy or over a limit, it answers with a sentence instead.
- **Limits:** each automation may ask 12 times an hour and 50 a day, and all of them together 200 a day (your
  provider can change this). HAI's page shows the counts under **Account**, and History shows which automation
  asked.
- **Put the facts in the message** with templates. Leave out `conversation_id`.
