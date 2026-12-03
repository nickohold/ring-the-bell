#!/usr/bin/env python3
"""Bells: the log of every emergency bell Claude rang, and the page that shows it.

  bells.py log <reason> <cwd> <terminal_id> <session_title>   append one bell (called by ring.sh)
  bells.py focus <terminal_id>                                 bring that Ghostty terminal to the front
  bells.py serve                                               run the bells page on http://localhost:7341
  bells.py ensure                                              start the page in the background if it is not running
  bells.py open                                                ensure, then open the page in the browser

The page also shows the settings and changes them through setup.sh, the one place that
writes the settings and installs what they need.
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path.home() / ".claude" / "bells" / "bells.jsonl"
CONFIG = Path.home() / ".claude" / "bells" / "config"
SETUP = Path(__file__).with_name("setup.sh")
FLAGS = ("BELL_PAGE", "BELL_ALERT", "BELL_CHIME", "BELL_VOICE", "BELL_NATURAL_VOICE")
QUIET = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
NAME = re.compile(r"^[\w' .-]{0,40}$")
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


def read_settings():
    """The saved settings, as setup.sh wrote them (KEY=value lines)."""
    settings = {}
    if CONFIG.exists():
        for line in CONFIG.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.startswith("BELL_"):
                settings[key] = value.strip().strip('"')
    return settings


def save_settings(changes):
    """Apply changed settings through setup.sh. Returns (ok, message)."""
    settings = {**read_settings(), **changes}
    for key in FLAGS:
        if settings.get(key, "on") not in ("on", "off"):
            return False, f"{key} must be on or off"
    volume = settings.get("BELL_VOLUME", "85")
    if not volume.isdigit() or int(volume) > 100:
        return False, "Volume must be a whole number from 0 to 100"
    if not NAME.match(settings.get("BELL_NAME", "")):
        return False, "Name may only contain letters, spaces, dots, dashes and apostrophes"
    if settings.get("BELL_QUIET_HOURS", "") not in ("", "off") and not QUIET.match(settings["BELL_QUIET_HOURS"]):
        return False, "Quiet hours must look like 20:00-08:00"
    settings["BELL_PAGE"] = "on"  # the page cannot switch itself off
    env = {**os.environ, **{k: v for k, v in settings.items() if k.startswith("BELL_")}}
    if env.get("BELL_QUIET_HOURS", "") == "":
        env["BELL_QUIET_HOURS"] = "off"
    run = subprocess.run(["bash", str(SETUP), "--yes"], env=env, capture_output=True, text=True)
    return run.returncode == 0, (run.stdout + run.stderr).strip().splitlines()[-1:] or [""]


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
  .settings { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:6px 18px; margin-bottom:24px; }
  .row { display:flex; align-items:center; justify-content:space-between; gap:16px; padding:12px 0; border-bottom:1px solid var(--line); }
  .row:last-child { border-bottom:0; }
  .row .label b { font-weight:550; display:block; } .row .label span { color:var(--muted); font-size:13px; }
  .switch { position:relative; width:40px; height:24px; flex:none; }
  .switch input { opacity:0; width:0; height:0; }
  .switch i { position:absolute; inset:0; border-radius:12px; background:var(--line); cursor:pointer; transition:.15s; }
  .switch i::after { content:""; position:absolute; left:3px; top:3px; width:18px; height:18px; border-radius:50%; background:#fff; transition:.15s; box-shadow:0 1px 2px rgba(0,0,0,.2); }
  .switch input:checked + i { background:#16a34a; } .switch input:checked + i::after { transform:translateX(16px); }
  .switch input:disabled + i { opacity:.4; cursor:default; }
  .inline { display:flex; align-items:center; gap:8px; }
  input[type=time], input[type=text] { font:inherit; font-size:13px; color:var(--ink); background:var(--bg); border:1px solid var(--line); border-radius:6px; padding:5px 8px; }
  input[type=text] { width:120px; }
  input[type=range] { width:160px; accent-color:#16a34a; }
  .num { color:var(--muted); font-size:13px; width:34px; text-align:right; font-variant-numeric:tabular-nums; }
  .status { color:var(--muted); font-size:13px; min-height:18px; margin:-14px 0 18px; text-align:right; }
  .status.error { color:var(--red); }
  .empty { text-align:center; color:var(--muted); padding:72px 0; }
  .empty b { display:block; color:var(--ink); font-size:17px; margin-bottom:4px; }
</style></head>
<body><main>
  <header><h1>Bells<span class="count" id="count"></span></h1>
    <div><button class="link" id="toggle-settings">Settings</button><button class="link" id="clear-all" hidden>Clear all</button></div></header>
  <section class="settings" id="settings" hidden>
    <div class="row"><div class="label"><b>Alert</b><span>On-screen box that stays until clicked</span></div><label class="switch"><input type="checkbox" data-key="BELL_ALERT"><i></i></label></div>
    <div class="row"><div class="label"><b>Chime</b><span>One chime, even when muted</span></div><label class="switch"><input type="checkbox" data-key="BELL_CHIME"><i></i></label></div>
    <div class="row"><div class="label"><b>Voice</b><span>Says your name and the reason</span></div><label class="switch"><input type="checkbox" data-key="BELL_VOICE"><i></i></label></div>
    <div class="row"><div class="label"><b>Natural voice</b><span>Human-sounding voice instead of the built-in one (first time: ~120 MB download)</span></div><label class="switch"><input type="checkbox" data-key="BELL_NATURAL_VOICE"><i></i></label></div>
    <div class="row"><div class="label"><b>Volume</b><span>How loud the chime and voice play</span></div>
      <div class="inline"><input type="range" id="volume" min="0" max="100" step="5"><span id="volume-value" class="num"></span></div></div>
    <div class="row"><div class="label"><b>Name</b><span>What the voice calls you</span></div><input type="text" id="name" placeholder="Your name"></div>
    <div class="row"><div class="label"><b>Quiet hours</b><span>No chime or voice; bells still show here</span></div>
      <div class="inline"><input type="time" id="quiet-start"><span>to</span><input type="time" id="quiet-end"><label class="switch"><input type="checkbox" id="quiet-on"><i></i></label></div></div>
  </section>
  <div class="status" id="status"></div>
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
async function post(path) { return fetch(path, {method:'POST', headers:{'X-Bells':'1'}}); }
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
const status = document.getElementById('status');
let settings = {};
function showSettings() {
  document.querySelectorAll('[data-key]').forEach(i => i.checked = (settings[i.dataset.key] || 'on') === 'on');
  document.querySelector('[data-key=BELL_NATURAL_VOICE]').disabled = (settings.BELL_VOICE || 'on') !== 'on';
  document.getElementById('name').value = settings.BELL_NAME || '';
  document.getElementById('volume').value = settings.BELL_VOLUME || 85;
  document.getElementById('volume-value').textContent = (settings.BELL_VOLUME || 85) + '%';
  const q = settings.BELL_QUIET_HOURS;
  const [start, end] = (q || '20:00-08:00').split('-');
  document.getElementById('quiet-start').value = start; document.getElementById('quiet-end').value = end;
  document.getElementById('quiet-on').checked = !!q;
}
async function loadSettings() { settings = await (await fetch('/settings.json')).json(); showSettings(); }
async function save(changes) {
  status.className = 'status';
  status.textContent = changes.BELL_NATURAL_VOICE === 'on' ? 'Saving… (installing the natural voice can take a minute)' : 'Saving…';
  const r = await fetch('/settings', {method:'POST', headers:{'Content-Type':'application/json', 'X-Bells':'1'}, body:JSON.stringify(changes)});
  const body = await r.json();
  status.textContent = r.ok ? 'Saved' : 'Not saved: ' + body.message;
  if (!r.ok) status.className = 'status error';
  await loadSettings();
  if (r.ok) setTimeout(() => { if (status.textContent === 'Saved') status.textContent = ''; }, 2000);
}
document.querySelectorAll('[data-key]').forEach(i => i.onchange = () => save({[i.dataset.key]: i.checked ? 'on' : 'off'}));
const volume = document.getElementById('volume');
volume.oninput = () => document.getElementById('volume-value').textContent = volume.value + '%';
volume.onchange = () => save({BELL_VOLUME: volume.value});
document.getElementById('name').onchange = e => save({BELL_NAME: e.target.value.trim()});
function saveQuiet() {
  const on = document.getElementById('quiet-on').checked;
  const s = document.getElementById('quiet-start').value, e = document.getElementById('quiet-end').value;
  save({BELL_QUIET_HOURS: on && s && e ? s + '-' + e : 'off'});
}
['quiet-start', 'quiet-end', 'quiet-on'].forEach(id => document.getElementById(id).onchange = saveQuiet);
document.getElementById('toggle-settings').onclick = () => {
  const panel = document.getElementById('settings'); panel.hidden = !panel.hidden;
  if (!panel.hidden) loadSettings();
};
if (location.hash === '#settings') { document.getElementById('settings').hidden = false; loadSettings(); }
render(); setInterval(render, 5000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def from_this_page(self):
        """Only this page may act: the Host must be this server (blocks DNS rebinding), and
        writes need the X-Bells header, which other websites cannot add without a CORS
        preflight this server never answers."""
        return self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}")

    def do_GET(self):
        if not self.from_this_page():
            return self.reply(403)
        if self.path == "/settings.json":
            self.reply(200, json.dumps(read_settings()), "application/json")
        elif self.path == "/bells.json":
            self.reply(200, json.dumps([{**b, "id": bell_id(b)} for b in read_bells()]), "application/json")
        else:
            self.reply(200, PAGE)

    def do_POST(self):
        if not self.from_this_page() or self.headers.get("X-Bells") != "1":
            return self.reply(403)
        if self.path == "/settings":
            length = int(self.headers.get("Content-Length", 0))
            changes = {k: str(v) for k, v in json.loads(self.rfile.read(length) or b"{}").items() if k.startswith("BELL_")}
            ok, message = save_settings(changes)
            self.reply(200 if ok else 400, json.dumps({"message": message if isinstance(message, str) else message[0]}), "application/json")
        elif self.path.startswith("/focus/"):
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
