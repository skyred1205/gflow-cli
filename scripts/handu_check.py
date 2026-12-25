"""Check the installed gflow stdio tool list without ever calling a tool."""
import asyncio
import json
import os
import sys
from pathlib import Path

EXPECTED = set("""gflow_auth_status
gflow_batch_render
gflow_character_create
gflow_character_list
gflow_character_show
gflow_character_voices
gflow_check_media
gflow_decompose_image_layers
gflow_doctor_composer
gflow_download_media
gflow_edit_video
gflow_extend_video
gflow_feedback
gflow_generate_audio
gflow_generate_image
gflow_generate_svg_layers
gflow_generate_video
gflow_get_credits
gflow_image_usage
gflow_instructions_add
gflow_instructions_apply
gflow_instructions_list
gflow_instructions_rm
gflow_instructions_set_enabled
gflow_instructions_toggle_mode
gflow_list_models
gflow_list_projects
gflow_list_tools
gflow_media_restore
gflow_media_trash
gflow_movie_run
gflow_narrate
gflow_reconcile_task
gflow_show_media
gflow_svg_to_pptx
gflow_upscale_image
gflow_upscale_video
gflow_usage_stats
gflow_video_assemble
gflow_video_captions
gflow_video_transcribe
gflow_voice_tts""".split())


async def check(command):
    proc = await asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        limit=8 * 1024 * 1024,
    )

    async def send(method, params, seq=None):
        req = dict(jsonrpc="2.0", method=method, params=params)
        if seq is not None:
            req["id"] = seq
        proc.stdin.write(json.dumps(req).encode() + b"\n")
        await proc.stdin.drain()
        if seq is not None:
            while line := await proc.stdout.readline():
                msg = json.loads(line)
                if msg.get("id") == seq:
                    if "error" in msg:
                        raise RuntimeError(f"{method} failed: {msg['error'].get('code')}")
                    return msg["result"]
            raise RuntimeError("MCP server exited early")

    try:
        async with asyncio.timeout(60):
            await send("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                          clientInfo=dict(name="handu-check", version="1")), 1)
            await send("notifications/initialized", {})
            names = []
            params = {}
            for seq in range(2, 102):
                page = await send("tools/list", params, seq)
                names.extend(t["name"] for t in page["tools"])
                if not page.get("nextCursor"):
                    break
                params = {"cursor": page["nextCursor"]}
            else:
                raise RuntimeError("Too many pages")
            if set(names) != EXPECTED or len(names) != len(EXPECTED):
                raise RuntimeError(f"Got {len(names)} tools. Missing {sorted(EXPECTED-set(names))}, "
                                   f"extra {sorted(set(names)-EXPECTED)}")
            print(f"PASS: {len(names)} MCP tools listed. No tools invoked.")
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


if __name__ == "__main__":
    exe = Path(sys.executable).parent / ("gflow.exe" if os.name == "nt" else "gflow")
    asyncio.run(check([str(exe), "mcp", "run"]))
