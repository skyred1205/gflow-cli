"""Per-scene R2V validation. No frame slots, uploads or queue operations here."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any, Awaitable, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from gflow_cli.api.video import MAX_REFERENCE_IMAGES, Aspect, GenerateVideoRequest, Mode, VideoModel
from gflow_cli.mcp.out_file import checked_input


class ReferenceScene(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    mode: Literal["r2v"] = "r2v"
    prompt: str = Field(min_length=1)
    reference_images: list[Annotated[str, Field(min_length=1)]] = Field(
        min_length=1, max_length=MAX_REFERENCE_IMAGES
    )
    model: str = Field(min_length=1, description="Explicit R2V model for reference limits")
    aspect: Literal["9:16", "16:9"] = "9:16"
    duration: int | None = Field(default=None, ge=1)
    resolution: Literal["360p", "720p"] | None = None
    max_credits: int = Field(ge=0)


async def prepare_references(
    scene: ReferenceScene,
    validate: Callable[[Path], Awaitable[None]],
    file_hash: Callable[[Path], str],
) -> tuple[dict[str, Any], list[str]]:
    model = VideoModel.from_cli(scene.model)
    if model is None:
        raise ValueError("An explicit R2V model is required")
    if model not in (VideoModel.OMNI_FLASH, VideoModel.OMNI_1_2_FLASH):
        if scene.duration not in (None, 8):
            raise ValueError("Veo R2V requires 8 seconds to retain reference images")
        if scene.resolution:
            raise ValueError("Explicit resolution requires an Omni model")
    # Delegate model-specific caps and duration checks to the existing video request.
    GenerateVideoRequest(
        prompt=scene.prompt, mode=Mode.R2V, aspect=Aspect.from_cli(scene.aspect),
        reference_images=tuple(Path(v) for v in scene.reference_images),
        model=model, duration=scene.duration, resolution=scene.resolution,
        max_credits=scene.max_credits,
    )
    paths: list[Path] = []
    hashes: list[str] = []
    for index, raw in enumerate(scene.reference_images, 1):
        allowed, refusal = checked_input(raw)
        if refusal or not Path(allowed).is_file():
            raise ValueError(f"Reference {index}: use an accessible local image")
        path = Path(allowed).resolve(strict=True)
        if path in paths:
            raise ValueError(f"Reference {index}: duplicate path in this scene")
        await validate(path)
        paths.append(path)
        hashes.append(await asyncio.to_thread(file_hash, path))
    args = scene.model_dump(exclude={"id", "mode"}, exclude_none=True)
    args["reference_images"] = [str(path) for path in paths]
    return args, hashes
