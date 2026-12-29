"""Local, opt-in Codex queue. Never queries or bypasses usage limits."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid

DEFAULT_DB = Path.home() / ".codex-resume" / "queue.sqlite3"
MAX_ATTEMPTS = 8
RESUME_NOTE = (
    "Continue the previously requested task from its latest verified checkpoint. "
    "Read STATE.md and TODO.md if present, inspect git status and changes, "
    "and verify what was already completed. Do not repeat side effects or "
    "commit/push without authorization. Update the checkpoint and run relevant tests. "
    "If uncertain or blocked, stop and explain."
)


def connect(path):
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, cwd TEXT NOT NULL, prompt TEXT NOT NULL,
        session TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        due REAL NOT NULL, reason TEXT NOT NULL DEFAULT ''
    )""")
    db.commit()
    if os.name != "nt":
        path.chmod(0o600)
    return db


def session_id(value):
    return str(uuid.UUID(value))


def enqueue(db, cwd, prompt, session=None):
    cwd = Path(cwd).expanduser().resolve(strict=True)
    if not cwd.is_dir() or not (cwd / ".git").exists():
        raise ValueError("Select a Git project root (including a worktree).")
    if not prompt.strip():
        raise ValueError("A nonempty task prompt is required.")
    session = session_id(session) if session else None
    job = str(uuid.uuid4())
    with db:
        db.execute("INSERT INTO jobs VALUES (?, ?, ?, ?, 'queued', 0, ?, '')",
                   (job, str(cwd), prompt, session, time.time()))
    return job


def claim(db, now):
    # A transaction prevents simultaneous scheduled/manual launches. A crash
    # leaves 'running' intentionally: do not guess if the child made changes.
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM jobs WHERE status='running'").fetchone():
        db.commit()
        return None
    row = db.execute("""SELECT * FROM jobs WHERE status IN ('queued','waiting')
                        AND due <= ? ORDER BY due, id LIMIT 1""", (now,)).fetchone()
    if row:
        db.execute("UPDATE jobs SET status='running', attempts=attempts+1 WHERE id=?",
                   (row["id"],))
    db.commit()
    return row


def settle(db, job, status, reason, due=0):
    with db:
        db.execute("UPDATE jobs SET status=?, reason=?, due=? WHERE id=? AND status='running'",
                   (status, reason, due, job))


def is_limit(message):
    s = message.lower()
    if re.search(r"insufficient.quota|billing|payment|credit balance|invalid.api.key|authentication", s):
        return False
    return bool(re.search(r"usage.limit|rate.limit|too many requests|usage cap", s))


def event_errors(event):
    kind = event.get("type")
    if kind not in ("error", "turn.failed"):
        return []
    candidates = [event.get("message"), event.get("error")]
    result = []
    for item in candidates:
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, dict):
            result.extend(v for k in ("message", "code", "type")
                          if isinstance(v := item.get(k), str))
    return [" ".join(result)] if result else ["unclassified error"]


def tick(db, executable=None, now=None):
    now = time.time() if now is None else now
    executable = executable or shutil.which("codex")
    if not executable:
        print("Codex CLI unavailable; queue unchanged.")
        return
    row = claim(db, now)
    if not row:
        print("No due job, or another job is running.")
        return
    job, sid, attempts = row["id"], row["session"], row["attempts"] + 1
    try:
        cwd = Path(row["cwd"])
        if not cwd.is_dir() or not (cwd / ".git").exists():
            raise ValueError("Project unavailable")
        args = [executable, "exec", "--json", "--sandbox", "workspace-write",
                "--cd", str(cwd)]
        if sid:
            args += ["resume", sid, "-"]
            prompt = RESUME_NOTE + "\n\nOriginal authorized task:\n" + row["prompt"]
        else:
            args += ["-"]
            prompt = row["prompt"] + "\n\n" + RESUME_NOTE
        completed, errors, malformed, retry_after = False, [], False, 0
        # Prompt via stdin, not process arguments. Do not persist raw output.
        with tempfile.TemporaryFile(mode="w+b") as input_file:
            input_file.write(prompt.encode("utf-8"))
            input_file.seek(0)
            proc = subprocess.Popen(args, cwd=cwd, stdin=input_file, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                    errors="replace")
            try:
                for line in proc.stdout:
                    try:
                        event = json.loads(line)
                        if not isinstance(event, dict):
                            raise ValueError()
                    except ValueError:
                        malformed = True
                        continue
                    if event.get("type") == "thread.started":
                        reported = session_id(event["thread_id"])
                        if sid and reported != sid:
                            raise ValueError("Unexpected session")
                        sid = reported
                        with db:
                            db.execute("UPDATE jobs SET session=? WHERE id=?", (sid, job))
                    if event.get("type") == "turn.completed":
                        completed = True
                    errors.extend(event_errors(event))
                    if event.get("type") in ("error", "turn.failed"):
                        detail = event.get("error")
                        for source in (event, detail if isinstance(detail, dict) else {}):
                            seconds = source.get("retry_after_seconds")
                            if isinstance(seconds, (int, float)) and 0 < seconds < float("inf"):
                                retry_after = max(retry_after, seconds)
                code = proc.wait()
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                proc.stdout.close()
        if code == 0 and completed and not malformed:
            settle(db, job, "turn_completed", "CLI turn completed; verify task outcome.")
        elif sid and errors and all(is_limit(e) for e in errors) and not malformed and attempts < MAX_ATTEMPTS:
            delay = max(retry_after, min(3600 * 2 ** (attempts - 1), 86400))
            settle(db, job, "waiting", "Explicit limit; retry with backoff.", time.time() + delay)
        else:
            settle(db, job, "review", "Uncertain failure or retry cap; inspect before resuming.")
    except Exception:
        settle(db, job, "review", "Local execution/setup error; inspect manually.")
    print(job, db.execute("SELECT status FROM jobs WHERE id=?", (job,)).fetchone()[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="action", required=True)
    add = sub.add_parser("enqueue")
    add.add_argument("project")
    add.add_argument("prompt_file", type=Path)
    add.add_argument("--session")
    sub.add_parser("tick")
    sub.add_parser("status")
    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")
    recover = sub.add_parser("mark-review")
    recover.add_argument("id")
    recover.add_argument("--confirm-stopped", action="store_true", required=True,
                         help="Only after checking that all previous Codex processes stopped.")
    args = parser.parse_args()
    with connect(args.db) as db:
        if args.action == "enqueue":
            print(enqueue(db, args.project, args.prompt_file.read_text(encoding="utf-8-sig"), args.session))
        elif args.action == "tick":
            tick(db)
        elif args.action == "status":
            for row in db.execute("SELECT id,status,attempts,due,reason,session FROM jobs ORDER BY rowid"):
                due = time.strftime("%Y-%m-%d %H:%M", time.localtime(row["due"])) if row["due"] else "-"
                print(row["id"], row["status"], row["attempts"], due, row["reason"], "session:", row["session"] or "-")
        elif args.action == "mark-review":
            settle(db, args.id, "review", "User confirmed worker stopped; verify changes manually.")
        elif args.action == "cancel":
            result = db.execute("UPDATE jobs SET status='cancelled', reason='User cancelled', due=0 "
                                "WHERE id=? AND status IN ('queued','waiting')", (args.id,))
            print("Cancelled." if result.rowcount else "Not cancellable (running or finished).")


if __name__ == "__main__":
    main()
