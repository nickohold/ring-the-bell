---
name: ring-the-bell
description: Ring the user's emergency bell on their Mac (any of: a loud chime, a spoken "<name>, I need you now" plus a reason of at most 10 words, an on-screen alert that stays until clicked, and an entry on the local bells page that jumps back to this Ghostty session). Use when something the user asked you to track/watch for happens (e.g. "tell me when Michelle replies"), or when something needs the user immediately and waiting would cause real harm — a client says "we need you now", reports something broken, or is blocked on the user; production is down or money is bleeding; a deadline is minutes away. NEVER for ordinary questions, finished tasks, or "waiting for your reply". Also use when the user says "ring the bell", "test the bell", or asks to see the bells page.
---

# Ring the bell

This is the user's emergency line. A false alarm trains them to ignore it, so the bar is high:
ring only if they would want to be pulled away from whatever they are doing right now.

Ring it:
- The thing the user told you to track or watch for has happened. Their watch instruction is the trigger:
  "let me know when Michelle replies" means ring when Michelle replies.
- A tracked client/email says it is urgent, something is not working for them, or they are blocked on the user.
- Production is down, data is being lost, or money is being spent and only the user can stop it.
- A hard deadline is about to pass and needs the user's action.

Do not ring it for: a question you have, a task finishing, a routine approval, anything that can wait an hour.

## The reason

Write the reason yourself, fresh for this event, in **10 words or fewer**: who or what, and what
happened, in the terms of what the user asked you to track. Use real names. No ids, no jargon.
It is spoken after "<name>, I need you now." and shown on the alert and the bells page.

Good: "Michelle replied to the shipment email." · "Michelle asked for you directly." ·
"Acme says their orders page is broken."
Bad: "New email in thread 18c3f…" · "Something happened, please check."

## How

```bash
bash "<this skill's base directory>/ring.sh" "<reason, 10 words or fewer>"
```

Ring once per incident. Then put the full details in your message (who, what they said, what you suggest),
so the user has everything the moment they look. Do not ring again for the same incident.

Which features fire (page, alert, chime, voice) is the user's choice, saved in `~/.claude/bells/config`.
To set up or change them, use the `setup` skill of this plugin; never change them on your own.

To show the user the bells page: `python3 "<this skill's base directory>/bells.py" open`.
If `~/.claude/bells/config` does not exist, the bell has not been set up: ring it anyway (all
features default to on) and tell the user they can choose features with `/ring-the-bell:setup`.

The bell only works when Claude runs on the user's Mac. A cloud session cannot ring it; say so instead.
