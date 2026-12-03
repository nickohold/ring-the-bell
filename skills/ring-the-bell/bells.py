#!/usr/bin/env python3
"""Bells: the log of every emergency bell Claude rang, and the page that shows it.

  bells.py log <reason> <cwd> <terminal_id> <session_title> <remote_session> <rex_block>
                                                               append one bell, print its id (called by ring.sh)
  bells.py stop <bell_id>                                      stop that bell's sound and put the volume back
  bells.py go <bell_id>                                        open the session that rang it (Ghostty, Rex or Claude desktop)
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
import shutil
import signal
import socket
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path.home() / ".claude" / "bells" / "bells.jsonl"
CONFIG = Path.home() / ".claude" / "bells" / "config"
PLAYING = Path.home() / ".claude" / "bells" / "playing"  # one file per bell whose sound is playing, written by ring.sh
BELL_ID = re.compile(r"^[0-9a-f]{12}$")
SETUP = Path(__file__).with_name("setup.sh")
FLAGS = ("BELL_PAGE", "BELL_ALERT", "BELL_CHIME", "BELL_VOICE", "BELL_NATURAL_VOICE")
QUIET = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
NAME = re.compile(r"^[\w' .-]{0,40}$")
PORT = 7341
TERMINAL_ID = re.compile(r"^[0-9A-F-]{36}$")  # Ghostty terminal ids are UUIDs
REMOTE_SESSION = re.compile(r"^session_[A-Za-z0-9_-]{1,80}$")  # a Claude Code session connected to claude.ai
REX_BLOCK = re.compile(r"^block:[0-9a-f-]{36}$")  # a Rex terminal pane
GO_TO = ("ghostty", "rex", "claude-desktop")  # where "Go to session" opens; the first is the default


def log_bell(reason, cwd, terminal_id, session_title, remote_session="", rex_block=""):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    bell = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "reason": reason,
        "project": Path(cwd).name,
        "cwd": cwd,
        "terminal_id": terminal_id,
        "session_title": session_title,
        "remote_session": remote_session if REMOTE_SESSION.match(remote_session) else "",
        "rex_block": rex_block if REX_BLOCK.match(rex_block) else "",
    }
    with LOG.open("a") as f:
        f.write(json.dumps(bell) + "\n")
    return bell_id(bell)


def bell_id(bell):
    """Stable id derived from the bell's content, so the log needs no id field."""
    key = f'{bell["time"]}|{bell["reason"]}|{bell.get("terminal_id", "")}'
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def read_bells():
    """Newest first."""
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text().splitlines() if line.strip()][::-1]


