"""The sole MCP entry point for HANDU batch rendering."""
from typing import Annotated, Any, Literal

from pydantic import Field

from gflow_cli.api.client import validate_image_file
from gflow_cli.config import get_settings
from gflow_cli.handu_batch import Scene, run_batch
from gflow_cli.handu_r2v import ReferenceScene
from gflow_cli.mcp import tools
from gflow_cli.mcp.server import no_spend_active, server


@server.tool(
    name="gflow_batch_render",
    description=(
        "Mix I2V and R2V in one sequential batch. Each scene uses either initial_frame "
        "and optional end_frame (i2v), or ordered local reference_images and an explicit model "
        "(r2v). Never combine frame slots and references in one scene. "
        "Preview validates inputs without submitting. Run spends up to the sum of scene "
        "caps according to Flow quotes. Reuse the same run_id and unchanged scenes to resume. "
        "Status reads saved results without scenes. Use limit to bound new scenes per call. Never resubmit uncertain work. "
        "Only retry_unbilled after checking the issue and explicit user approval."
    ),
)
@tools._guarded
async def gflow_batch_render(
    run_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    project: str,
    scenes: Annotated[list[Scene | ReferenceScene] | None, Field(max_length=100)] = None,
    action: Literal["preview", "status", "run", "retry_unbilled"] = "preview",
    profile: str = "default",
    limit: Annotated[int | None, Field(ge=1, le=100)] = None,
) -> dict[str, Any]:
    if no_spend_active():
        return tools._bad_param("No spend", "Batch rendering is disabled")
    if (error := tools._validate_project(project)) is not None:
        return error
    resolved = tools._resolve_and_validate_profile(profile)
    if isinstance(resolved, dict):
        return resolved
    settings = get_settings()
    if settings.storage_uri:
        return tools._bad_param("Local output required", "Batch verifies local video files")
    try:
        return await run_batch(
            db=settings.resolved_db_path().with_name("handu-batches.sqlite3"),
            profile=resolved, project=project, run_id=run_id, scenes=scenes or [], action=action,
            render=tools.gflow_generate_video, validate=validate_image_file,
            cap=settings.max_credits, limit=limit,
        )
    except ValueError as exc:
        return tools._bad_param("Invalid batch", str(exc))
