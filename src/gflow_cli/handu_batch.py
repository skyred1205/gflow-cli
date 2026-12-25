"""Independent sequential I2V/R2V queue. The existing video tool owns all Flow I/O."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from gflow_cli.api.video import (
    Aspect, GenerateVideoRequest, I2V_DEFAULT_MODEL, Mode, VideoModel,
    validate_duration_for_model,
)
from gflow_cli.handu_r2v import ReferenceScene, prepare_references
from gflow_cli.mcp.out_file import checked_input


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    prompt: str = Field(min_length=1)
    # Exclude the discriminator to keep pre-R2V I2V fingerprints byte-compatible.
    mode: Literal["i2v"] = Field(default="i2v", exclude=True)
    initial_frame: str = Field(min_length=1)
    end_frame: str | None = Field(default=None, min_length=1)
    model: str | None = Field(default=None, min_length=1)
    aspect: Literal["9:16", "16:9"] = "9:16"
    duration: int | None = Field(default=None, ge=1)
    resolution: Literal["360p", "720p"] | None = None
    max_credits: int = Field(ge=0)


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def _prepare(scene: Scene | ReferenceScene, validate: Callable[[Path], Awaitable[None]]) -> tuple[dict[str, Any], str]:
    if isinstance(scene, ReferenceScene):
        arguments, ordered_hashes = await prepare_references(scene, validate, _file_hash)
        return arguments, _digest([scene.id, scene.mode, arguments, ordered_hashes])
    args = scene.model_dump(exclude={"id"}, exclude_none=True)
    hashes = {}
    for key in ("initial_frame", "end_frame"):
        if key not in args:
            continue
        allowed, refusal = checked_input(args[key])
        if refusal or not Path(allowed).is_file():
            raise ValueError(f"{scene.id}: inaccessible {key}. Use an allowed local image.")
        path = Path(allowed).resolve(strict=True)
        await validate(path)
        args[key] = str(path)
        hashes[key] = await asyncio.to_thread(_file_hash, path)
    model = VideoModel.from_cli(scene.model) if scene.model else I2V_DEFAULT_MODEL
    if scene.resolution and model not in (VideoModel.OMNI_FLASH, VideoModel.OMNI_1_2_FLASH):
        raise ValueError("Select an explicit Omni model for resolution")
    validate_duration_for_model(model, scene.duration, end_frame=bool(scene.end_frame))
    GenerateVideoRequest(
        prompt=scene.prompt, mode=Mode.I2V, aspect=Aspect.from_cli(scene.aspect),
        start_image=Path(args["initial_frame"]),
        end_image=Path(args["end_frame"]) if scene.end_frame else None,
        model=model, duration=scene.duration, resolution=scene.resolution,
        max_credits=scene.max_credits,
    )
    return args, _digest([scene.id, args, hashes])


def _file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _saved(result: dict[str, Any]) -> bool:
    files = result.get("files")
    return bool(isinstance(files, list) and files and all(
        isinstance(f, str) and Path(f).is_file() and Path(f).stat().st_size > 0 for f in files
    ))


async def run_batch(
    *, db: Path, profile: str, project: str, run_id: str, scenes: list[Scene | ReferenceScene],
    action: str, render: Callable[..., Awaitable[dict[str, Any]]],
    validate: Callable[[Path], Awaitable[None]], cap: int | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Commit a claim before each browser call. Never reclaim an ambiguous submission."""
    key = _digest([profile, run_id])
    if action == "status":
        if not db.is_file():
            raise ValueError("No saved batch")
        with closing(sqlite3.connect(db)) as con:
            saved = con.execute("SELECT project, rows FROM batches WHERE key=?", (key,)).fetchone()
        if not saved or saved[0] != project:
            raise ValueError("No saved batch for this project")
        history = json.loads(saved[1])
        return {"status": "snapshot", "run_id": run_id, "project": project, "scenes": history}
    if action not in ("preview", "run", "retry_unbilled"):
        raise ValueError("Invalid action")
    if not scenes or len(scenes) > 100 or len({s.id for s in scenes}) != len(scenes):
        raise ValueError("Expected 1 to 100 scenes with unique ids")
    budget = sum(s.max_credits for s in scenes)
    if cap is not None and budget > cap:
        raise ValueError("Sum of scene credit caps exceeds configured limit")
    plan = []
    for scene in scenes:
        try:
            plan.append(await _prepare(scene, validate))
        except (ValueError, OSError) as exc:
            raise ValueError(f"Check scene {scene.id}: {exc}") from exc
    fingerprint = _digest([project, [stamp for _, stamp in plan]])
    rows: list[dict[str, Any]] = [
        {"id": s.id, "status": "queued", "max_credits": s.max_credits,
         "mode": s.mode, "reference_count": len(s.reference_images) if isinstance(s, ReferenceScene) else 0}
        for s in scenes
    ]
    report = {"run_id": run_id, "project": project, "credit_cap_sum": budget, "scenes": rows}
    if action == "preview":
        return dict(report, status="preview")
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as con:
        con.execute("CREATE TABLE IF NOT EXISTS batches (key TEXT PRIMARY KEY, plan TEXT, project TEXT, rows TEXT)")

        def save() -> None:
            con.execute("INSERT OR REPLACE INTO batches VALUES(?,?,?,?)",
                        (key, fingerprint, project, json.dumps(rows)))
            con.commit()

        def read() -> None:
            con.execute("BEGIN IMMEDIATE")
            old = con.execute("SELECT plan, rows FROM batches WHERE key=?", (key,)).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise ValueError("Run id already used with different scenes, images or project")
                rows[:] = json.loads(old[1])
            elif action == "retry_unbilled":
                raise ValueError("No saved batch to retry")

        sent = 0
        for i, (args, stamp) in enumerate(plan):
            read()
            row = rows[i]
            state = row["status"]
            if state == "completed":
                con.commit()
                if not _saved(row):
                    return dict(report, status="review", missing_output=row["id"])
                continue
            if state != "queued" and not (state == "unbilled" and action == "retry_unbilled"):
                return dict(report, status="review", stopped_at=row["id"])
            if limit is not None and sent >= limit:
                return dict(report, status="paused")
            # Persist ownership across awaits and process loss. Other calls stop here.
            rows[i] = row = {**row, "status": "in_progress"}
            save()
            try:
                _, current = await _prepare(scenes[i], validate)
                if current != stamp:
                    raise ValueError("Frame changed after preflight")
            except (ValueError, OSError):
                row["status"] = "unbilled"
                save()
                return dict(report, status="review", stopped_at=row["id"], reason="input_changed")
            try:
                result = await render(
                    **args, profile=profile, project=project, mode=scenes[i].mode,
                    browser_visibility="headed", count=1, wait=True,
                )
            except (Exception, asyncio.CancelledError) as exc:
                row["status"] = "review"
                save()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                return dict(report, status="review", stopped_at=row["id"], reason="render_interrupted")
            sent += 1
            for field in ("files", "task_id", "flow_media_id", "flow_project_id", "warnings", "error"):
                if field in result:
                    row[field] = result[field]
                else:
                    row.pop(field, None)
            if result.get("status") == "completed" and _saved(result):
                row["status"] = "completed"
            else:
                error = result.get("error")
                unbilled = (result.get("status") in ("error", "failed")
                            and isinstance(error, dict) and error.get("charged") == "no"
                            and not result.get("task_status") and not result.get("flow_media_id")
                            and not result.get("files"))
                row["status"] = "unbilled" if unbilled else "review"
                save()
                return dict(report, status="review", stopped_at=row["id"])
            save()
        return dict(report, status="completed")
