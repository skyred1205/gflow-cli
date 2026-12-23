"""Local stdio MCP for HANDU Flow UI. No HTTP server or upstream runtime."""
import argparse
import asyncio
import hashlib
import json
import re
import sqlite3
from typing import Literal, Any

from mcp.server.fastmcp import FastMCP

from flow_ui import HOME, Halt, run_visible, setup

server = FastMCP("HANDU Flow UI", instructions=(
    "Use only on user request. A generation can cost credits. Use a unique job_id per "
    "approved generation and keep it on retries. Poll flow_status. On WAITING_FOR_USER "
    "ask the user to verify in Chrome. On STOPPED inspect Flow, never resubmit automatically."))


class Jobs:
    def __init__(self, path, runner=run_visible):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY, fingerprint TEXT, state TEXT, attempted INTEGER,
            reason TEXT, output TEXT)""")
        self.runner = runner
        self.task = None
        self.current = None

    def status(self, job_id):
        row = self.db.execute(
            "SELECT job_id,state,attempted,reason,output FROM jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        if row is None:
            return {"state": "UNKNOWN_JOB"}
        result = dict(row)
        if result["state"] not in ("DONE", "STOPPED") and job_id != self.current:
            result.update(state="CHECK_PROJECT", reason="OTHER_SESSION_OR_INTERRUPTED")
        if result["state"] == "WAITING_FOR_USER":
            result["action"] = "Anh xác minh trực tiếp trong Chrome. Giữ cửa sổ mở, đừng bấm tạo lại."
        return result

    def start(self, job_id, kind, prompt):
        if (not re.fullmatch("[A-Za-z0-9_-]{1,80}", job_id) or kind not in ("image", "video")
                or not prompt.strip() or len(prompt) > 6000 or "\x00" in prompt):
            return {"state": "INVALID_INPUT"}
        key = hashlib.sha256((kind + "\0" + prompt).encode()).hexdigest()
        row = self.db.execute("SELECT fingerprint FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row:
            return self.status(job_id) if row[0] == key else {"state": "JOB_ID_CONFLICT"}
        if self.task and not self.task.done():
            return {"state": "BUSY", "job_id": self.current}
        try:
            self.db.execute("INSERT INTO jobs VALUES (?,?, 'STARTING',0,NULL,NULL)", (job_id, key))
        except sqlite3.IntegrityError:
            return {"state": "CHECK_PROJECT"}
        self.current = job_id
        self.task = asyncio.create_task(self.run(job_id, kind, prompt))
        return self.status(job_id)

    async def run(self, job_id, kind, prompt):
        previous = None

        def report(state, reason=None, output=None):
            nonlocal previous
            if state == previous:
                return
            self.db.execute("""UPDATE jobs SET state=?, reason=?, output=?,
                attempted=max(attempted, ?) WHERE job_id=?""",
                (state, reason, output, int(state == "SUBMIT_ATTEMPTED"), job_id))
            previous = state

        try:
            path = await self.runner(kind, prompt, report)
            report("DONE", output=path)
        except Halt as exc:
            report("STOPPED", reason=str(exc))
        except asyncio.CancelledError:
            report("STOPPED", reason="INTERRUPTED_CHECK_PROJECT")
            raise
        except Exception:
            report("STOPPED", reason="BROWSER_OR_STORAGE_ERROR")
        finally:
            self.current = None


_registry = None


def jobs():
    global _registry
    if _registry is None:
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        _registry = Jobs(HOME / "jobs.sqlite")
    return _registry


@server.tool()
async def flow_generate(job_id: str, kind: Literal["image", "video"], prompt: str) -> dict[str, Any]:
    """Submit at most once per job_id. May spend credits. Uses visible Chrome, selected
    Flow model and x1. User handles Google sign-in and verification. Poll flow_status."""
    return jobs().start(job_id, kind, prompt)


@server.tool()
async def flow_status(job_id: str) -> dict[str, Any]:
    """Read local state. WAITING_FOR_USER means notify user and poll again. No retries."""
    return jobs().status(job_id)


@server.tool()
async def flow_cancel(job_id: str) -> dict[str, Any]:
    """Stop watching locally. This cannot cancel a generation already sent to Google."""
    j = jobs()
    if j.current == job_id and j.task:
        j.task.cancel()
        try:
            await j.task
        except asyncio.CancelledError:
            j.db.execute("UPDATE jobs SET state='STOPPED',reason='CANCELLED' WHERE job_id=?", (job_id,))
            j.current = None
    return j.status(job_id)


async def cli(args):
    if args.command == "setup":
        await setup()
        return
    if args.command == "status":
        print(json.dumps(jobs().status(args.job_id), ensure_ascii=False))
        return
    result = jobs().start(args.job_id, args.kind, args.prompt)
    while True:
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if result["state"] == "DONE":
            return
        if result["state"] not in ("STARTING", "PREPARING", "SUBMIT_ATTEMPTED",
                                    "WAITING_FOR_RESULT", "WAITING_FOR_USER", "DOWNLOADING"):
            raise SystemExit(1)
        await asyncio.sleep(2)
        result = jobs().status(args.job_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("setup")
    sub.add_parser("status").add_argument("job_id")
    gen = sub.add_parser("generate")
    gen.add_argument("job_id")
    gen.add_argument("kind", choices=["image", "video"])
    gen.add_argument("prompt")
    args = parser.parse_args()
    if args.command == "serve":
        server.run(transport="stdio")
    else:
        try:
            asyncio.run(cli(args))
        except Halt as error:
            raise SystemExit(str(error)) from None
