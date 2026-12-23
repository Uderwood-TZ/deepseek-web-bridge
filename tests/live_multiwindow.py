"""Opt-in live stress test: four independent Codex app-server processes."""

from concurrent.futures import ThreadPoolExecutor
import json
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path


class RPC:
    def __init__(self, codex):
        self.process = subprocess.Popen(
            [codex, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.messages = queue.Queue()
        self.counter = 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.process.stdout:
            try:
                self.messages.put(json.loads(line))
            except ValueError:
                pass
        self.messages.put(None)

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method, params, timeout=70):
        self.counter += 1
        self.send({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            item = self.messages.get(timeout=max(0.1, deadline - time.monotonic()))
            if item is None:
                raise RuntimeError("Codex app-server exited.")
            if item.get("id") == self.counter:
                if "error" in item:
                    raise RuntimeError(str(item["error"]))
                return item["result"]
        raise TimeoutError(method)

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=10)
        self.process.stdout.close()


def main():
    codex = shutil.which("codex.exe") or shutil.which("codex")
    if not codex:
        raise RuntimeError("Codex CLI not found.")
    suffix = uuid.uuid4().hex[:6].upper()
    names = ("deepseek-web",) * 4
    barrier = threading.Barrier(len(names))

    def run(item):
        index, name = item
        token = f"DS-{suffix}-{index}"
        rpc = None
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        try:
            rpc = RPC(codex)
            rpc.request("initialize", {"clientInfo": {"name": "deepseek-multiwindow-test", "version": "1.0.0"},
                         "capabilities": {"experimentalApi": True}})
            rpc.send({"jsonrpc": "2.0", "method": "initialized"})
            tid = rpc.request("thread/start", {"ephemeral": True, "cwd": folder.name})["thread"]["id"]
            inventory = rpc.request("mcpServerStatus/list", {
                "serverName": name, "threadId": tid, "detail": "toolsAndAuthOnly", "limit": 100,
            })
            assert any(server["name"] == name and "start_task" in server["tools"]
                       for server in inventory["data"])

            def call(tool, args):
                result = rpc.request("mcpServer/tool/call", {
                    "threadId": tid, "server": name, "tool": tool, "arguments": args,
                })
                if result.get("isError"):
                    raise RuntimeError(str(result["content"]))
                return json.loads(result["content"][0]["text"])

            barrier.wait(timeout=60)
            start = time.monotonic()
            job = call("start_task", {"prompt": f"仅回复 {token}。不要调用工具或创建文件。", "timeout_seconds": 240})
            while job["state"] not in ("completed", "failed", "cancelled", "detached"):
                job = call("get_task", {"job_id": job["job_id"], "wait_seconds": 5})
            output = Path(job["output_dir"])
            return {"window": index, "plugin": name, "expected": token, "job_id": job["job_id"],
                    "state": job["state"], "answer": job["answer"], "selected_deep_think": job["selected_deep_think"],
                    "selected_smart_search": job["selected_smart_search"], "output_saved": (output / "answer.md").is_file()
                    and (output / "result.json").is_file(), "elapsed_seconds": round(time.monotonic() - start, 1),
                    "error": job["error"]}
        except Exception as exc:
            return {"window": index, "plugin": name, "state": "probe_error", "error": str(exc)}
        finally:
            if rpc:
                rpc.close()
            folder.cleanup()

    with ThreadPoolExecutor(max_workers=len(names)) as workers:
        results = list(workers.map(run, enumerate(names, 1)))
    print(json.dumps(results, ensure_ascii=False, indent=2))
    assert len({r.get("job_id") for r in results}) == len(names)
    assert None not in [r.get("job_id") for r in results]
    for result in results:
        assert result["state"] == "completed" and result["expected"] in result["answer"]
        assert result["output_saved"]
        assert result["selected_deep_think"] is True and result["selected_smart_search"] is True
    print("All four independent Codex sessions completed with distinct jobs and saved results.")


if __name__ == "__main__":
    main()
