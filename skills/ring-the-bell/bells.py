#!/usr/bin/env python3
"""Bells: the log of every emergency bell Claude rang, and the page that shows it.

  bells.py log <reason> <cwd> <terminal_id> <session_title>   append one bell (called by ring.sh)
  bells.py focus <terminal_id>                                 bring that Ghostty terminal to the front
  bells.py serve                                               run the bells page on http://localhost:7341
  bells.py ensure                                              start the page in the background if it is not running
  bells.py open                                                ensure, then open the page in the browser
"""
import html
import json
import re
import socket
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path.home() / ".claude" / "bells" / "bells.jsonl"
PORT = 7341
TERMINAL_ID = re.compile(r"^[0-9A-F-]{36}$")  # Ghostty terminal ids are UUIDs


def log_bell(reason, cwd, terminal_id, session_title):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    bell = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "reason": reason,
        "project": Path(cwd).name,
        "cwd": cwd,
        "terminal_id": terminal_id,
        "session_title": session_title,
    }
    with LOG.open("a") as f:
        f.write(json.dumps(bell) + "\n")


def read_bells():
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()][::-1]


def focus(terminal_id):
    """True if Ghostty focused the terminal; False if it no longer exists."""
    if not TERMINAL_ID.match(terminal_id):
        return False
    script = 'on run argv\ntell application "Ghostty"\nfocus terminal id (item 1 of argv)\nactivate\nend tell\nend run'
    return subprocess.run(["osascript", "-", terminal_id], input=script, text=True,
                          capture_output=True).returncode == 0


def page():
    rows = []
    for b in read_bells():
        when = datetime.fromisoformat(b["time"]).strftime("%a %d %b, %H:%M")
        session = html.escape(b.get("session_title") or b["project"])
        button = (f'<button onclick="go(this, \'{b["terminal_id"]}\')">Open session</button>'
                  if b.get("terminal_id") else '<span class="none">terminal unknown</span>')
        rows.append(f'<li><div class="reason">{html.escape(b["reason"])}</div>'
                    f'<div class="meta">{when} · {html.escape(b["project"])} · {session}</div>{button}</li>')
    body = "\n".join(rows) or '<p class="none">No bells yet.</p>'
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Bells</title>
<meta http-equiv="refresh" content="10">
<style>
 body{{font:15px -apple-system,system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 20px;color:#1d1d1f;background:#fafafa}}
 h1{{font-size:22px}} ul{{list-style:none;padding:0}}
 li{{background:#fff;border:1px solid #e5e5e5;border-left:4px solid #d93025;border-radius:8px;padding:14px 16px;margin:10px 0;
    display:grid;grid-template-columns:1fr auto;gap:4px 16px;align-items:center}}
 .reason{{font-weight:600;font-size:16px}} .meta{{color:#6e6e73;font-size:13px;grid-column:1}}
 button,.none{{grid-row:1/3;grid-column:2}} .none{{color:#6e6e73;font-size:13px}}
 button{{font:inherit;padding:8px 14px;border-radius:6px;border:1px solid #d93025;background:#d93025;color:#fff;cursor:pointer}}
 @media (prefers-color-scheme:dark){{body{{background:#1c1c1e;color:#f5f5f7}} li{{background:#2c2c2e;border-color:#3a3a3c;border-left-color:#ff453a}}}}
</style></head><body><h1>🔔 Bells</h1><ul>{body}</ul>
<script>
async function go(btn, id) {{
  const r = await fetch('/focus/' + id, {{method: 'POST'}});
  if (!r.ok) {{ btn.textContent = 'Session closed'; btn.disabled = true; }}
}}
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, page())

    def do_POST(self):
        terminal_id = self.path.removeprefix("/focus/")
        self.reply(200 if focus(terminal_id) else 410, "")

    def reply(self, status, text):
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def ensure_page_running():
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            return
    subprocess.Popen([sys.executable, __file__, "serve"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "log":
        log_bell(*sys.argv[2:6])
    elif command == "focus":
        sys.exit(0 if focus(sys.argv[2]) else 1)
    elif command == "ensure":
        ensure_page_running()
    elif command == "open":
        ensure_page_running()
        subprocess.run(["open", f"http://localhost:{PORT}"])
    elif command == "serve":
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
