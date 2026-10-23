#!/usr/bin/env python3
"""taskq.py — the file-backed ledger that every agent talks through.

One JSON file is the source of truth for who is doing what. Claims expire,
revisions are counted, and anything rejected three times escalates to a
human automatically. Writes go through a temp file + atomic rename, so a
crash mid-write can never leave you with half a ledger.

Usage:
  python3 taskq.py add <worker> "<title>"
  python3 taskq.py claim <worker-id>
  python3 taskq.py complete <task-id> <approved|review|rejected>
  python3 taskq.py status
Options:
  --file queue.json   ledger location (default ./queue.json)
"""
import argparse, json, os, sys, time

MAX_REVISIONS = 3      # rejections before a task becomes a human problem
CLAIM_TTL_MIN = 45     # a claim older than this is presumed dead


def load(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"next_id": 1, "tasks": {}}


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)          # atomic on POSIX: no half-written ledger


def reap(data, now):
    """Return expired claims to the queue — a dead worker holds nothing hostage."""
    for t in data["tasks"].values():
        if t["state"] == "claimed" and now - t["claimed_at"] > CLAIM_TTL_MIN * 60:
            t["state"] = "pending"
            t["claim_expired"] = t.get("claim_expired", 0) + 1


def cmd_add(a, data, now):
    tid = f"t-{data['next_id']:04d}"
    data["next_id"] += 1
    data["tasks"][tid] = {"id": tid, "worker": a.worker, "title": a.title,
                          "state": "pending", "attempts": 0, "created_at": now}
    print(f"added {tid} -> {a.worker} (pending)")


def cmd_claim(a, data, now):
    ready = sorted((t for t in data["tasks"].values()
                    if t["state"] == "pending" and t["worker"] == a.worker_id),
                   key=lambda t: t["created_at"])
    if not ready:
        print(f"nothing to claim for {a.worker_id}")
        return
    t = ready[0]
    t["state"], t["claimed_by"], t["claimed_at"] = "claimed", a.worker_id, now
    print(f"claimed {t['id']} as {a.worker_id}")


def cmd_complete(a, data, now):
    t = data["tasks"].get(a.task_id)
    if not t:
        sys.exit(f"unknown task: {a.task_id}")
    if a.verdict == "approved":
        t["state"] = "approved"
        print(f"completed {t['id']} -> approved")
    elif a.verdict == "review":
        t["state"] = "review"
        print(f"completed {t['id']} -> review (awaiting qc-agent)")
    else:  # rejected
        t["attempts"] += 1
        if t["attempts"] >= MAX_REVISIONS:
            t["state"] = "escalated"
            print(f"rejection {t['attempts']}/{MAX_REVISIONS} on {t['id']} "
                  f"-> ESCALATED to human")
        else:
            t["state"] = "pending"
            print(f"rejection {t['attempts']}/{MAX_REVISIONS} on {t['id']} -> requeued")


def cmd_status(a, data, now):
    print(f"{'ID':<8}{'WORKER':<11}{'STATE':<11}{'REV':<5}{'WAIT':<6}TITLE")
    for t in sorted(data["tasks"].values(), key=lambda t: t["id"]):
        wait = int((now - t["created_at"]) / 60)
        print(f"{t['id']:<8}{t['worker']:<11}{t['state']:<11}{t['attempts']:<5}"
              f"{str(wait) + 'm':<6}{t['title'][:44]}")
    from collections import Counter
    c = Counter(t["state"] for t in data["tasks"].values())
    print(f"{len(data['tasks'])} tasks | {c.get('approved', 0)} approved, "
          f"{c.get('claimed', 0)} claimed, {c.get('review', 0)} review, "
          f"{c.get('pending', 0)} pending"
          + (f", {c['escalated']} ESCALATED [!]" if c.get("escalated") else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", default="queue.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add");          s.add_argument("worker"); s.add_argument("title")
    s = sub.add_parser("claim");        s.add_argument("worker_id")
    s = sub.add_parser("complete");     s.add_argument("task_id")
    s.add_argument("verdict", choices=["approved", "review", "rejected"])
    sub.add_parser("status")
    a = p.parse_args()

    data = load(a.file)
    now = time.time()
    reap(data, now)
    {"add": cmd_add, "claim": cmd_claim,
     "complete": cmd_complete, "status": cmd_status}[a.cmd](a, data, now)
    save(a.file, data)


if __name__ == "__main__":
    main()
