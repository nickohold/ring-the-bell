#!/bin/bash
# Set up the emergency bell: choose which features are on, and install only what they need.
# Run again any time to change your choices. Answers are saved to ~/.claude/bells/config.
#
# Non-interactive: BELL_NAME=Ana BELL_PAGE=on BELL_ALERT=on BELL_CHIME=on BELL_VOICE=on BELL_NATURAL_VOICE=on BELL_QUIET_HOURS="20:00-08:00" BELL_VOLUME=85 BELL_GO_TO=ghostty bash setup.sh --yes  (BELL_QUIET_HOURS=off for none)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
config_dir="$HOME/.claude/bells"
config="$config_dir/config"
mkdir -p "$config_dir"

# Defaults: values given on the command line, else the saved answers, else on.
given=$(declare -p BELL_NAME BELL_PAGE BELL_ALERT BELL_CHIME BELL_VOICE BELL_NATURAL_VOICE BELL_QUIET_HOURS BELL_VOLUME BELL_GO_TO 2>/dev/null || true)
[ -f "$config" ] && . "$config"
eval "$given"
: "${BELL_NAME:=}" "${BELL_PAGE:=on}" "${BELL_ALERT:=on}" "${BELL_CHIME:=on}" "${BELL_VOICE:=on}" "${BELL_NATURAL_VOICE:=on}" "${BELL_VOLUME:=85}" "${BELL_GO_TO:=ghostty}"
[ -n "${BELL_QUIET_HOURS+set}" ] || BELL_QUIET_HOURS="20:00-08:00"

ask_flag() {  # ask_flag VAR "question"
  local var=$1 current=${!1} answer
  read -r -p "$2 [$current]: " answer
  case "$(echo "${answer:-$current}" | tr '[:upper:]' '[:lower:]')" in
    on|y|yes) printf -v "$var" on ;;
    off|n|no) printf -v "$var" off ;;
    *) echo "  please answer on or off"; ask_flag "$var" "$2" ;;
  esac
}

if [ "${1:-}" != "--yes" ]; then
  read -r -p "Your first name, spoken by the voice (\"<name>, I need you now\") [${BELL_NAME}]: " answer
  BELL_NAME="${answer:-$BELL_NAME}"
  ask_flag BELL_PAGE  "Bells page: a local web page (http://localhost:7341) listing every bell, with a button that jumps to the Ghostty session that rang it"
  ask_flag BELL_ALERT "Alert: an on-screen box that stays until you click it, with a 'Go to session' button"
  ask_flag BELL_CHIME "Chime: one loud chime, even if the Mac is muted"
  ask_flag BELL_VOICE "Voice: says '<name>, I need you now' and the reason"
  ask_flag BELL_NATURAL_VOICE "Natural voice: a human-sounding voice instead of the built-in macOS one (local, offline; ~120 MB download)"
  read -r -p "Go to session opens: ghostty, rex, or claude-desktop (needs a session connected to claude.ai) [$BELL_GO_TO]: " answer
  BELL_GO_TO="${answer:-$BELL_GO_TO}"
  read -r -p "Volume of the chime and voice, 0-100 [$BELL_VOLUME]: " answer
  BELL_VOLUME="${answer:-$BELL_VOLUME}"
  read -r -p "Quiet hours: no chime or voice between these times, e.g. 20:00-08:00, or off [${BELL_QUIET_HOURS:-off}]: " answer
  BELL_QUIET_HOURS="${answer:-${BELL_QUIET_HOURS:-off}}"
fi

[ "$BELL_QUIET_HOURS" = off ] && BELL_QUIET_HOURS=""
if [ -n "$BELL_QUIET_HOURS" ] && ! [[ "$BELL_QUIET_HOURS" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]-([01][0-9]|2[0-3]):[0-5][0-9]$ ]]; then
  echo "Quiet hours must look like 20:00-08:00 (24-hour clock) or off; got: $BELL_QUIET_HOURS"; exit 1
