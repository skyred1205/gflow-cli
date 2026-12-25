"""Offline tests using the real video request and a simulated Flow boundary."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from gflow_cli.handu_batch import Scene, run_batch


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.frames = [self.root / f"{i}.png" for i in range(10)]
        for i, path in enumerate(self.frames):
            path.write_bytes(b"fixture" + bytes([i]))
        self.scenes = [Scene(id=f"s{i}", prompt=f"scene {i}", initial_frame=str(path),
                             duration=4, max_credits=10) for i, path in enumerate(self.frames)]
        self.render = AsyncMock(side_effect=self.deliver)
        self.args = dict(db=self.root / "jobs.db", profile="one", run_id="demo",
                         project="project", scenes=self.scenes, action="run",
                         validate=AsyncMock(), render=self.render)

    async def deliver(self, **kw):
        clip = self.root / (kw["prompt"] + ".mp4")
        clip.write_bytes(b"simulated output")
        return dict(status="completed", files=[str(clip)], task_id=kw["prompt"])

    async def batch(self, **opts):
        return await run_batch(**(self.args | opts))

    async def test_preview(self):
        result = await self.batch(action="preview")
        self.assertEqual(result["credit_cap_sum"], 100)
        self.assertFalse(self.args["db"].exists())
        self.render.assert_not_awaited()

    async def test_ten_frames_and_repeat(self):
        self.scenes[0].end_frame = str(self.frames[1])
        self.scenes[1].model = "omni_1_2_flash"
        self.scenes[1].aspect = "16:9"
        self.scenes[1].resolution = "720p"
        for _ in range(2):
            self.assertEqual((await self.batch())["status"], "completed")
        calls = [c.kwargs for c in self.render.await_args_list]
        self.assertEqual([c["initial_frame"] for c in calls], list(map(str, self.frames)))
        self.assertEqual(calls[0]["end_frame"], str(self.frames[1]))
        self.assertEqual(calls[1]["model"], "omni_1_2_flash")
        self.assertEqual(calls[1]["aspect"], "16:9")
        self.assertTrue(all(c["mode"] == "i2v" and c["count"] == 1 and c["wait"]
                            and c["max_credits"] == 10 for c in calls))

    async def test_all_inputs_first(self):
        with self.assertRaises(ValueError):
            await self.batch(cap=99)
        with self.assertRaises(ValueError):
            await self.batch(scenes=self.scenes * 2)
        self.frames[-1].unlink()
        with self.assertRaises(ValueError):
            await self.batch()
        self.render.assert_not_awaited()

    async def test_invalid_model_and_duration(self):
        for change in ({"duration": 99}, {"model": "unknown"}, {"resolution": "720p"}):
            with self.assertRaises(ValueError):
                await self.batch(scenes=[self.scenes[0].model_copy(update=change)])
        self.render.assert_not_awaited()

    async def test_resume(self):
        self.assertEqual((await self.batch(limit=3))["status"], "paused")
        self.assertEqual(self.render.await_count, 3)
        self.assertEqual((await self.batch())["status"], "completed")
        self.assertEqual(self.render.await_count, 10)

    async def test_changed_frame(self):
        await self.batch(limit=1)
        self.frames[-1].write_bytes(b"changed")
        with self.assertRaises(ValueError):
            await self.batch()
        snapshot = await self.batch(action="status", scenes=[])
        self.assertEqual(snapshot["scenes"][0]["status"], "completed")
        self.assertEqual(self.render.await_count, 1)

    async def test_lost_video(self):
        await self.batch(limit=1)
        (self.root / "scene 0.mp4").unlink()
        self.assertEqual((await self.batch())["missing_output"], "s0")
        self.assertEqual(self.render.await_count, 1)

    async def test_no_rebill(self):
        self.render.side_effect = [dict(status="failed", flow_media_id="made", task_id="id")]
        for action in ("run", "run", "retry_unbilled"):
            self.assertEqual((await self.batch(action=action))["status"], "review")
        self.assertEqual(self.render.await_count, 1)

    async def test_unbilled_only(self):
        self.render.side_effect = [dict(status="failed", error={"charged": "no"})]
        await self.batch()
        self.render.side_effect = self.deliver
        await self.batch()
        self.assertEqual(self.render.await_count, 1)
        self.assertEqual((await self.batch(action="retry_unbilled"))["status"], "completed")

    async def test_concurrent(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow(**kw):
            entered.set()
            await release.wait()
            return await self.deliver(**kw)
        self.render.side_effect = slow
        pending = asyncio.create_task(self.batch(limit=1))
        await asyncio.wait_for(entered.wait(), 5)
        self.assertEqual((await self.batch())["status"], "review")
        release.set()
        await pending
        self.assertEqual(self.render.await_count, 1)

    async def test_cancelled(self):
        self.render.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.batch()
        self.assertEqual((await self.batch())["status"], "review")
        self.assertEqual(self.render.await_count, 1)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_registration_and_dispatch(self):
        """Exercise the adapter without importing the browser or starting an MCP server."""
        import runpy
        import sys
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        from pydantic import validate_call
        import gflow_cli.mcp as namespace

        server = MagicMock()
        server.tool.return_value = lambda fn: fn
        tools = SimpleNamespace(
            _guarded=lambda fn: fn, _bad_param=lambda *args: {"status": "error"},
            _validate_project=lambda _: None, _resolve_and_validate_profile=lambda _: "local",
            gflow_generate_video=AsyncMock(),
        )
        policy = MagicMock(return_value=False)
        modules = {
            "gflow_cli.api.client": SimpleNamespace(validate_image_file=AsyncMock()),
            "gflow_cli.mcp.server": SimpleNamespace(server=server, no_spend_active=policy),
        }
        entry = Path(__file__).resolve().parents[1] / "src/gflow_cli/mcp/handu_batch_tools.py"
        with patch.dict(sys.modules, modules), patch.object(namespace, "tools", tools, create=True):
            endpoint = runpy.run_path(str(entry))["gflow_batch_render"]
        self.assertEqual(server.tool.call_args.kwargs["name"], "gflow_batch_render")
        call = validate_call(endpoint)
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            settings = SimpleNamespace(storage_uri=None, max_credits=10,
                                       resolved_db_path=lambda: base / "flow.db")
            endpoint.__globals__["get_settings"] = lambda: settings
            frame, clip = base / "frame.png", base / "result.mp4"
            frame.write_bytes(b"input")
            clip.write_bytes(b"result")
            tools.gflow_generate_video.return_value = dict(status="completed", files=[str(clip)])
            payload = dict(run_id="sample", project="project", scenes=[
                dict(id="a", prompt="test", initial_frame=str(frame), max_credits=10)])
            self.assertEqual((await call(**payload))["status"], "preview")
            tools.gflow_generate_video.assert_not_awaited()
            self.assertEqual((await call(**payload, action="run"))["status"], "completed")
            history = await call(run_id="sample", project="project", action="status")
            self.assertEqual(history["scenes"][0]["files"], [str(clip)])
            policy.return_value = True
            self.assertEqual((await call(**payload, action="run"))["status"], "error")
            tools.gflow_generate_video.assert_awaited_once()
