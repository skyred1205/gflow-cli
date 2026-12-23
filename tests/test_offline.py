"""In-memory UI contract tests plus a real stdio MCP handshake. No Google traffic."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from flow_ui import VisibleFlow, Halt, EDITOR, SUBMIT, CHALLENGE, DOWNLOAD

ROOT = Path(__file__).resolve().parents[1]


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT/"handu.py"),"serve"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual({t.name for t in tools.tools}, {"flow_generate","flow_status","flow_cancel"})
                resp = await session.call_tool("flow_status", {"job_id":"handu_offline_smoke_0"})
                self.assertFalse(resp.isError)
                self.assertIsNotNone(resp.structuredContent)


class SimulatedFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.states = []
        self.page = page = MagicMock()
        page.url = "https://flow.google.com/project/demo"
        page.bring_to_front = AsyncMock()
        page.keyboard.press = AsyncMock()
        page.keyboard.insert_text = AsyncMock()
        self.controls = {}
        self.notice = ""
        self.media = ["previous"]
        self.draft = ""
        self.sent = 0
        self.action = "ok"
        self.kind = "image"

        def control(selector):
            if selector in self.controls:
                return self.controls[selector]
            node = MagicMock()
            self.controls[selector] = node
            node.count = AsyncMock(return_value=1)
            node.is_visible = node.is_enabled = AsyncMock(return_value=True)
            node.get_attribute = AsyncMock(return_value="true")
            node.evaluate = AsyncMock(return_value=True)
            node.wait_for = AsyncMock()
            node.click = AsyncMock()
            node.locator.side_effect = control
            node.filter.return_value = node.first = node
            if selector == "body":
                node.inner_text = AsyncMock(side_effect=lambda **kwargs: self.notice)
            if selector == CHALLENGE:
                node.all = AsyncMock(return_value=[])
            if selector == EDITOR:
                node.inner_text = AsyncMock(side_effect=lambda: self.draft)
            if selector == "[data-media-id]":
                node.evaluate_all = AsyncMock(side_effect=lambda _: list(self.media))
            if selector == SUBMIT:
                node.click.side_effect = submit
            if selector == DOWNLOAD:
                node.click.side_effect = save
            return node

        async def submit(**kwargs):
            self.sent += 1
            if self.action == "refused":
                self.notice = "Unusual activity"
            elif self.action == "pause":
                self.notice = "Verify you are human"
            elif self.action == "ambiguous":
                self.media += ["a","b"]
            elif self.action == "lost":
                return
            else:
                self.media.append("ok")

        async def save(**kwargs):
            file = MagicMock()
            data = b"\0\0\0\x20ftypisom" if self.kind == "video" else bytes.fromhex("89504e470d0a1a0a")
            file.save_as = AsyncMock(side_effect=lambda path: path.write_bytes(data))
            page.on.call_args.args[1](file)

        def fill(text):
            self.draft = text
        page.locator.side_effect = control
        page.keyboard.insert_text.side_effect = fill
        self.ui = VisibleFlow(page, "demo", self.states.append, Path(self.tmp.name), 3, .01)

    async def test_image(self):
        self.assertTrue((await self.ui.generate("image","hi")).endswith(".png"))
        self.assertEqual(self.sent, 1)

    async def test_video(self):
        self.kind = "video"
        self.assertTrue((await self.ui.generate("video","hi")).endswith(".mp4"))
        self.assertEqual(self.sent, 1)

    async def verify(self, after):
        if after:
            self.action = "pause"
        else:
            self.notice = "Xác minh bạn là con người"
        job = asyncio.create_task(self.ui.generate("image","hello"))
        async with asyncio.timeout(2):
            while "WAITING_FOR_USER" not in self.states:
                await asyncio.sleep(.01)
        self.assertEqual(self.sent,int(after))
        self.notice = ""
        if after:
            self.media.append("ok")
        await job
        self.assertEqual(self.sent, 1)

    async def test_pre_verify(self):
        await self.verify(False)

    async def test_post_verify(self):
        await self.verify(True)

    async def test_refusal(self):
        self.action = "refused"
        with self.assertRaisesRegex(Halt,"FLOW_REFUSED"):
            await self.ui.generate("image","hello")
        self.assertEqual(self.sent, 1)

    async def test_ambiguous_results(self):
        self.action = "ambiguous"
        with self.assertRaisesRegex(Halt,"MULTIPLE_RESULTS"):
            await self.ui.generate("image","hello")
        self.assertEqual(self.sent, 1)

    async def test_no_receipt(self):
        self.action = "lost"
        self.ui.deadline -= 2.5
        with self.assertRaisesRegex(Halt,"TIMEOUT"):
            await self.ui.generate("image","hello")
        self.assertEqual(self.sent, 1)

    async def test_draft_protected(self):
        self.draft = "existing"
        with self.assertRaisesRegex(Halt,"DRAFT_PRESENT"):
            await self.ui.generate("image","hello")
        self.assertEqual(self.sent, 0)

    async def test_unexpected_page(self):
        self.page.url = "https://example.org"
        with self.assertRaisesRegex(Halt,"UNEXPECTED_PAGE"):
            await self.ui.generate("image","hello")
        self.assertEqual(self.sent, 0)
