"""Offline regression tests for mixed batches and legacy I2V checkpoints."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from pydantic import TypeAdapter

from gflow_cli.handu_batch import Scene, run_batch
from gflow_cli.handu_r2v import ReferenceScene

parse = TypeAdapter(list[Scene | ReferenceScene]).validate_python


class ReferenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.images = []
        for i in range(8):
            p = self.root / f"{i}.png"
            p.write_bytes(f"fixture {i}".encode())
            self.images.append(str(p))
        self.first = dict(id="a", initial_frame=self.images[0], end_frame=self.images[1],
                          prompt="first", max_credits=10)
        self.ref = dict(id="b", mode="r2v", prompt="second", max_credits=15,
                        reference_images=self.images[1:4], model="veo_3_1_fast")
        self.other = dict(id="c", prompt="third", max_credits=12,
                          reference_images=self.images[4:6], model="omni_1_2_flash", duration=5)
        self.render = AsyncMock(side_effect=self.deliver)
        self.db = self.root / "jobs.db"

    async def deliver(self, **kw):
        path = self.root / (kw["prompt"] + ".mp4")
        path.write_bytes(b"clip")
        return dict(status="completed", files=[str(path)])

    async def run_plan(self, *rows, **opts):
        return await run_batch(db=self.db, run_id="sample", profile="local", project="test",
                               scenes=parse(list(rows)), render=self.render, validate=AsyncMock(),
                               action=opts.pop("action", "run"), **opts)

    async def test_mixed_order_and_resume(self):
        plan = [self.first, self.ref, self.other, dict(self.first, id="d", prompt="last")]
        preview = await self.run_plan(*plan, action="preview")
        self.assertEqual([r["reference_count"] for r in preview["scenes"]], [0, 3, 2, 0])
        self.assertEqual(preview["credit_cap_sum"], 47)
        self.render.assert_not_awaited()
        self.assertEqual((await self.run_plan(*plan, limit=2))["status"], "paused")
        for _ in range(2):
            self.assertEqual((await self.run_plan(*plan))["status"], "completed")
        calls = [call.kwargs for call in self.render.await_args_list]
        self.assertEqual([c["mode"] for c in calls], ["i2v", "r2v", "r2v", "i2v"])
        for c in (calls[0], calls[3]):
            self.assertNotIn("reference_images", c)
            self.assertEqual(c["initial_frame"], self.images[0])
            self.assertEqual(c["end_frame"], self.images[1])
        for c, scene in zip(calls[1:3], (self.ref, self.other)):
            self.assertNotIn("initial_frame", c)
            self.assertNotIn("end_frame", c)
            self.assertEqual(c["reference_images"], scene["reference_images"])

    async def test_no_blending(self):
        for changes in (dict(initial_frame=self.images[0]), dict(end_frame=self.images[0]),
                        dict(mode="i2v"), dict(reference_images=[]), dict(model=None),
                        dict(reference_images=[self.images[0]] * 2)):
            with self.assertRaises(ValueError):
                await self.run_plan(self.first, self.ref | changes)
        self.render.assert_not_awaited()

    async def test_model_caps(self):
        for changes in (dict(model="veo_3_1_quality"), dict(duration=4),
                        dict(reference_images=self.images[:4]), dict(reference_images=self.images)):
            with self.assertRaises(ValueError):
                await self.run_plan(self.first, self.ref | changes)
        self.render.assert_not_awaited()
        await self.run_plan(self.other | dict(reference_images=self.images[:7]))
        self.assertEqual(self.render.await_args.kwargs["reference_images"], self.images[:7])

    async def test_preflight_every_image(self):
        Path(self.images[5]).unlink()
        with self.assertRaises(ValueError):
            await self.run_plan(self.first, self.ref, self.other)
        self.render.assert_not_awaited()

    async def test_content_and_order_are_part_of_identity(self):
        await self.run_plan(self.first, self.ref, limit=1)
        with self.assertRaises(ValueError):
            await self.run_plan(self.first, self.ref | dict(reference_images=self.images[3:0:-1]))
        Path(self.images[3]).write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            await self.run_plan(self.first, self.ref)
        self.assertEqual(self.render.await_count, 1)

    async def test_legacy_digest(self):
        await self.run_plan(self.first)
        def digest(obj):
            return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()
        args = {k: v for k, v in self.first.items() if k != "id"}
        args["aspect"] = "9:16"
        hashes = {key: hashlib.sha256(Path(args[key]).read_bytes()).hexdigest()
                  for key in ("initial_frame", "end_frame")}
        expected = digest(["test", [digest(["a", args, hashes])]])
        con = sqlite3.connect(self.db)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT plan FROM batches").fetchone()[0], expected)
        await self.run_plan(self.first | dict(mode="i2v"))
        self.render.assert_awaited_once()
