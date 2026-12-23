"""Small, visible-browser-only Flow adapter. UI anchors adapted from ffroliva/gflow-cli."""
import asyncio
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error, async_playwright

HOME = Path.home() / ".handu-flow-ui"
ORIGIN = "https://flow.google.com"
PANE = ".cdk-overlay-pane flow-prompt-box-settings:visible"
EDITOR = "[contenteditable=true]:visible"
SUBMIT = "button:has(.google-symbols:text-is('arrow_forward'), mat-icon:text-is('arrow_forward')):visible"
DOWNLOAD = "button:has(.google-symbols:text-is('download'), mat-icon:text-is('download')):visible"
VERIFY = re.compile(
    r"verify (?:that )?you(?:'re| are|’re) (?:a )?human|verify (?:it.s you|your identity)|"
    r"complete (?:the )?(?:security check|captcha)|i.m not a robot|"
    r"xác minh (?:bạn|danh tính)|tôi không phải là người máy", re.I)
DENIED = re.compile(
    r"unusual (?:activity|traffic)|access denied|request (?:was )?(?:blocked|denied|rejected)|"
    r"too many requests|generation failed|failed to generate|couldn.t generate|"
    r"violates? (?:our )?polic|insufficient credits|something went wrong|"
    r"hoạt động bất thường|lưu lượng truy cập bất thường|bị từ chối|quá nhiều yêu cầu|"
    r"không thể tạo|không đủ tín dụng|đã xảy ra lỗi", re.I)
CHALLENGE = ('iframe[src*="/recaptcha/"][src*="bframe"]:visible,'
             'iframe[title*="challenge" i]:visible, iframe[title="reCAPTCHA"]:visible,'
             'app-onboarding-dialog:visible')
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


class Halt(Exception):
    """A public reason code. Never include prompt, URLs, page text or cookies."""


def project_id(url):
    u = urlsplit(url)
    match = re.fullmatch(r"/project/([A-Za-z0-9_-]{1,128})/?", u.path)
    if u.scheme == "https" and u.netloc == "flow.google.com" and match:
        return match[1]
    raise Halt("OPEN_PROJECT_REQUIRED")


async def launch(pw):
    return await pw.chromium.launch_persistent_context(
        str(HOME / "chrome"), channel="chrome", headless=False, accept_downloads=True,
        viewport={"width": 1440, "height": 960})


async def setup():
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    async with async_playwright() as pw:
        ctx = await launch(pw)
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(ORIGIN, wait_until="domcontentloaded")
            await asyncio.to_thread(input, "Đăng nhập, mở một dự án Flow riêng, tắt Agent, "
                                    "chọn model, rồi nhấn Enter trong cửa sổ này. ")
            projects = [p for p in ctx.pages if p.url.startswith(ORIGIN + "/project/")]
            if len(projects) != 1:
                raise Halt("OPEN_EXACTLY_ONE_PROJECT")
            page = projects[0]
            pid = project_id(page.url)
            await page.locator(".settings-trigger-button:visible").wait_for(timeout=8000)
            (HOME / "project").write_text(pid, encoding="ascii")
            print("Đã lưu dự án. Chưa gửi yêu cầu tạo nội dung.")
        finally:
            await ctx.close()


def file_ext(path, kind):
    with path.open("rb") as f:
        b = f.read(32)
    if kind == "video":
        if b[4:8] == b"ftyp" and b[8:12] in (b"isom", b"mp41", b"mp42", b"avc1", b"iso6"):
            return ".mp4"
        if b.startswith(bytes.fromhex("1a45dfa3")):
            return ".webm"
    else:
        if b.startswith(bytes.fromhex("89504e470d0a1a0a")):
            return ".png"
        if b.startswith(bytes.fromhex("ffd8ff")):
            return ".jpg"
        if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            return ".webp"
    raise Halt("UNEXPECTED_DOWNLOAD")


