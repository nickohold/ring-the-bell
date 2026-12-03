# ring-the-bell

An emergency bell for [Claude Code](https://claude.com/claude-code) on macOS.

Claude's normal notifications are easy to miss. This plugin gives Claude a way to say
**"I need you now"** when something truly can't wait: a client you asked it to watch writes
"we need you", production goes down, a deadline is minutes away. Ordinary questions never ring it.

When it rings:

- 🔔 **Chime**: one chime, even if the Mac is muted, at the volume you choose (default 85%; your volume is put back after).
- 🗣️ **Voice**: says *"Ana, I need you now. Michelle replied to the shipment email."*
  Claude writes the reason, 10 words or fewer, in terms of what you asked it to watch.
- ✨ **Natural voice**: speaks with a human-sounding voice ([Kokoro](https://github.com/thewh1teagle/kokoro-onnx),
  local and offline) instead of the built-in macOS voice.
- 🚨 **Alert**: an on-screen box that stays until you click it, with a **Go to session** button.
- 📋 **Page**: http://localhost:7341 lists every bell. **Open session** brings the exact
  Ghostty terminal or Rex pane that rang it to the front, or opens the same live session in the
  Claude desktop app (your choice; Claude desktop needs a session connected to claude.ai). Clear bells one by one or all at once.

Each feature can be turned on or off.

🌙 **Quiet hours** (default 8 pm to 8 am, or off): no chime or voice. The bell still goes on the page
and the alert appears silently, so it is waiting for you in the morning.

Change any of these at any time from **Settings** on the bells page, or by running `/ring-the-bell:setup`.

## Install

In Claude Code:

```
/plugin marketplace add nickohold/ring-the-bell
/plugin install ring-the-bell@ring-the-bell
```

Then run `/ring-the-bell:setup` to pick your features and the name the voice says.

## Use

Tell Claude what to watch, for example *"watch my inbox and ring the bell if Michelle replies"*.
Claude decides when something deserves the bell; you can also say *"test the bell"* or
*"show me the bells page"*.

Scripts and other tools can ring it too: `bash ~/.claude/bells/ring.sh "<reason>"`. This path
stays the same across plugin updates.

## Requirements

- macOS.
- `python3`.
- Natural voice: [uv](https://docs.astral.sh/uv/) (`brew install uv`). Its code ships with the plugin;
  setup downloads the voice model (~120 MB) only when it is on.
- Jumping back to a session: [Ghostty](https://ghostty.org) 1.3 or later, Rex with its `rex` command, or the
  Claude desktop app. In other terminals the bell still rings; only the jump is missing.
- The first bell may ask to let your terminal control Ghostty and System Events; allow it.
- Rex: jumping to a pane in a different Rex session needs Remote Control turned on in Rex's Settings,
  under General. Without it the jump works within the session Rex is showing.
- Works only when Claude Code runs on your Mac, not in cloud sessions.

## Files

Your choices are saved in `~/.claude/bells/config`, every bell in `~/.claude/bells/bells.jsonl`,
and the voice in `~/.claude/bells/voice/`. Run setup again to change anything; turning a feature
off removes what it installed.

## License

MIT