def stop_sound(bell_ids=None):
    """Stop the sound of the given bells (every playing bell when no ids are given) and put
    the volume back to what it was before the bell rang."""
    files = PLAYING.glob("*") if bell_ids is None else (PLAYING / i for i in bell_ids if BELL_ID.match(i))
    for file in files:
        try:
            state = dict(line.split("=", 1) for line in file.read_text().split())
        except (OSError, ValueError):
            continue
        file.unlink(missing_ok=True)
        pid = state.get("pid", "")
        if pid.isdigit():
            # Signal ring.sh first so it exits instead of moving on to its next sound once the
            # one playing now is killed; then end that sound (afplay, say, the voice render).
            try:
                os.kill(int(pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            subprocess.run(["pkill", "-TERM", "-P", pid])
        volume = state.get("volume", "")
        if volume.isdigit():
            subprocess.run(["osascript", "-e", f"set volume output volume {volume}"])
        if state.get("muted") == "true":
            subprocess.run(["osascript", "-e", "set volume with output muted"])


def clear(bell_ids=None):
    """Remove the given bells from the log, or every bell when no ids are given."""
    stop_sound(bell_ids)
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
    if settings.get("BELL_GO_TO", GO_TO[0]) not in GO_TO:
        return False, "Go to session must be one of: " + ", ".join(GO_TO)
    if settings.get("BELL_QUIET_HOURS", "") not in ("", "off") and not QUIET.match(settings["BELL_QUIET_HOURS"]):
        return False, "Quiet hours must look like 20:00-08:00"
    settings["BELL_PAGE"] = "on"  # the page cannot switch itself off
    env = {**os.environ, **{k: v for k, v in settings.items() if k.startswith("BELL_")}}
    if env.get("BELL_QUIET_HOURS", "") == "":
        env["BELL_QUIET_HOURS"] = "off"
    run = subprocess.run(["bash", str(SETUP), "--yes"], env=env, capture_output=True, text=True)
    return run.returncode == 0, (run.stdout + run.stderr).strip().splitlines()[-1:] or [""]


def go_to_session(bell_id_):
    """Open the session that rang this bell: first where the user chose (Ghostty, Rex or
    Claude desktop), then wherever else the bell knows how to reach it. A bell only knows
    the places it was rung from: its Ghostty terminal, its Rex pane, and its claude.ai
    session (for Claude desktop). True if it opened."""
    bell = next((b for b in read_bells() if bell_id(b) == bell_id_), None)
    if bell is None:
        return False
    openers = {
        "ghostty": lambda: focus_ghostty(bell.get("terminal_id", "")),
        "rex": lambda: focus_rex(bell.get("rex_block", "")),
        "claude-desktop": lambda: open_in_claude_desktop(bell.get("remote_session", "")),
    }
    chosen = read_settings().get("BELL_GO_TO", GO_TO[0])
    order = [chosen] + [target for target in GO_TO if target != chosen]
    return any(openers[target]() for target in order if target in openers)


def open_in_claude_desktop(remote_session):
    """Open the same live session in the Claude desktop app."""
    if not REMOTE_SESSION.match(remote_session):
        return False
    return subprocess.run(["open", f"claude://code/{remote_session}"]).returncode == 0


def focus_rex(block):
    """Show the Rex pane: focus it in its tab, show its session in the Rex app, bring Rex forward."""
    rex = shutil.which("rex")
    if not REX_BLOCK.match(block) or rex is None:
        return False
    run = lambda *args: subprocess.run([rex, *args], capture_output=True, text=True)
    inspect = run("session", "inspect", block, "--json")
    if inspect.returncode != 0:
        return False  # the pane is gone
    session_id = json.loads(inspect.stdout)["session_id"]
    window_id = json.loads(run("block", "inspect", block, "--json").stdout)["block"]["window_id"]
    run("focus", "-s", block, block)
    clients = json.loads(run("client", "ls", "--json").stdout)["clients"]
    # Switching the session the app shows needs Rex's Remote Control setting; without it this
    # step fails and the jump still works within the session Rex is showing.
    for client in clients:
        if client.get("info", {}).get("kind") == "app":
            run("-C", client["client_id"], "do", "session.select", f"session_id={session_id}", f"window_id={window_id}")
    return subprocess.run(["open", "-a", "Rex"]).returncode == 0


def focus_ghostty(terminal_id):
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
  :root {
    --bg:#faf6ee; --bg2:#f4efe4; --card:#fffdf8; --ink:#1f1d1a; --soft:#6e685e; --faint:#a59e92; --line:rgba(31,29,26,.09);
    --accent:#d93636; --accent-hi:#e54848; --accent-lo:rgba(217,54,54,.09); --on-accent:#fff; --err:#d93636;
    --serif: ui-serif, "New York", "Iowan Old Style", Georgia, serif;
    --sans: ui-rounded, "SF Pro Rounded", -apple-system, system-ui, sans-serif;
    --mono: ui-monospace, "SF Mono", Menlo, monospace;
  }
  * { box-sizing:border-box; }
  html { background:var(--bg); }
  body { margin:0; min-height:100vh; color:var(--ink); font:15px/1.5 var(--sans);
    background: radial-gradient(1200px 500px at 50% -180px, var(--accent-lo), transparent 70%), var(--bg); }
  body::before { /* paper grain */
    content:""; position:fixed; inset:0; pointer-events:none; opacity:.05; mix-blend-mode:overlay;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E"); }
  main { position:relative; max-width:720px; margin:0 auto; padding:64px 28px 96px; }

  header { display:flex; align-items:flex-end; gap:20px; margin-bottom:44px; padding-left:12px; }
  .bell { width:58px; height:58px; color:var(--accent); flex:none; transform-origin:50% 8%; filter:drop-shadow(0 6px 18px var(--accent-lo)); }
  .bell.swing { animation:swing 1.1s cubic-bezier(.36,.07,.19,.97); }
  @keyframes swing { 15%{transform:rotate(14deg)} 30%{transform:rotate(-12deg)} 45%{transform:rotate(8deg)} 60%{transform:rotate(-5deg)} 75%{transform:rotate(2deg)} 100%{transform:rotate(0)} }
  .title { flex:1; }
  h1 { font:600 44px/1 var(--serif); letter-spacing:-.02em; margin:0; }
  .summary { color:var(--soft); margin-top:8px; font-size:14px; }
  .summary b { color:var(--accent); font-weight:600; }
  .tools { display:flex; gap:4px; }
  .tool { background:none; border:1px solid transparent; color:var(--soft); font:500 13px var(--sans); padding:7px 12px; border-radius:999px; cursor:pointer; transition:.15s; }
  .tool:hover { color:var(--ink); border-color:var(--line); background:var(--bg2); }

  .day { font:600 11px var(--sans); letter-spacing:.14em; text-transform:uppercase; color:var(--faint); margin:34px 0 10px; display:flex; align-items:center; gap:12px; }
  .day::after { content:""; flex:1; height:1px; background:var(--line); }
  .bells { list-style:none; margin:0; padding:0; }
  .item { position:relative; display:grid; grid-template-columns:84px 1fr auto; gap:18px; align-items:start;
          padding:16px 14px 16px 0; border-radius:14px; transition:background .2s; }
  .item:hover { background:var(--card); }
  .item.new { animation:arrive .6s cubic-bezier(.2,.8,.2,1) both; }
  @keyframes arrive { from { opacity:0; transform:translateY(8px); } }
  .time { font:500 12px var(--mono); color:var(--faint); text-align:right; padding-top:5px; white-space:nowrap; }
  .fresh .time { color:var(--accent); }
  .fresh .time::before { content:""; display:inline-block; width:6px; height:6px; border-radius:50%; background:var(--accent); margin-right:7px; vertical-align:1px; box-shadow:0 0 0 3px var(--accent-lo); }
  .reason { font:500 19px/1.35 var(--serif); letter-spacing:-.005em; overflow-wrap:anywhere; }
  .meta { color:var(--faint); font-size:13px; margin-top:5px; display:flex; flex-wrap:wrap; gap:4px 14px; }
  .meta span { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:280px; }
  .actions { display:flex; gap:6px; align-items:center; padding-top:2px; }
  .go { display:inline-flex; align-items:center; gap:6px; background:transparent; color:var(--accent); border:1px solid var(--accent-lo);
        border-radius:999px; font:600 13px var(--sans); padding:6px 13px; cursor:pointer; transition:.18s; white-space:nowrap; }
  .item:hover .go:not(:disabled) { background:var(--accent); border-color:var(--accent); color:var(--on-accent); }
  .go:hover:not(:disabled) { background:var(--accent-hi) !important; transform:translateX(2px); }
  .go:disabled { color:var(--faint); border-color:var(--line); cursor:default; }
  .dismiss { opacity:.5; } .item:hover .dismiss { opacity:1; }
  .dismiss { width:30px; height:30px; display:grid; place-items:center; border-radius:50%; border:0; background:none; color:var(--faint); cursor:pointer; font-size:17px; }
  .dismiss:hover { background:var(--line); color:var(--ink); }
  .item.leaving { animation:leave .25s ease forwards; }
  @keyframes leave { to { opacity:0; transform:translateX(16px); } }

  .empty { text-align:center; padding:90px 0 40px; color:var(--soft); }
  .empty h2 { font:500 italic 30px var(--serif); color:var(--ink); margin:0 0 6px; }

  /* settings drawer */
  .scrim { position:fixed; inset:0; background:rgba(31,29,26,.25); opacity:0; pointer-events:none; transition:.25s; backdrop-filter:blur(2px); }
  .drawer { position:fixed; top:0; right:0; height:100vh; width:min(420px, 100vw); background:var(--bg2); border-left:1px solid var(--line);
            transform:translateX(100%); transition:transform .35s cubic-bezier(.2,.8,.2,1); padding:36px 30px; overflow:auto; }
  body.open .drawer { box-shadow:-30px 0 60px rgba(31,29,26,.12); }
  body.open .scrim { opacity:1; pointer-events:auto; } body.open .drawer { transform:none; }
  .drawer h2 { font:600 28px var(--serif); margin:0 0 4px; }
  .drawer .sub { color:var(--soft); font-size:13px; margin-bottom:26px; }
  .close { position:absolute; top:28px; right:24px; }
  .group { font:600 11px var(--sans); letter-spacing:.14em; text-transform:uppercase; color:var(--faint); margin:26px 0 6px; }
  .row { display:flex; align-items:center; justify-content:space-between; gap:16px; padding:13px 0; border-bottom:1px solid var(--line); }
  .row b { font-weight:600; display:block; } .row small { color:var(--soft); font-size:12.5px; }
  .switch { position:relative; width:42px; height:25px; flex:none; }
  .switch input { opacity:0; width:0; height:0; position:absolute; }
  .switch i { position:absolute; inset:0; border-radius:999px; background:var(--line); border:1px solid var(--line); cursor:pointer; transition:.2s; }
  .switch i::after { content:""; position:absolute; left:3px; top:3px; width:17px; height:17px; border-radius:50%; background:var(--soft); transition:.2s cubic-bezier(.2,.8,.2,1); }
  .switch input:checked + i { background:var(--ink); border-color:var(--ink); }
  .switch input:checked + i::after { transform:translateX(17px); background:var(--bg); }
  .switch input:focus-visible + i { outline:2px solid var(--soft); outline-offset:2px; }
  .switch input:disabled + i { opacity:.35; cursor:default; }
  .inline { display:flex; align-items:center; gap:8px; color:var(--soft); font-size:13px; }
  input[type=text], input[type=time] { font:500 13px var(--sans); color:var(--ink); background:var(--card); border:1px solid var(--line); border-radius:8px; padding:6px 9px; }
  input[type=text] { width:130px; }
  select { font:500 13px var(--sans); color:var(--ink); background:var(--card); border:1px solid var(--line); border-radius:8px; padding:6px 9px; } input:focus { outline:none; border-color:var(--soft); }
  input[type=range] { width:150px; accent-color:var(--ink); }
  .num { font:500 12px var(--mono); color:var(--soft); width:38px; text-align:right; }

  .toast { position:fixed; left:50%; bottom:28px; transform:translate(-50%, 20px); opacity:0; background:var(--ink); color:var(--bg);
           font:600 13px var(--sans); padding:10px 16px; border-radius:999px; transition:.25s; pointer-events:none; max-width:90vw; }
  .toast.show { opacity:1; transform:translate(-50%, 0); } .toast.error { background:var(--err); color:#fff; }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation:none !important; transition:none !important; } }
</style></head>
<body>
<main>
  <header>
    <svg class="bell" id="bell" viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <path d="M32 6v5" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
      <path d="M32 11c-10 0-17 7.5-17 18v11l-5 7h44l-5-7V29c0-10.5-7-18-17-18Z" fill="currentColor" fill-opacity=".16" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round"/>
      <path d="M26 52a6 6 0 0 0 12 0" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
      <path d="M22 28c.6-5 3.6-8.6 8-9.8" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity=".55"/>
    </svg>
    <div class="title"><h1>Bells</h1><div class="summary" id="summary">&nbsp;</div></div>
    <div class="tools"><button class="tool" id="clear-all" hidden>Clear all</button><button class="tool" id="open-settings">Settings</button></div>
  </header>
  <div id="list"></div>
  <div class="empty" id="empty" hidden><h2>All quiet.</h2>Nothing needs you right now.</div>
</main>

<div class="scrim" id="scrim"></div>
<aside class="drawer" id="drawer" aria-label="Settings">
  <button class="tool close" id="close-settings">Close</button>
  <h2>Settings</h2><div class="sub">Changes save as you make them.</div>
  <div class="group">When a bell rings</div>
  <div class="row"><div><b>Alert</b><small>A box on screen that stays until clicked</small></div><label class="switch"><input type="checkbox" data-key="BELL_ALERT"><i></i></label></div>
  <div class="row"><div><b>Chime</b><small>One chime, even when muted</small></div><label class="switch"><input type="checkbox" data-key="BELL_CHIME"><i></i></label></div>
  <div class="row"><div><b>Voice</b><small>Says your name and the reason</small></div><label class="switch"><input type="checkbox" data-key="BELL_VOICE"><i></i></label></div>
  <div class="row"><div><b>Natural voice</b><small>Human-sounding (first time: ~120 MB download)</small></div><label class="switch"><input type="checkbox" data-key="BELL_NATURAL_VOICE"><i></i></label></div>
  <div class="group">Sound</div>
  <div class="row"><div><b>Volume</b><small>For the chime and voice</small></div><div class="inline"><input type="range" id="volume" min="0" max="100" step="5"><span class="num" id="volume-value"></span></div></div>
  <div class="row"><div><b>Go to session opens</b><small>Falls back to wherever else the session can be reached</small></div>
    <select id="go-to"><option value="ghostty">Ghostty</option><option value="rex">Rex</option><option value="claude-desktop">Claude desktop</option></select></div>
  <div class="row"><div><b>Name</b><small>What the voice calls you</small></div><input type="text" id="name" placeholder="Your name"></div>
  <div class="group">Quiet hours</div>
  <div class="row"><div><b>No sound between</b><small>Bells still show here</small></div><label class="switch"><input type="checkbox" id="quiet-on"><i></i></label></div>
  <div class="row"><div class="inline"><input type="time" id="quiet-start"><span>and</span><input type="time" id="quiet-end"></div></div>
</aside>
<div class="toast" id="toast"></div>

<script>
const $ = id => document.getElementById(id);
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function post(path, body) {
  const headers = {'X-Bells': '1'};
  if (body) headers['Content-Type'] = 'application/json';
  return fetch(path, {method: 'POST', headers, body: body && JSON.stringify(body)});
}
let toastTimer;
function toast(text, error) {
  const t = $('toast'); t.textContent = text; t.className = 'toast show' + (error ? ' error' : '');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.className = 'toast' + (error ? ' error' : ''), error ? 5000 : 1800);
}

/* ---- bells ---- */
const seen = new Set(); let lastJson = '', firstLoad = true;
function dayLabel(d) {
  const today = new Date(); today.setHours(0,0,0,0);
  const day = new Date(d); day.setHours(0,0,0,0);
  const diff = (today - day) / 86400000;
  if (diff === 0) return 'Today'; if (diff === 1) return 'Yesterday';
  return d.toLocaleDateString([], {weekday:'long', day:'numeric', month:'long'});
}
function bellItem(b, isNew) {
  const when = new Date(b.time), fresh = Date.now() - when < 3600 * 1000;
  const li = el('li', 'item' + (isNew ? ' new' : '') + (fresh ? ' fresh' : ''));
  li.append(el('div', 'time', when.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'})));
  const body = el('div'); body.append(el('div', 'reason', b.reason));
  const meta = el('div', 'meta'); [b.project, b.session_title].filter(Boolean).forEach(m => meta.append(el('span', null, m)));
  body.append(meta); li.append(body);
  const actions = el('div', 'actions');
  const reachable = b.terminal_id || b.rex_block || b.remote_session;
  const go = el('button', 'go', reachable ? 'Open session →' : 'No session'); go.disabled = !reachable;
  go.onclick = async () => { post('/stop/' + b.id); if (!(await post('/go/' + b.id)).ok) { go.textContent = 'Session closed'; go.disabled = true; } };
  const x = el('button', 'dismiss', '×'); x.title = 'Clear'; x.setAttribute('aria-label', 'Clear this bell');
  x.onclick = async () => { li.classList.add('leaving'); await post('/clear/' + b.id); setTimeout(render, 220); };
  actions.append(go, x); li.append(actions);
  return li;
}
async function render() {
  const bells = await (await fetch('/bells.json')).json();
  const json = JSON.stringify(bells);
  if (json === lastJson) return; lastJson = json;
  const arrived = bells.some(b => !seen.has(b.id)) && !firstLoad;
  const fresh = bells.filter(b => Date.now() - new Date(b.time) < 3600 * 1000).length;
  $('summary').innerHTML = !bells.length ? 'Nothing waiting' :
    (fresh ? `<b>${fresh} in the last hour</b> · ` : '') + `${bells.length} ${bells.length === 1 ? 'bell' : 'bells'} kept`;
  $('clear-all').hidden = !bells.length; $('empty').hidden = !!bells.length;
  const list = $('list'); list.replaceChildren();
  let currentDay = null, ul = null, i = 0;
  for (const b of bells) {
    const label = dayLabel(new Date(b.time));
    if (label !== currentDay) { currentDay = label; list.append(el('div', 'day', label)); ul = el('ul', 'bells'); list.append(ul); }
    const isNew = firstLoad || !seen.has(b.id);
    const li = bellItem(b, isNew); if (isNew) li.style.animationDelay = (firstLoad ? Math.min(i, 12) * 40 : 0) + 'ms';
    ul.append(li); seen.add(b.id); i++;
  }
  if (arrived) { const bell = $('bell'); bell.classList.remove('swing'); void bell.offsetWidth; bell.classList.add('swing'); }
  firstLoad = false;
}
$('clear-all').onclick = async () => { if (confirm('Clear every bell?')) { await post('/clear-all'); render(); } };

/* ---- settings ---- */
let settings = {};
function showSettings() {
  document.querySelectorAll('[data-key]').forEach(i => i.checked = (settings[i.dataset.key] || 'on') === 'on');
  document.querySelector('[data-key=BELL_NATURAL_VOICE]').disabled = (settings.BELL_VOICE || 'on') !== 'on';
  $('name').value = settings.BELL_NAME || '';
  $('go-to').value = settings.BELL_GO_TO || 'ghostty';
  $('volume').value = settings.BELL_VOLUME || 85; $('volume-value').textContent = (settings.BELL_VOLUME || 85) + '%';
  const q = settings.BELL_QUIET_HOURS, [start, end] = (q || '20:00-08:00').split('-');
  $('quiet-start').value = start; $('quiet-end').value = end; $('quiet-on').checked = !!q;
}
async function loadSettings() { settings = await (await fetch('/settings.json')).json(); showSettings(); }
async function save(changes) {
  toast(changes.BELL_NATURAL_VOICE === 'on' ? 'Installing the natural voice… this can take a minute' : 'Saving…');
  const r = await post('/settings', changes); const body = await r.json();
  if (r.ok) toast('Saved'); else toast('Not saved: ' + body.message, true);
  await loadSettings();
}
document.querySelectorAll('[data-key]').forEach(i => i.onchange = () => save({[i.dataset.key]: i.checked ? 'on' : 'off'}));
$('go-to').onchange = e => save({BELL_GO_TO: e.target.value});
$('name').onchange = e => save({BELL_NAME: e.target.value.trim()});
$('volume').oninput = () => $('volume-value').textContent = $('volume').value + '%';
$('volume').onchange = () => save({BELL_VOLUME: $('volume').value});
function saveQuiet() {
  const on = $('quiet-on').checked, s = $('quiet-start').value, e = $('quiet-end').value;
  save({BELL_QUIET_HOURS: on && s && e ? s + '-' + e : 'off'});
}
['quiet-start', 'quiet-end', 'quiet-on'].forEach(id => $(id).onchange = saveQuiet);
function openSettings(open) { document.body.classList.toggle('open', open); if (open) loadSettings(); }
$('open-settings').onclick = () => openSettings(true);
$('close-settings').onclick = $('scrim').onclick = () => openSettings(false);
document.addEventListener('keydown', e => { if (e.key === 'Escape') openSettings(false); });
if (location.hash === '#settings') openSettings(true);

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
        elif self.path.startswith("/stop/"):
            stop_sound([self.path.removeprefix("/stop/")])
            self.reply(200)
        elif self.path.startswith("/go/"):
            self.reply(200 if go_to_session(self.path.removeprefix("/go/")) else 410)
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
        print(log_bell(*sys.argv[2:8]))
    elif command == "stop":
        stop_sound([sys.argv[2]])
    elif command == "go":
        sys.exit(0 if go_to_session(sys.argv[2]) else 1)
    elif command == "ensure":
        ensure_page_running()
    elif command == "open":
        ensure_page_running()
        subprocess.run(["open", f"http://localhost:{PORT}"])
    elif command == "serve":
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