class VisibleFlow:
    def __init__(self, page, pid, report, output, timeout=900, interval=1):
        self.page, self.pid, self.report, self.output = page, pid, report, output
        self.deadline = time.monotonic() + timeout
        self.interval = interval
        self.sent = False
        self.phase = "PREPARING"

    async def guard(self, detail=False):
        """Only observe verification. Never touch a challenge, reload or change sessions."""
        waiting = False
        while time.monotonic() < self.deadline:
            u = urlsplit(self.page.url)
            if u.scheme != "https" or u.netloc not in {"flow.google.com", "accounts.google.com"}:
                raise Halt("UNEXPECTED_PAGE")
            body = await self.page.locator("body").inner_text(timeout=4000)
            if DENIED.search(body):
                raise Halt("FLOW_REFUSED_OR_FAILED")
            challenge = u.netloc == "accounts.google.com" or VERIFY.search(body)
            if not challenge:
                for frame in await self.page.locator(CHALLENGE).all():
                    box = await frame.bounding_box()
                    if box and box["width"] >= 140 and box["height"] >= 45 and (
                            min(box["x"] + box["width"], 1440) - max(0, box["x"]) >= 130
                            and min(box["y"] + box["height"], 960) - max(0, box["y"]) >= 40):
                        challenge = True
                        break
            if challenge:
                if not waiting:
                    self.report("WAITING_FOR_USER")
                    await self.page.bring_to_front()
                    waiting = True
                await asyncio.sleep(self.interval)
                continue
            if waiting:
                waiting = False
                await asyncio.sleep(self.interval)
                continue
            root = "/project/" + self.pid
            if u.path.rstrip("/") != root and not (detail and u.path.startswith(root + "/")):
                raise Halt("PROJECT_CHANGED")
            self.report(self.phase)
            return
        raise Halt("TIMEOUT_CHECK_PROJECT")

    async def ready(self, target, detail=False, seconds=15):
        remaining = seconds
        while remaining > 0:
            await self.guard(detail)
            count = await target.count()
            if count > 1:
                raise Halt("AMBIGUOUS_CONTROL")
            if count and await target.is_visible() and await target.is_enabled():
                return target
            await asyncio.sleep(self.interval)
            remaining -= self.interval
        raise Halt("UI_NOT_READY")

    async def click(self, target, detail=False):
        await self.ready(target, detail)
        await target.click(timeout=4000)

    async def select(self, radio):
        await self.ready(radio)
        if await radio.get_attribute("aria-checked") != "true":
            await self.click(radio)
        for _ in range(12):
            await self.guard()
            if await radio.get_attribute("aria-checked", timeout=1500) == "true":
                return
            await asyncio.sleep(0.2)
        raise Halt("SETTING_NOT_CONFIRMED")

    async def tiles(self):
        ids = await self.page.locator("[data-media-id]").evaluate_all(
            "els => els.map(e => e.getAttribute('data-media-id')).filter(Boolean)")
        return set(ids)

    async def generate(self, kind, prompt):
        p = self.page
        await self.click(p.locator(".settings-trigger-button:visible"))
        pane = p.locator(PANE)
        icon = "image" if kind == "image" else "videocam"
        mode = pane.locator(f"[role=radio]:visible:has(:is(mat-icon,.google-symbols):text-is('{icon}'))")
        count = pane.locator("[role=radio]:visible").filter(
            has_text=re.compile(r"^\s*(?:[x×]\s*1|1\s*[x×]?)\s*$", re.I))
        await self.select(mode)
        await self.select(count)
        if await mode.get_attribute("aria-checked") != "true":
            raise Halt("MODE_CHANGED")
        await self.guard()
        await p.keyboard.press("Escape")
        await pane.wait_for(state="hidden", timeout=4000)
        editor = await self.ready(p.locator(EDITOR))
        if (await editor.inner_text()).strip():
            raise Halt("DRAFT_PRESENT")
        await self.click(editor)
        await self.guard()
        if not await editor.evaluate("e => e === document.activeElement"):
            raise Halt("EDITOR_FOCUS_LOST")
        await p.keyboard.insert_text(prompt)
        button = await self.ready(p.locator(SUBMIT))
        old = await self.tiles()
        await asyncio.sleep(self.interval)
        await self.guard()
        if old != await self.tiles():
            raise Halt("PROJECT_BUSY")
        if (await editor.inner_text()).split() != prompt.split():
            raise Halt("PROMPT_CHANGED")
        if self.sent:
            raise Halt("DUPLICATE_SUBMIT")
        self.sent = True
        self.phase = "SUBMIT_ATTEMPTED"
        self.report(self.phase)  # durable before the sole potentially billable click
        await button.click(timeout=4000)
        self.phase = "WAITING_FOR_RESULT"
        while True:
            await self.guard()
            new = (await self.tiles()) - old
            if len(new) > 1:
                raise Halt("MULTIPLE_RESULTS")
            if new:
                mid = next(iter(new))
                if not ID.fullmatch(mid):
                    raise Halt("UNKNOWN_MEDIA_ID")
                target = p.locator(f'[data-media-id="{mid}"]:visible').first
                if await target.count():
                    await asyncio.sleep(self.interval)
                    await self.guard()
                    if (await self.tiles()) - old != new:
                        raise Halt("RESULT_CHANGED")
                    return await self.download(target, kind)
            await asyncio.sleep(self.interval)

    async def download(self, tile, kind):
        p = self.page
        self.phase = "DOWNLOADING"
        await self.click(tile)
        downloads = asyncio.Queue()
        listener = downloads.put_nowait
        p.on("download", listener)
        try:
            download = p.locator(DOWNLOAD)
            await self.ready(download, detail=True, seconds=600)
            await download.click(timeout=4000)
            choice = p.locator('[role=menuitem]:visible').filter(
                has_text=re.compile(r"original|bản gốc|kích thước gốc|nguyên bản|"
                                    + (r"\b720p\b" if kind == "video" else r"\b1k\b"), re.I))
            picked = False
            for _ in range(60):
                await self.guard(detail=True)
                if not downloads.empty():
                    break
                if not picked and await choice.count():
                    label = await choice.inner_text() if await choice.count() == 1 else ""
                    if not label or re.search(r"credit|tín dụng|upscale|nâng cấp|[248]k|1080p", label, re.I):
                        raise Halt("CHECK_DOWNLOAD_MENU")
                    await self.click(choice, detail=True)
                    picked = True
                await asyncio.sleep(self.interval)
            if downloads.empty():
                raise Halt("DOWNLOAD_MANUALLY")
            dl = downloads.get_nowait()
            self.output.mkdir(parents=True, exist_ok=True)
            temp = self.output / (uuid.uuid4().hex + ".part")
            try:
                await asyncio.wait_for(dl.save_as(temp), timeout=120)
                final = temp.with_suffix(file_ext(temp, kind))
                temp.rename(final)
                return str(final)
            finally:
                temp.unlink(missing_ok=True)
        finally:
            p.remove_listener("download", listener)


async def run_visible(kind, prompt, report):
    config = HOME / "project"
    if not config.exists():
        raise Halt("RUN_SETUP_FIRST")
    pid = config.read_text(encoding="ascii").strip()
    if not ID.fullmatch(pid):
        raise Halt("BAD_PROJECT")
    async with async_playwright() as pw:
        ctx = await launch(pw)
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            page.set_default_timeout(5000)
            await page.goto(f"{ORIGIN}/project/{pid}", wait_until="domcontentloaded", timeout=60000)
            ui = VisibleFlow(page, pid, report, HOME / "outputs")
            try:
                return await ui.generate(kind, prompt)
            except Error as exc:
                raise Halt("CHECK_PROJECT" if ui.sent else "CHECK_BROWSER") from exc
        finally:
            await ctx.close()
