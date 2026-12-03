#!/bin/bash
# Emergency bell. Usage: ring.sh "<reason, 10 words or fewer>"
# Every bell is logged to ~/.claude/bells/bells.jsonl. Which of the page, alert, chime and
# voice (built-in or natural) happen is set in ~/.claude/bells/config (run setup.sh to change it).
set -u
reason="${1:-Something needs you right now.}"
here=$(cd "$(dirname "$0")" && pwd)

BELL_NAME=""; BELL_PAGE=on; BELL_ALERT=on; BELL_CHIME=on; BELL_VOICE=on; BELL_NATURAL_VOICE=on; BELL_QUIET_HOURS="20:00-08:00"; BELL_VOLUME=85
[ -f "$HOME/.claude/bells/config" ] && . "$HOME/.claude/bells/config"

# Which Ghostty terminal is this session in? (Used by the page and the alert to jump back.)
# Ghostty exposes no id to the shell, so tag the session's tty with a unique title, look that
# title up through Ghostty's AppleScript, then put the old title back. Empty outside Ghostty.
# The walk to the terminal starts at the Claude Code process (CLAUDE_PID), not at this shell:
# a bell rung from a detached background job has lost its parent chain to the session.
terminal_id=""; session_title=""
pid=${CLAUDE_PID:-$$}; tty=""
while [ "$pid" -gt 1 ]; do
  tty=$(ps -o tty= -p "$pid" | tr -d ' ')
  [ -n "$tty" ] && [ "$tty" != "??" ] && break
  tty=""
  pid=$(ps -o ppid= -p "$pid" | tr -d ' ')
done
if [ "${TERM_PROGRAM:-}" = "ghostty" ] && [ -w "/dev/${tty:-none}" ]; then
  before=$(osascript -e 'tell application "Ghostty"
    set out to ""
    repeat with t in terminals
      set out to out & (id of t) & (character id 9) & (name of t) & linefeed
    end repeat
    return out
  end tell' 2>/dev/null)
  marker="bell-$$-$RANDOM$RANDOM"
  printf '\033]2;%s\007' "$marker" > "/dev/$tty"
  sleep 0.2
  terminal_id=$(osascript - "$marker" <<'AS' 2>/dev/null
on run argv
  tell application "Ghostty" to return id of first terminal whose name is (item 1 of argv)
end run
AS
)
  session_title=$(printf '%s\n' "$before" | awk -F'\t' -v id="$terminal_id" '$1==id {print $2; exit}')
  printf '\033]2;%s\007' "$session_title" > "/dev/$tty"
fi

python3 "$here/bells.py" log "$reason" "$PWD" "$terminal_id" "$session_title"
[ "$BELL_PAGE" = on ] && python3 "$here/bells.py" ensure

if [ "$BELL_ALERT" = on ]; then
  # Detached, so it appears at once and does not block the sound.
  nohup bash -c '
    choice=$(osascript - "$1" "$2" <<AS
on run argv
  if (item 2 of argv) is "" then
    display alert "Claude needs you NOW" message (item 1 of argv) as critical
  else
    display alert "Claude needs you NOW" message (item 1 of argv) as critical buttons {"Dismiss", "Go to session"} default button "Go to session"
  end if
  return button returned of result
end run
AS
)
    [ "$choice" = "Go to session" ] && python3 "$3/bells.py" focus "$2"
  ' _ "$reason" "$terminal_id" "$here" >/dev/null 2>&1 &
fi

# Quiet hours ("HH:MM-HH:MM", may cross midnight; empty = none): no chime and no voice.
# The bell is still logged and the alert still appears, silently, for when the user is back.
in_quiet_hours() {
  [ -n "$BELL_QUIET_HOURS" ] || return 1
  local start=${BELL_QUIET_HOURS%-*} end=${BELL_QUIET_HOURS#*-} now
  start=${start/:/}; end=${end/:/}; now=$(date +%H%M)
  if [ "$start" -le "$end" ]; then [ "$now" -ge "$start" ] && [ "$now" -lt "$end" ]
  else [ "$now" -ge "$start" ] || [ "$now" -lt "$end" ]; fi
}
in_quiet_hours && exit 0

[ "$BELL_CHIME" = on ] || [ "$BELL_VOICE" = on ] || exit 0

prev_volume=$(osascript -e 'output volume of (get volume settings)')
prev_muted=$(osascript -e 'output muted of (get volume settings)')
osascript -e "set volume output volume $BELL_VOLUME without output muted"

line="${BELL_NAME:+$BELL_NAME, }I need you now. $reason"
natural=off
[ "$BELL_VOICE" = on ] && [ "$BELL_NATURAL_VOICE" = on ] && [ -x "$HOME/.claude/bells/voice/.venv/bin/python" ] && natural=on
if [ "$natural" = on ]; then
  # Render the line with the local Kokoro voice while the chime plays, so the voice follows
  # the chime with little delay. Falls back to the built-in voice if Kokoro fails.
  wav=$(mktemp -t bell).wav
  "$HOME/.claude/bells/voice/.venv/bin/python" "$here/speak.py" "$line" "$wav" 2>/dev/null &
  render=$!
fi
[ "$BELL_CHIME" = on ] && afplay /System/Library/Sounds/Glass.aiff
if [ "$natural" = on ]; then
  if wait $render; then afplay "$wav"; else say -v Samantha "$line"; fi
  rm -f "$wav"
elif [ "$BELL_VOICE" = on ]; then
  say -v Samantha "$line"
fi

osascript -e "set volume output volume $prev_volume"
if [ "$prev_muted" = "true" ]; then osascript -e "set volume with output muted"; fi
