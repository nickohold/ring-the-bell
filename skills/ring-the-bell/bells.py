#!/usr/bin/env python3
"""Bells: the log of every emergency bell Claude rang, and the page that shows it.

  bells.py log <reason> <cwd> <terminal_id> <session_title>   append one bell (called by ring.sh)
  bells.py focus <terminal_id>                                 bring that Ghostty terminal to the front
  bells.py serve                                               run the bells page on http://localhost:7341
  bells.py ensure                                              start the page in the background if it is not running
  bells.py open                                                ensure, then open the page in the browser
"""
import hashlib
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


def bell_id(bell):
    """Stable id derived from the bell's content, so the log needs no id field."""
    key = f'{bell["time"]}|{bell["reason"]}|{bell.get("terminal_id", "")}'
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def read_bells():
    """Newest first."""
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()][::-1]


def clear(bell_ids=None):
    """Remove the given bells from the log, or every bell when no ids are given."""
    if bell_ids is None:
        LOG.write_text("")
        return
    kept = [b for b in read_bells()[::-1] if bell_id(b) not in bell_ids]
    LOG.write_text("".join(json.dumps(b) + "\n" for b in kept))


def focus(terminal_id):
    """True if Ghostty focused the terminal; False if it no longer exists."""
    if not TERMINAL_ID.match(terminal_id):
        return False
    script = 'on run argv\ntell application "Ghostty"\nfocus terminal id (item 1 of argv)\nactivate\nend tell\nend run'
    return subprocess.run(["osascript", "-", terminal_id], input=script, text=True,
                          capture_output=True).returncode == 0


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bells</title>
<style>
  :root { --bg:#f6f6f4; --card:#fff; --ink:#18181b; --muted:#71717a; --line:#e7e5e4; --red:#dc2626; --red-soft:#fef2f2; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#111113; --card:#1c1c1f; --ink:#f4f4f5; --muted:#a1a1aa; --line:#2a2a2e; --red:#f87171; --red-soft:#2a1515; }
  }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif; }
  main { max-width:680px; margin:0 auto; padding:56px 24px; }
  header { display:flex; align-items:baseline; justify-content:space-between; margin-bottom:24px; }
  h1 { font-size:24px; font-weight:650; letter-spacing:-0.02em; margin:0; }
  .count { color:var(--muted); font-weight:400; margin-left:8px; font-size:15px; }
  .link { background:none; border:0; color:var(--muted); font:inherit; font-size:13px; cursor:pointer; padding:4px 8px; border-radius:6px; }
  .link:hover { color:var(--ink); background:var(--line); }
  ul { list-style:none; margin:0; padding:0; display:grid; gap:8px; }
  li { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 14px 14px 18px;
       display:grid; grid-template-columns:auto 1fr auto auto; gap:14px; align-items:center; }
  .dot { width:8px; height:8px; border-radius:50%; background:var(--red); box-shadow:0 0 0 4px var(--red-soft); }
  .reason { font-weight:600; }
  .meta { color:var(--muted); font-size:13px; margin-top:2px; }
  .open { background:var(--ink); color:var(--bg); border:0; border-radius:8px; padding:7px 12px; font:inherit; font-size:13px; font-weight:550; cursor:pointer; white-space:nowrap; }
  .open:hover { opacity:.85; } .open:disabled { opacity:.4; cursor:default; }
  .x { width:28px; height:28px; border-radius:8px; border:0; background:none; color:var(--muted); font-size:18px; line-height:1; cursor:pointer; }
  .x:hover { background:var(--line); color:var(--ink); }
  .empty { text-align:center; color:var(--muted); padding:72px 0; }
  .empty b { display:block; color:var(--ink); font-size:17px; margin-bottom:4px; }
</style></head>
<body><main>
  <header><h1>Bells<span class="count" id="count"></span></h1><button class="link" id="clear-all" hidden>Clear all</button></header>
  <ul id="list"></ul>
  <div class="empty" id="empty" hidden><b>All quiet</b>No bells right now.</div>
</main>
<script>
const list = document.getElementById('list');
function ago(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  return new Date(iso).toLocaleString([], {weekday:'short', day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'});
}
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
async function post(path) { return fetch(path, {method:'POST'}); }
async function render() {
  const bells = await (await fetch('/bells.json')).json();
  document.getElementById('count').textContent = bells.length ? bells.length : '';
  document.getElementById('clear-all').hidden = !bells.length;
  document.getElementById('empty').hidden = !!bells.length;
  list.replaceChildren(...bells.map(b => {
    const li = el('li'); li.append(el('span', 'dot'));
    const text = el('div'); text.append(el('div', 'reason', b.reason));
    text.append(el('div', 'meta', [ago(b.time), b.project, b.session_title].filter(Boolean).join('  ·  ')));
    li.append(text);
    const open = el('button', 'open', b.terminal_id ? 'Open session' : 'No session');
    open.disabled = !b.terminal_id;
    open.onclick = async () => { if (!(await post('/focus/' + b.terminal_id)).ok) { open.textContent = 'Session closed'; open.disabled = true; } };
    const x = el('button', 'x', '×'); x.title = 'Clear';
    x.onclick = async () => { await post('/clear/' + b.id); render(); };
    li.append(open, x);
    return li;
  }));
}
document.getElementById('clear-all').onclick = async () => { await post('/clear-all'); render(); };
render(); setInterval(render, 5000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/bells.json":
            self.reply(200, json.dumps([{**b, "id": bell_id(b)} for b in read_bells()]), "application/json")
        else:
            self.reply(200, PAGE)

    def do_POST(self):
        if self.path.startswith("/focus/"):
            self.reply(200 if focus(self.path.removeprefix("/focus/")) else 410)
        elif self.path.startswith("/clear/"):
            clear({self.path.removeprefix("/clear/")})
            self.reply(200)
        elif self.path == "/clear-all":
            clear()
            self.reply(200)
        else:
            self.reply(404)

    def reply(self, status, text="", content_type="text/html; charset=utf-8"):
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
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