fi

if ! [[ "$BELL_VOLUME" =~ ^[0-9]+$ ]] || [ "$BELL_VOLUME" -gt 100 ]; then
  echo "Volume must be a whole number from 0 to 100; got: $BELL_VOLUME"; exit 1
fi

case "$BELL_GO_TO" in ghostty|rex|claude-desktop) ;; *) echo "Go to session must be ghostty, rex or claude-desktop; got: $BELL_GO_TO"; exit 1 ;; esac

cat > "$config" <<CONF
# Emergency bell settings. Change with: bash $here/setup.sh
BELL_NAME="$BELL_NAME"
BELL_PAGE=$BELL_PAGE
BELL_ALERT=$BELL_ALERT
BELL_CHIME=$BELL_CHIME
BELL_VOICE=$BELL_VOICE
BELL_NATURAL_VOICE=$BELL_NATURAL_VOICE
BELL_QUIET_HOURS="$BELL_QUIET_HOURS"
BELL_VOLUME=$BELL_VOLUME
BELL_GO_TO=$BELL_GO_TO
CONF

# Natural voice: the Kokoro model and its Python environment, only when the voice and the natural voice are on.
voice_dir="$config_dir/voice"
if [ "$BELL_VOICE" = on ] && [ "$BELL_NATURAL_VOICE" = on ]; then
  if [ ! -x "$voice_dir/.venv/bin/python" ] || [ ! -f "$voice_dir/kokoro-v1.0.int8.onnx" ]; then
    command -v uv >/dev/null || { echo "The natural voice needs uv (https://docs.astral.sh/uv/): brew install uv"; exit 1; }
    echo "Installing the natural voice…"
    uv venv -q --allow-existing --python 3.12 "$voice_dir/.venv"
    uv pip install -q --python "$voice_dir/.venv/bin/python" kokoro-onnx soundfile
    base=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
    curl -sSLf -o "$voice_dir/kokoro-v1.0.int8.onnx" "$base/kokoro-v1.0.int8.onnx"
    curl -sSLf -o "$voice_dir/voices-v1.0.bin" "$base/voices-v1.0.bin"
  fi
else
  rm -rf "$voice_dir/.venv" "$voice_dir/kokoro-v1.0.int8.onnx" "$voice_dir/voices-v1.0.bin"
fi

# Page: started now and again by any bell; stopped when the page is off.
if [ "$BELL_PAGE" = on ]; then
  python3 "$here/bells.py" ensure
else
  lsof -tiTCP:7341 -sTCP:LISTEN | xargs kill 2>/dev/null || true
fi

# A fixed path to ring from, for scripts and other sessions: plugin updates move the plugin's
# folder, so this runs the newest installed ring.sh, falling back to this copy.
cat > "$config_dir/ring.sh" <<SHIM
#!/bin/bash
# Rings the emergency bell with the newest installed version. Usage: ring.sh "<reason>"
latest=\$(ls -d "\$HOME"/.claude/plugins/cache/*/ring-the-bell/*/skills/ring-the-bell/ring.sh 2>/dev/null | sort -V | tail -1)
[ -n "\$latest" ] || latest="$here/ring.sh"
[ -f "\$latest" ] || { echo "ring-the-bell: plugin not found; reinstall it" >&2; exit 1; }
exec bash "\$latest" "\$@"
SHIM
chmod +x "$config_dir/ring.sh"

echo "Bell set up: page=$BELL_PAGE alert=$BELL_ALERT chime=$BELL_CHIME voice=$BELL_VOICE natural_voice=$BELL_NATURAL_VOICE quiet_hours=${BELL_QUIET_HOURS:-off} volume=$BELL_VOLUME go_to=$BELL_GO_TO name=${BELL_NAME:-<none>}"
[ "$BELL_PAGE" = on ] && echo "Bells page: http://localhost:7341"
echo "Ring it from anywhere: bash ~/.claude/bells/ring.sh \"This is a test.\""
