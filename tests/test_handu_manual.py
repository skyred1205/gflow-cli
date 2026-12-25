"""Offline regression tests. No Google session or credits needed."""
import ast
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from gflow_cli.api.recaptcha import TokenMinter, discover_site_key, install_manual_check
from gflow_cli.api.transports import resolve_transport_name, transport_choices
from gflow_cli.config import Settings
from gflow_cli.errors import ConfigurationError, RecaptchaError

ROOT = Path(__file__).resolve().parents[1] / "src" / "gflow_cli"


class ManualTests(unittest.IsolatedAsyncioTestCase):
    def test_registry(self):
        names = []
        for path in (ROOT / "mcp").glob("*.py"):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if any(isinstance(d, ast.Call) and ast.unparse(d.func) == "server.tool"
                           for d in node.decorator_list):
                        names.append(node.name)
        self.assertEqual(sorted(names), [
            "gflow_auth_status",
            "gflow_batch_render",
            "gflow_character_create",
            "gflow_character_list",
            "gflow_character_show",
            "gflow_character_voices",
            "gflow_check_media",
            "gflow_decompose_image_layers",
            "gflow_doctor_composer",
            "gflow_download_media",
            "gflow_edit_video",
            "gflow_extend_video",
            "gflow_feedback",
            "gflow_generate_audio",
            "gflow_generate_image",
            "gflow_generate_svg_layers",
            "gflow_generate_video",
            "gflow_get_credits",
            "gflow_image_usage",
            "gflow_instructions_add",
            "gflow_instructions_apply",
            "gflow_instructions_list",
            "gflow_instructions_rm",
            "gflow_instructions_set_enabled",
            "gflow_instructions_toggle_mode",
            "gflow_list_models",
            "gflow_list_projects",
            "gflow_list_tools",
            "gflow_media_restore",
            "gflow_media_trash",
            "gflow_movie_run",
            "gflow_narrate",
            "gflow_reconcile_task",
            "gflow_show_media",
            "gflow_svg_to_pptx",
            "gflow_upscale_image",
            "gflow_upscale_video",
            "gflow_usage_stats",
            "gflow_video_assemble",
            "gflow_video_captions",
            "gflow_video_transcribe",
            "gflow_voice_tts"
        ])

    def test_config(self):
        s = Settings(transport="direct_http", browser_visibility="headless",
                     browser_window_position="-30000,-30000", wire_writes=True,
                     wire_reads=True, browser_engine="patchright")
        self.assertEqual((s.transport, s.browser_visibility, s.browser_window_position),
                         ("ui_automation", "headed", "0,0"))
        self.assertEqual(s.browser_engine.value, "playwright")
        self.assertFalse(s.headless or s.wire_reads or s.wire_writes)

    def test_factory(self):
        self.assertEqual(transport_choices(), ["ui_automation"])
        self.assertEqual(resolve_transport_name(), "ui_automation")
        for option in ("direct_http", "bearer", "evaluate_fetch", "sapisidhash"):
            with self.assertRaises(ConfigurationError):
                resolve_transport_name(option)

    async def test_no_tokens(self):
        page = MagicMock()
        for call in (discover_site_key(page), TokenMinter(page).site_key(),
                     TokenMinter(page).mint("test")):
            with self.assertRaises(RecaptchaError) as error:
                await call
            self.assertFalse(error.exception.retryable)
        self.assertFalse(page.mock_calls)

    async def test_manual_handoff(self):
        page = MagicMock()
        page.add_locator_handler = AsyncMock()
        page.bring_to_front = AsyncMock()
        await install_manual_check(page)
        page.bring_to_front.assert_not_called()
        frame, handler = page.add_locator_handler.await_args.args
        frame.count = AsyncMock(side_effect=[1, 0])
        with patch("asyncio.sleep", new_callable=AsyncMock):
            await handler()
        page.bring_to_front.assert_awaited_once()
        frame.click.assert_not_called()
        page.reload.assert_not_called()
        page.evaluate.assert_not_called()
