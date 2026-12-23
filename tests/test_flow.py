"""Offline integration tests. Route all traffic to a local HTML fixture."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from playwright.async_api import async_playwright

from flow_ui import VisibleFlow, Halt, project_id, file_ext
from handu import Jobs

PAGE = """<!doctype html><meta charset=utf-8>
<button class=settings-trigger-button onclick="menu.hidden=false">Settings</button>
<div class=cdk-overlay-pane id=menu hidden><flow-prompt-box-settings>
<button role=radio aria-checked=false id=image><mat-icon>image</mat-icon></button>
<button role=radio aria-checked=false id=video><mat-icon>videocam</mat-icon></button>
<button role=radio aria-checked=false id=one>x1</button>
</flow-prompt-box-settings></div>
<div contenteditable=true style="min-height:20px"></div>
<button id=submit><mat-icon>arrow_forward</mat-icon></button>
<div data-media-id=old>old</div><div id=results></div><div id=notice></div>
<button hidden id=save><mat-icon>download</mat-icon></button>
<a id=orig hidden role=menuitem download="bad.exe">Original</a>
<script>
let hits=0;
onkeydown=e=>{if(e.key==='Escape')menu.hidden=true};
document.querySelectorAll('[role=radio]').forEach(b=>b.onclick=()=>b.setAttribute('aria-checked','true'));
function result(){
  results.innerHTML='<button data-media-id="new" onclick="save.hidden=false">result</button>';
}
submit.onclick=()=>{hits++; result()};
save.onclick=()=>{orig.hidden=false;orig.href='data:application/octet-stream;base64,'+
  (video.getAttribute('aria-checked')==='true'?'AAAAIGZ0eXBpc29t':'iVBORw0KGgo=')};
</script>"""


@unittest.skipUnless(os.environ.get("HANDU_TEST_BROWSER") == "1", "opt-in offline Chrome fixture")
class Fixture(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        pw = await async_playwright().start()
        self.addAsyncCleanup(pw.stop)
        browser = await pw.chromium.launch(channel="chrome", headless=True)
        self.addAsyncCleanup(browser.close)
        p = self.p = await browser.new_page()
        await p.route("**/*", lambda r: r.fulfill(content_type="text/html", body=PAGE))
        await p.goto("https://flow.google.com/project/test")
        self.states = []
        self.ui = VisibleFlow(p, "test", self.states.append, Path(self.tmp.name), 7, 0.05)

    async def test_image(self):
        path = await self.ui.generate("image", "cây xanh")
        self.assertTrue(path.endswith(".png"))
        self.assertEqual(await self.p.evaluate("hits"), 1)
        self.assertNotIn("WAITING_FOR_USER", self.states)

    async def test_video(self):
        path = await self.ui.generate("video", "forest")
        self.assertTrue(path.endswith(".mp4"))
        self.assertEqual(await self.p.evaluate("one.getAttribute('aria-checked')"), "true")

    async def pause(self, after):
        if after:
            await self.p.evaluate("""() => {submit.onclick=()=>{hits++;notice.innerText='Verify you are human'}}""")
        else:
            await self.p.evaluate("notice.innerText='Xác minh bạn là con người'")
        task = asyncio.create_task(self.ui.generate("image", "hello"))
        async with asyncio.timeout(5):
            while "WAITING_FOR_USER" not in self.states:
                await asyncio.sleep(.05)
        self.assertEqual(await self.p.evaluate("hits"), int(after))
        await self.p.evaluate("notice.innerText=''")
        if after:
            await self.p.evaluate("result()")
        await task
        self.assertEqual(await self.p.evaluate("hits"), 1)

    async def test_wait_before(self):
        await self.pause(False)

    async def test_wait_after(self):
        await self.pause(True)

    async def test_refused(self):
        await self.p.evaluate("""() => {submit.onclick=()=>{hits++;notice.innerText='Unusual activity'}}""")
        with self.assertRaisesRegex(Halt, "FLOW_REFUSED"):
            await self.ui.generate("image", "hello")
        self.assertEqual(await self.p.evaluate("hits"), 1)

    async def test_ambiguous(self):
        await self.p.evaluate("""() => {submit.onclick=()=>{hits++;result();results.innerHTML+='<div data-media-id="x">x</div>'}}""")
        with self.assertRaisesRegex(Halt, "MULTIPLE_RESULTS"):
            await self.ui.generate("image", "hello")

    async def test_timeout(self):
        await self.p.evaluate("notice.innerText='Verify your identity'")
        self.ui.deadline -= 6.5
        with self.assertRaisesRegex(Halt, "TIMEOUT"):
            await self.ui.generate("image", "hello")
        self.assertEqual(await self.p.evaluate("hits"), 0)

    async def test_draft(self):
        await self.p.locator("[contenteditable]").fill("old draft")
        with self.assertRaisesRegex(Halt, "DRAFT_PRESENT"):
            await self.ui.generate("image", "hello")
        self.assertEqual(await self.p.evaluate("hits"), 0)


class Ledger(unittest.IsolatedAsyncioTestCase):
    async def test_replay(self):
        calls = []

        async def fake(kind, prompt, report):
            report("SUBMIT_ATTEMPTED")
            calls.append(prompt)
            raise Halt("CHECK_PROJECT")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "jobs.sqlite"
            j = Jobs(path, fake)
            j.start("a", "image", "p")
            self.assertEqual(j.start("a", "image", "p")["state"], "STARTING")
            self.assertEqual(j.start("b", "image", "p")["state"], "BUSY")
            await j.task
            j.db.close()
            j = Jobs(path, fake)
            self.assertEqual(j.start("a", "image", "p")["attempted"], 1)
            self.assertEqual(j.start("a", "image", "p")["state"], "STOPPED")
            self.assertEqual(j.start("a", "image", "z")["state"], "JOB_ID_CONFLICT")
            self.assertEqual(calls, ["p"])
            j.db.close()

    async def test_forbidden_origin(self):
        for url in ("http://flow.google.com/project/a","https://flow.google.com.evil.org/project/a",
                    "https://flow.google.com/project/../", "https://other.test/project/a"):
            with self.assertRaises(Halt):
                project_id(url)

    async def test_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "media.mp4"
            path.write_bytes(b"<html>fake</html>")
            with self.assertRaises(Halt):
                file_ext(path, "video")
