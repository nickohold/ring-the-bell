---
name: setup
description: Set up the emergency bell or change which of its features are on (bells page, alert, chime, voice). Use when the user runs /ring-the-bell:setup or asks to set up, configure, turn on or turn off any part of the bell.
---

# Set up the bell

1. Read `~/.claude/bells/config` if it exists; its values are the user's current choices.
2. Ask the user, in one AskUserQuestion call:
   - **Features** (multi-select, current choices pre-described; all on for a first setup):
     - Bells page: a local page (http://localhost:7341) listing every bell, with a button that jumps to the Ghostty session that rang it.
     - Alert: an on-screen box that stays until clicked, with a "Go to session" button.
     - Chime: one loud chime, even if the Mac is muted.
     - Voice: says "<name>, I need you now" and the reason, in the built-in macOS voice.
     - Natural voice: a human-sounding voice instead of the built-in one (local, offline; ~120 MB download). Only matters with Voice on.
   - **Quiet hours**: times when the bell makes no sound (it still shows on the page and as a silent
     alert). Default 20:00-08:00; the user can give other times (24-hour, may cross midnight) or none.
   - **Volume**: how loud the chime and voice play, 0-100 (default 85).
   - **Go to session opens**: `ghostty` (default; the session's terminal tab), `rex` (the session's
     Rex pane) or `claude-desktop` (the same live session in the Claude desktop app; needs a session
     connected to claude.ai). If the choice can't reach the session, the others are tried.
   - **Name**, only if the voice is chosen and no name is saved: the first name the voice should say.
3. Run, with each feature `on` or `off`:

```bash
BELL_NAME="<name>" BELL_PAGE=<on|off> BELL_ALERT=<on|off> BELL_CHIME=<on|off> BELL_VOICE=<on|off> BELL_NATURAL_VOICE=<on|off> BELL_QUIET_HOURS="<HH:MM-HH:MM|off>" BELL_VOLUME=<0-100> BELL_GO_TO=<ghostty|rex|claude-desktop> \
  bash "<this skill's base directory>/../ring-the-bell/setup.sh" --yes
```

4. If it fails because `uv` is missing, tell the user the natural voice needs uv (`brew install uv`), and offer
   to install it or to continue with the built-in voice.
5. Ring a test bell with the reason "Setup complete, this is a test." and tell the user which features are on.
