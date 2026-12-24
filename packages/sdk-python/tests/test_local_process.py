import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from agenthub_host import LocalProcessAdapter, LocalRunRequest


FIXTURE = Path(__file__).parent / "fixtures" / "agent.py"
ADAPTER = LocalProcessAdapter()


def request(
    mode="echo", *, run_id="run-1", timeout=3, value="xin chào", command=None, env=None
):
    return LocalRunRequest(
        run_id=run_id,
        command=command or [sys.executable, str(FIXTURE)],
        agent_dir=FIXTURE.parent,
        input={"mode": mode, "value": value},
        timeout_seconds=timeout,
        environment=env or {},
    )


class LocalProcessTests(unittest.TestCase):
    def test_json_utf8_logs_environment_and_cleanup(self):
        handle = ADAPTER.start(request(env={"DEV_TEST_SECRET": "configured"}))
        result = handle.wait(5)
        self.assertEqual(result.status, "succeeded")
        self.assertEqual(result.output["value"], "xin chào")
        self.assertEqual(result.output["run_id"], "run-1")
        self.assertEqual(result.output["secret_seen"], "configured")
        self.assertIn("agent log", result.stderr_tail)
        self.assertFalse(Path(result.output["work_dir"]).exists())
        self.assertGreaterEqual(result.duration_ms, 0)
        handle.cancel()
        self.assertEqual(handle.wait(), result)

    def test_each_run_has_a_separate_temporary_directory(self):
        first = ADAPTER.start(request(run_id="one"))
        second = ADAPTER.start(request(run_id="two"))
        a, b = first.wait(5), second.wait(5)
        self.assertEqual((a.status, b.status), ("succeeded", "succeeded"))
        self.assertNotEqual(a.output["work_dir"], b.output["work_dir"])
        self.assertFalse(Path(a.output["work_dir"]).exists())
        self.assertFalse(Path(b.output["work_dir"]).exists())

    def test_bad_output_and_nonzero_exit(self):
        for mode, error, exit_code in [
            ("invalid", "invalid_output", 0),
            ("array", "invalid_output", 0),
            ("double", "invalid_output", 0),
            ("nan", "invalid_output", 0),
            ("bad_utf8", "invalid_output", 0),
            ("nonzero", "nonzero_exit", 7),
        ]:
            with self.subTest(mode=mode):
                result = ADAPTER.start(request(mode)).wait(5)
                self.assertEqual(result.status, "failed")
                self.assertEqual(result.error_code, error)
                self.assertEqual(result.exit_code, exit_code)
                self.assertIsNone(result.output)

    def test_spawn_failure(self):
        result = ADAPTER.start(
            request(command=[str(FIXTURE.parent / "missing-executable")])
        ).wait()
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "spawn_failed")
        self.assertIsNone(result.exit_code)

    def test_output_limit_and_stderr_flood(self):
        result = ADAPTER.start(request("huge")).wait(5)
        self.assertEqual(result.error_code, "output_too_large")
        self.assertEqual(result.status, "failed")
        result = ADAPTER.start(request("stderr_flood")).wait(5)
        self.assertEqual(result.status, "succeeded")
        self.assertLessEqual(len(result.stderr_tail.encode()), 65536)
        result = ADAPTER.start(request("stderr_huge")).wait(5)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "stderr_too_large")

    def test_timeout_and_cancel(self):
        timed = ADAPTER.start(request("sleep", timeout=0.1))
        timed_dir = Path(timed._temp_dir.name)
        with self.assertRaises(TimeoutError):
            timed.wait(0.01)
        timed_result = timed.wait(5)
        self.assertEqual(timed_result.status, "timed_out")
        self.assertEqual(timed_result.error_code, "timed_out")
        self.assertFalse(timed_dir.exists())

        cancelled = ADAPTER.start(request("sleep"))
        cancelled_dir = Path(cancelled._temp_dir.name)
        cancelled.cancel()
        cancelled.cancel()
        cancelled_result = cancelled.wait(5)
        self.assertEqual(cancelled_result.status, "cancelled")
        self.assertEqual(cancelled_result.error_code, "cancelled")
        self.assertFalse(cancelled_dir.exists())

    @unittest.skipIf(os.name == "nt", "POSIX process-group check")
    def test_cancel_stops_descendants(self):
        handle = ADAPTER.start(request("child"))
        # The fixture writes child.pid only after its descendant has started.
        deadline = time.monotonic() + 3
        child_pid = None
        while time.monotonic() < deadline:
            temp_dir = handle._temp_dir
            if temp_dir is not None:
                pid_path = Path(temp_dir.name) / "child.pid"
                if pid_path.exists():
                    child_pid = int(pid_path.read_text())
                    break
            time.sleep(0.01)
        self.assertIsNotNone(child_pid)
        handle.cancel()
        self.assertEqual(handle.wait(5).status, "cancelled")
        self.assertFalse(pid_path.exists())
        # On macOS a reaped child disappears immediately; Linux can briefly expose a zombie.
        if sys.platform == "darwin":
            with self.assertRaises(ProcessLookupError):
                os.kill(child_pid, 0)

    @unittest.skipUnless(sys.platform == "darwin", "macOS process-group check")
    def test_success_stops_background_descendants(self):
        with tempfile.TemporaryDirectory() as external:
            beat = Path(external) / "beat"
            result = ADAPTER.start(request("orphan", value=str(beat))).wait(5)
            self.assertEqual(result.status, "succeeded")
            child_pid = result.output["child_pid"]
            try:
                before = beat.stat().st_size if beat.exists() else 0
                time.sleep(0.15)
                after = beat.stat().st_size if beat.exists() else 0
                self.assertEqual(before, after, "background child is still writing")
            finally:
                try:
                    os.kill(child_pid, 9)
                except ProcessLookupError:
                    pass

    def test_input_validation_and_no_shell_interpretation(self):
        with tempfile.TemporaryDirectory() as external:
            marker = Path(external) / "should-not-exist"
            safe = request(
                command=[sys.executable, str(FIXTURE), "$(touch " + str(marker) + ")"]
            )
            self.assertEqual(ADAPTER.start(safe).wait(5).status, "succeeded")
            self.assertFalse(marker.exists())
        previous_secret = os.environ.get("DEV_TEST_SECRET")
        os.environ["DEV_TEST_SECRET"] = "host-only"
        try:
            self.assertIsNone(ADAPTER.start(request()).wait(5).output["secret_seen"])
        finally:
            if previous_secret is None:
                os.environ.pop("DEV_TEST_SECRET", None)
            else:
                os.environ["DEV_TEST_SECRET"] = previous_secret
        for changed in [
            {"run_id": ""},
            {"command": []},
            {"input": []},
            {"timeout_seconds": 0},
            {"environment": {"BAD=KEY": "x"}},
        ]:
            with self.subTest(changed=changed):
                values = {**request().__dict__, **changed}
                with self.assertRaises(ValueError):
                    ADAPTER.start(LocalRunRequest(**values))


if __name__ == "__main__":
    unittest.main()
