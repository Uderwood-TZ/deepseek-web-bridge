import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "deepseek-web"
sys.path.insert(0, str(PLUGIN))
import server


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.addCleanup(patch.stopall)
        patch.object(server, "ROOT", self.root).start()
        patch.object(server, "STATE", self.root / "_bridge").start()

    def test_default_options_and_duplicate_job(self):
        first = server.create_job("test", True, True, 60)
        self.assertEqual(first, server.create_job("test", True, True, 60))
        self.assertNotEqual(first, server.create_job("test", True, False, 60))
        job = server.read_job(first)
        self.assertTrue(job["deep_think"])
        self.assertTrue(job["smart_search"])
        self.assertEqual(server.next_job()["id"], first)

    def test_old_answer_is_never_assigned(self):
        identifier = server.create_job("same", True, True, 60)
        server.record(identifier, state="sending", prior_identity="/a/chat/s/old")
        class Fake:
            def __init__(self, identity):
                self.identity = identity
            def read(self):
                return {"identity": self.identity, "prompt": "same", "answer": "verified",
                        "complete": True, "busy": False, "error": None, "links": []}
        server.poll(Fake("/a/chat/s/old"), server.read_job(identifier))
        self.assertEqual(server.read_job(identifier)["state"], "sending")
        server.poll(Fake("/a/chat/s/new"), server.read_job(identifier))
        job = server.read_job(identifier)
        self.assertEqual(job["state"], "completed")
        self.assertEqual(Path(job["output_dir"], "answer.md").read_text(), "verified")

    def test_interrupted_prepare_recovery_and_send_boundary(self):
        identifier = server.create_job("restore", True, True, 60)
        server.record(identifier, state="submitting")
        calls = []

        class Fake:
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def status(self):
                return {"ready": True, "options_available": True, "busy": False}
            def recover_prepared(self, prompt):
                calls.append("recover")
                return True
            def submit(self, prompt, deep_think, smart_search, before_send):
                calls.append("submit")
                before_send("/a/chat/s/old")
            def read(self):
                return {"identity": "/a/chat/s/new", "prompt": "restore", "answer": "done",
                        "complete": True, "busy": False, "error": None, "links": []}

        with patch.object(server, "connect_app", return_value=Fake()):
            server.advance()
            self.assertEqual(server.read_job(identifier)["state"], "running")
            server.advance()
        self.assertEqual(calls, ["recover", "submit"])
        self.assertEqual(server.read_job(identifier)["state"], "completed")
        uncertain = server.create_job("different", True, True, 60)
        server.record(uncertain, state="sending")
        calls.clear()
        with patch.object(server, "connect_app", return_value=Fake()):
            server.advance()
        self.assertEqual(calls, [])
        self.assertEqual(server.read_job(uncertain)["state"], "sending")

    def test_provider_error_final(self):
        identifier = server.create_job("test", True, True, 60)
        server.record(identifier, state="running", identity="/a/chat/s/test")
        class Fake:
            def read(self):
                return {"identity": "/a/chat/s/test", "prompt": "test", "answer": "",
                        "complete": False, "busy": False, "error": "Provider unavailable", "links": []}
        server.poll(Fake(), server.read_job(identifier))
        self.assertEqual(server.read_job(identifier)["state"], "failed")

    @unittest.skipUnless(sys.platform == "win32", "Windows lock test")
    def test_cross_process_lock(self):
        env = {**os.environ, "DEEPSEEK_BRIDGE_ROOT": str(self.root)}
        command = [sys.executable, "-c", "import server;\nwith server.ui_lock() as a: print(a)"]
        with server.ui_lock() as acquired:
            self.assertTrue(acquired)
            result = subprocess.run(command, cwd=PLUGIN, env=env, capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(result.stdout.strip(), "False")
        result = subprocess.run(command, cwd=PLUGIN, env=env, capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(result.stdout.strip(), "True")

    def test_packaging_and_defaults(self):
        manifest = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest["version"], server.VERSION)
        tool = next(t for t in server.tool_schema() if t["name"] == "start_task")
        fields = tool["inputSchema"]["properties"]
        self.assertTrue(fields["deep_think"]["default"])
        self.assertTrue(fields["smart_search"]["default"])


if __name__ == "__main__":
    unittest.main()
