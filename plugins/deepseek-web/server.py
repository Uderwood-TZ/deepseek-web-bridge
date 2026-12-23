"""Local MCP queue for the official signed-in DeepSeek web chat."""

import argparse
import contextlib
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
import uuid

from browser import ROOT, STATE, CdpError, clean, connect_app

VERSION = "1.0.0"
DEFAULTS = {"deep_think": True, "smart_search": True}
TERMINAL = {"completed", "failed", "cancelled", "detached"}
ACTIVE = ("submitting", "sending", "running", "submission_unknown", "cancellation_pending")
DRIVER_LOCK = threading.Lock()
TRACK_LOCK = threading.Lock()
TRACKED = set()
DRIVER = None
SHUTDOWN = threading.Event()
CHANGED = threading.Event()


@contextlib.contextmanager
def db():
    STATE.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(STATE / "jobs.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, deep_think INTEGER NOT NULL,
        smart_search INTEGER NOT NULL, output_dir TEXT NOT NULL,
        created REAL NOT NULL, deadline REAL NOT NULL, state TEXT NOT NULL,
        identity TEXT, prior_identity TEXT, selected_think INTEGER, selected_search INTEGER,
        answer TEXT, error TEXT, links TEXT, updated REAL NOT NULL
    )""")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextlib.contextmanager
def ui_lock():
    """Only one process can mutate the dedicated web conversation at a time."""
    import msvcrt
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "ui.lock").open("a+b") as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def record(job_id, **fields):
    fields["updated"] = time.time()
    with db() as conn:
        conn.execute("UPDATE jobs SET " + ", ".join(key + "=?" for key in fields) + " WHERE id=?",
                     (*fields.values(), job_id))
    CHANGED.set()


def read_job(job_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown DeepSeek job.")
    return dict(row)


def public(job):
    def chosen(value):
        return None if value is None else bool(value)
    return {"job_id": job["id"], "bridge_version": VERSION, "state": job["state"],
            "deep_think": bool(job["deep_think"]), "smart_search": bool(job["smart_search"]),
            "selected_deep_think": chosen(job["selected_think"]),
            "selected_smart_search": chosen(job["selected_search"]),
            "output_dir": job["output_dir"], "answer": job["answer"], "error": job["error"],
            "sources": json.loads(job["links"] or "[]")}


def atomic_text(path, value):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(value, encoding="utf-8")
    os.replace(temp, path)


def finish(job_id, state, answer=None, error=None, links=None):
    result_links = json.dumps(links or [], ensure_ascii=False)
    job = read_job(job_id)
    job.update(state=state, answer=answer, error=error, links=result_links)
    destination = Path(job["output_dir"])
    try:
        if answer:
            atomic_text(destination / "answer.md", answer)
        atomic_text(destination / "result.json", json.dumps(public(job), ensure_ascii=False, indent=2))
    except OSError as exc:
        state = "failed"
        error = (error + "; " if error else "") + "Could not save result files: " + str(exc)
    record(job_id, state=state, answer=answer, error=error, links=result_links)


def create_job(prompt, deep_think, smart_search, timeout_seconds):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Provide a nonempty prompt.")
    if type(deep_think) is not bool or type(smart_search) is not bool:
        raise ValueError("deep_think and smart_search must be booleans.")
    if type(timeout_seconds) is not int or not 10 <= timeout_seconds <= 3600:
        raise ValueError("timeout_seconds must be between 10 and 3600.")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("""SELECT id FROM jobs WHERE prompt=? AND deep_think=? AND smart_search=?
            AND state NOT IN ('completed','failed','cancelled','detached') ORDER BY created LIMIT 1""",
            (prompt, deep_think, smart_search)).fetchone()
        if existing:
            return existing["id"]
        identifier = "ds-" + uuid.uuid4().hex
        folder = (ROOT / "对话" / identifier).resolve()
        folder.mkdir(parents=True, exist_ok=False)
        now = time.time()
        conn.execute("""INSERT INTO jobs(id,prompt,deep_think,smart_search,output_dir,
            created,deadline,state,updated) VALUES(?,?,?,?,?,?,?,?,?)""",
            (identifier,prompt,deep_think,smart_search,str(folder),now,now+timeout_seconds,"queued",now))
    CHANGED.set()
    return identifier


def next_job():
    with db() as conn:
        placeholders = ",".join("?" for _ in ACTIVE)
        row = conn.execute(f"SELECT * FROM jobs WHERE state IN ({placeholders}) ORDER BY created LIMIT 1", ACTIVE).fetchone()
        if not row:
            row = conn.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
    return dict(row) if row else None


def same_prompt(observed, expected):
    return clean(observed) == clean(expected)


def poll(browser, job):
    view = browser.read()
    identifier = job["id"]
    if job["identity"] and view["identity"] != job["identity"]:
        finish(identifier, "detached", error="The DeepSeek conversation changed; no unrelated answer was assigned.")
        return
    if not same_prompt(view["prompt"], job["prompt"]) or not view["identity"]:
        return
    if job["prior_identity"] and view["identity"] == job["prior_identity"]:
        return
    if not job["identity"]:
        record(identifier, identity=view["identity"])
    if view["error"] and not view["busy"]:
        finish(identifier, "failed", answer=view["answer"] or view["error"], error=view["error"])
    elif view["complete"] and clean(view["answer"]):
        finish(identifier, "completed", answer=view["answer"], links=view["links"])
    elif job["state"] == "cancellation_pending" and not view["busy"]:
        finish(identifier, "cancelled", answer=view["answer"] or None, links=view["links"])
    elif job["state"] != "cancellation_pending":
        record(identifier, state="running", error=None)


def advance():
    with ui_lock() as acquired:
        if not acquired:
            return
        job = next_job()
        if not job:
            return
        identifier = job["id"]
        if time.time() >= job["deadline"]:
            before_send = job["state"] in ("queued", "submitting")
            finish(identifier, "failed" if before_send else "detached",
                   error="Task timed out before submission." if before_send
                   else "Task timed out; a submitted request may continue in DeepSeek.")
            return
        try:
            with connect_app() as browser:
                if job["state"] in ("queued", "submitting"):
                    status = browser.status()
                    if not status["ready"] or not status["options_available"]:
                        raise CdpError("DeepSeek needs login, verification or its regular chat controls.")
                    if status["busy"]:
                        return
                    if job["state"] == "submitting" and not browser.recover_prepared(job["prompt"]):
                        return
                    record(identifier, state="submitting", error=None)
                    def mark_send(prior_identity):
                        record(identifier, state="sending", prior_identity=prior_identity,
                               selected_think=job["deep_think"], selected_search=job["smart_search"])
                    browser.submit(job["prompt"], bool(job["deep_think"]), bool(job["smart_search"]), mark_send)
                    record(identifier, state="running")
                else:
                    poll(browser, job)
        except Exception as exc:
            current = read_job(identifier)
            if current["state"] in ("queued", "submitting"):
                if current["state"] == "submitting":
                    try:
                        with connect_app() as browser:
                            browser.recover_prepared(current["prompt"])
                    except Exception:
                        pass
                finish(identifier, "failed", error=str(exc))
            else:
                record(identifier, state="submission_unknown" if current["state"] == "sending" else current["state"],
                       error=str(exc))


def drive():
    while not SHUTDOWN.is_set():
        try:
            with TRACK_LOCK:
                TRACKED.difference_update(identifier for identifier in tuple(TRACKED)
                                          if read_job(identifier)["state"] in TERMINAL)
                if not TRACKED:
                    return
            if next_job():
                advance()
            SHUTDOWN.wait(2)
        except (OSError, sqlite3.Error):
            SHUTDOWN.wait(2)


def ensure_driver(job_id):
    global DRIVER
    with TRACK_LOCK:
        TRACKED.add(job_id)
    with DRIVER_LOCK:
        if DRIVER is None or not DRIVER.is_alive():
            DRIVER = threading.Thread(target=drive, daemon=True, name="deepseek-queue")
            DRIVER.start()


def start_task(prompt, deep_think=True, smart_search=True, timeout_seconds=900):
    identifier = create_job(prompt, deep_think, smart_search, timeout_seconds)
    ensure_driver(identifier)
    return public(read_job(identifier))


def get_task(job_id, wait_seconds=0):
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= 45:
        raise ValueError("wait_seconds must be between 0 and 45.")
    job = read_job(job_id)
    if job["state"] in TERMINAL:
        return public(job)
    ensure_driver(job_id)
    deadline = time.monotonic() + wait_seconds
    while job["state"] not in TERMINAL and time.monotonic() < deadline and not SHUTDOWN.is_set():
        CHANGED.wait(min(1, max(0, deadline - time.monotonic())))
        CHANGED.clear()
        job = read_job(job_id)
    return public(job)


def ask(**args):
    result = start_task(**args)
    return get_task(result["job_id"], wait_seconds=45)


def cancel_task(job_id):
    with ui_lock() as acquired:
        if not acquired:
            raise CdpError("Another bridge action is active. Retry cancellation.")
        job = read_job(job_id)
        if job["state"] in TERMINAL:
            return public(job)
        if job["state"] == "queued":
            finish(job_id, "cancelled")
            return public(read_job(job_id))
        with connect_app() as browser:
            view = browser.read()
            if not same_prompt(view["prompt"], job["prompt"]) or (
                    job["identity"] and view["identity"] != job["identity"]):
                raise CdpError("Cannot verify the active conversation for cancellation.")
            if not browser.stop():
                raise CdpError("No verified stop control is available for this conversation.")
            record(job_id, state="cancellation_pending")
    ensure_driver(job_id)
    return public(read_job(job_id))


def status():
    result = {"bridge_version": VERSION, "defaults": DEFAULTS, "output_root": str(ROOT / "对话")}
    with ui_lock() as acquired:
        if not acquired:
            result["status"] = "busy"
            return result
        try:
            with connect_app() as browser:
                current = browser.status()
                result.update(current, status="ready" if current["ready"] else "needs_login",
                              isolated=True)
        except Exception as exc:
            result.update(status="unavailable", error=str(exc))
    with db() as conn:
        result["queued_tasks"] = conn.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0]
    return result


def tool_schema():
    fields = {
        "prompt": {"type": "string"},
        "deep_think": {"type": "boolean", "default": True},
        "smart_search": {"type": "boolean", "default": True},
        "timeout_seconds": {"type": "integer", "minimum": 10, "maximum": 3600, "default": 900},
    }
    def obj(properties, required=()):
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}
    task = obj(fields, ("prompt",))
    job = {"job_id": {"type": "string"}}
    return [
        {"name": "status", "description": "Check login, isolation and actual DeepSeek option states.", "inputSchema": obj({})},
        {"name": "ask", "description": "Submit a question with deep thinking and smart search enabled by default, then wait up to 45 seconds.", "inputSchema": task},
        {"name": "start_task", "description": "Queue a DeepSeek web question; return its persistent job ID.", "inputSchema": task},
        {"name": "get_task", "description": "Retrieve progress or the verified answer and source links.",
         "inputSchema": obj({**job, "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 45}}, ("job_id",))},
        {"name": "cancel_task", "description": "Cancel this exact queued or verified running job.", "inputSchema": obj(job, ("job_id",))},
    ]


OUTPUT_LOCK = threading.Lock()


def reply(message):
    method = message.get("method")
    params = message.get("params", {})
    result = {"jsonrpc": "2.0", "id": message["id"]}
    try:
        if method == "initialize":
            answer = {"protocolVersion": params.get("protocolVersion", "2024-11-05"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "deepseek-web", "version": VERSION}}
        elif method == "ping":
            answer = {}
        elif method == "tools/list":
            answer = {"tools": tool_schema()}
        elif method == "tools/call":
            functions = {"status": status, "ask": ask, "start_task": start_task,
                         "get_task": get_task, "cancel_task": cancel_task}
            try:
                value = functions[params["name"]](**params.get("arguments", {}))
                answer = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
            except Exception as exc:
                answer = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        else:
            raise ValueError("Unsupported MCP method.")
        result["result"] = answer
    except Exception as exc:
        result["error"] = {"code": -32603, "message": str(exc)}
    with OUTPUT_LOCK:
        print(json.dumps(result, ensure_ascii=True), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.parse_args()
    workers = ThreadPoolExecutor(max_workers=8)
    try:
        for line in sys.stdin:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict) or "id" not in message:
                continue
            if message.get("method") == "tools/call":
                workers.submit(reply, message)
            else:
                reply(message)
    finally:
        SHUTDOWN.set()
        CHANGED.set()
        workers.shutdown(wait=True, cancel_futures=True)
        if DRIVER and DRIVER.is_alive():
            DRIVER.join(timeout=12)


if __name__ == "__main__":
    main()
