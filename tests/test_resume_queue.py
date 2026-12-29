import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import resume_queue as q

SID = "11111111-2222-4333-8444-555555555555"


class FakeProcess:
    def __init__(self, events, code):
        self.stdout = io.StringIO("".join(json.dumps(e) + "\n" for e in events))
        self.code = code

    def wait(self):
        return self.code

    def poll(self):
        return self.code


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".git").mkdir()
        self.db_path = self.root / "private" / "queue.db"
        self.db = q.connect(self.db_path)
        self.id = q.enqueue(self.db, self.root, "test only")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def row(self):
        return self.db.execute("SELECT * FROM jobs WHERE id=?", (self.id,)).fetchone()

    def run_events(self, events, code=1):
        with patch.object(q.subprocess, "Popen", return_value=FakeProcess(events, code)) as launch:
            q.tick(self.db, executable="codex")
            return launch

    def test_rate_limit_and_exact_resume(self):
        launch = self.run_events([{"type": "thread.started", "thread_id": SID},
                                  {"type": "turn.failed", "error": {"message": "usage limit reached"}}])
        self.assertEqual(self.row()["status"], "waiting")
        self.assertEqual(self.row()["session"], SID)
        self.assertGreater(self.row()["due"], time.time() + 3500)
        self.assertNotIn("test only", launch.call_args.args[0])
        with patch.object(q.subprocess, "Popen") as early:
            q.tick(self.db, executable="codex")
            early.assert_not_called()
        with self.db:
            self.db.execute("UPDATE jobs SET due=0")
        launch = self.run_events([{"type": "thread.started", "thread_id": SID},
                                  {"type": "turn.completed"}], 0)
        self.assertEqual(self.row()["status"], "turn_completed")
        self.assertEqual(launch.call_args.args[0][-3:], ["resume", SID, "-"])
        with patch.object(q.subprocess, "Popen") as done:
            q.tick(self.db, executable="codex")
            done.assert_not_called()

    def test_auth_or_billing_never_retry(self):
        self.run_events([{"type": "thread.started", "thread_id": SID},
                         {"type": "error", "message": "rate limit billing failure"}])
        self.assertEqual(self.row()["status"], "review")

    def test_no_session_never_retry(self):
        self.run_events([{"type": "error", "message": "usage limit"}])
        self.assertEqual(self.row()["status"], "review")

    def test_unknown_failure_never_retry(self):
        self.run_events([{"type": "thread.started", "thread_id": SID},
                         {"type": "turn.failed", "error": {"message": "unknown"}}])
        self.assertEqual(self.row()["status"], "review")

    def test_claim_is_exclusive_and_crash_safe(self):
        self.assertIsNotNone(q.claim(self.db, time.time()))
        other = q.connect(self.db_path)
        try:
            q.enqueue(other, self.root, "other job")
            self.assertIsNone(q.claim(other, time.time()))
            self.assertEqual(self.row()["status"], "running")
        finally:
            other.close()

    def test_attempt_cap(self):
        with self.db:
            self.db.execute("UPDATE jobs SET attempts=?", (q.MAX_ATTEMPTS - 1,))
        self.run_events([{"type": "thread.started", "thread_id": SID},
                         {"type": "error", "message": "rate limit"}])
        self.assertEqual(self.row()["status"], "review")

    def test_missing_cli_is_noop(self):
        with patch.object(q.shutil, "which", return_value=None):
            q.tick(self.db)
        self.assertEqual(self.row()["status"], "queued")

    def test_wrong_session_never_retry(self):
        with self.db:
            self.db.execute("UPDATE jobs SET session=?", (SID,))
        self.run_events([{"type": "thread.started", "thread_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"},
                         {"type": "error", "message": "rate limit"}])
        self.assertEqual(self.row()["status"], "review")


if __name__ == "__main__":
    unittest.main()
