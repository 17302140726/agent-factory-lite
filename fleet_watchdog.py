#!/usr/bin/env python3
"""fleet_watchdog.py — 15-minute cron watchdog for an agent fleet.

Checks every agent container declared in docker-compose.yml:
  1. container is running
  2. container is healthy (if a healthcheck is defined)
  3. state files were touched recently (no task stuck longer than STALE_HOURS)

Actions:
  - dead/unhealthy container  -> docker compose up -d <service>  (restart)
  - stale task                -> append a nudge line to the orchestrator inbox
                                  (queue-external escalation, no docker exec)
  - anything that fails twice in a row -> ALERT file + optional webhook

Exit codes: 0 all good, 1 something needed fixing, 2 config error.
Runs anywhere python3.8+ lives. Standard library only.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------- config ---
COMPOSE_FILE = Path(os.environ.get("FLEET_COMPOSE", "docker-compose.yml"))
STATE_DIR = Path(os.environ.get("FLEET_STATE", "state"))
INBOX = Path(os.environ.get("FLEET_INBOX", "state/orchestrator_inbox.md"))
ALERT_FILE = Path(os.environ.get("FLEET_ALERT", "state/ALERTS.md"))
STALE_HOURS = float(os.environ.get("FLEET_STALE_HOURS", "6"))
WEBHOOK_URL = os.environ.get("FLEET_WEBHOOK", "").strip()   # optional
HEALTH_GRACE_MIN = float(os.environ.get("FLEET_HEALTH_GRACE", "3"))  # container up < 3min = skip healthcheck

# ------------------------------------------------------------------ utils ---
def log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

def sh(cmd: list) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"

def compose_services() -> dict:
    """Parse service names + healthcheck presence out of the compose file
    with a regex (no yaml dep needed). Returns {service: has_healthcheck}."""
    text = COMPOSE_FILE.read_text()
    services = {}
    # top-level services: block starts at two-space indent under "services:"
    for m in re.finditer(r"^  ([a-zA-Z0-9_-]+):\s*$", text, re.M):
        name = m.group(1)
        # capture the service block (until next same-indent key or EOF)
        start = m.end()
        nxt = re.search(r"^  [a-zA-Z0-9_-]+:\s*$", text[start:], re.M)
        block = text[start: start + nxt.start()] if nxt else text[start:]
        services[name] = "healthcheck:" in block
    return services

def container_state(service: str) -> tuple[str, str]:
    """Returns (status, health) — status like Up/Exited, health like
    healthy/unstarting/none."""
    rc, out = sh(["docker", "compose", "-f", str(COMPOSE_FILE), "ps", "--all",
                  "--format", "{{.Name}}|{{.State}}|{{.Status}}", service])
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) >= 3:
            state = parts[1]
            health = "none"
            hm = re.search(r"\(([^)]+)\)", parts[2])
            if hm:
                health = hm.group(1)
            return state, health
    return "missing", "none"

def up_since_minutes(service: str) -> float:
    rc, out = sh(["docker", "inspect", "-f",
                  "{{.State.StartedAt}}", f"compose-{service}-1"])
    if rc != 0:
        # fallback name pattern
        rc, out = sh(["docker", "inspect", "-f", "{{.State.StartedAt}}", service])
        if rc != 0:
            return 999.0
    try:
        from datetime import datetime, timezone
        started = datetime.strptime(out.strip()[:19], "%Y-%m-%dT%H:%M:%S")
        started = started.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - started).total_seconds() / 60
    except Exception:
        return 999.0

# -------------------------------------------------------------- main loop ---
def main() -> int:
    if not COMPOSE_FILE.exists():
        log(f"FATAL compose file not found: {COMPOSE_FILE}")
        return 2
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    problems = []
    fixed = []

    for service, has_hc in compose_services().items():
        status, health = container_state(service)

        if status in ("missing", "exited"):
            log(f"RESTART {service}: state={status}")
            rc, _ = sh(["docker", "compose", "-f", str(COMPOSE_FILE),
                        "up", "-d", service])
            (fixed if rc == 0 else problems).append(
                f"{service}: was {status}, restart {'ok' if rc == 0 else 'FAILED'}")
            continue

        if has_hc and health in ("unhealthy",) and up_since_minutes(service) > HEALTH_GRACE_MIN:
            log(f"RESTART {service}: health={health}")
            rc, _ = sh(["docker", "compose", "-f", str(COMPOSE_FILE),
                        "restart", service])
            (fixed if rc == 0 else problems).append(
                f"{service}: unhealthy, restart {'ok' if rc == 0 else 'FAILED'}")

    # ---- stale state files -------------------------------------------------
    now = time.time()
    if STATE_DIR.exists():
        for f in STATE_DIR.glob("*.json"):
            age_h = (now - f.stat().st_mtime) / 3600
            if age_h > STALE_HOURS:
                line = f"- {time.strftime('%F %T')} watchdog: `{f.name}` " \
                       f"untouched for {age_h:.1f}h — check the worker loop"
                with INBOX.open("a") as fh:
                    fh.write(line + "\n")
                problems.append(f"state/{f.name} stale {age_h:.1f}h (nudged)")

    # ---- report -------------------------------------------------------------
    if problems:
        with ALERT_FILE.open("a") as fh:
            fh.write(f"\n## {time.strftime('%F %T')} watchdog round\n")
            for p in problems:
                fh.write(f"- {p}\n")
        log(f"PROBLEMS: {problems}")
        if WEBHOOK_URL:
            try:
                import urllib.request
                data = json.dumps({"text": "fleet watchdog: " +
                                   "; ".join(problems)}).encode()
                req = urllib.request.Request(WEBHOOK_URL, data=data,
                                             headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=10)
            except Exception as e:  # webhook is best-effort
                log(f"webhook failed: {e}")
        return 1
    if fixed:
        log(f"AUTO-FIXED: {fixed}")
    log("all clear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
