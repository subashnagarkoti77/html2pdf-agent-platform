import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from pydantic import BaseModel, Field

from app.tools.base import BaseTool, ToolExecutionContext, ToolResult


def _resolve_safe_workspace_path(workspace_dir: str, relative_path: str) -> Path:
    root = Path(workspace_dir).resolve()
    candidate = (root / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        raise PermissionError(f"Access denied: '{relative_path}' escapes the configured workspace.")
    return candidate


class FileInfoArgs(BaseModel):
    path: str = Field(..., description="Relative path to the file inside the workspace.")


class FileInfoTool(BaseTool):
    name = "get_file_info"
    description = "Inspect metadata, size, extension, and MIME type of a file in the workspace."
    args_schema = FileInfoArgs
    timeout_seconds = 5.0
    required_permissions = ["workspace:read"]

    async def execute(self, args: FileInfoArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            target = _resolve_safe_workspace_path(ctx.workspace_dir, args.path)
            if not target.exists() or not target.is_file():
                return ToolResult(success=False, error=f"File not found: {args.path}")

            stat = target.stat()
            mime_type, _ = mimetypes.guess_type(target.name)
            return ToolResult(
                success=True,
                data={
                    "filename": target.name,
                    "relative_path": str(target.relative_to(Path(ctx.workspace_dir).resolve())),
                    "extension": target.suffix.lower(),
                    "size_bytes": stat.st_size,
                    "mime_type": mime_type or "application/octet-stream",
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                },
            )
        except PermissionError as exc:
            return ToolResult(success=False, error=str(exc))


class ListFilesArgs(BaseModel):
    subdirectory: str = Field(default=".", description="Subdirectory relative to workspace root.")


class ListFilesTool(BaseTool):
    name = "list_workspace_files"
    description = "List all files and directories within the configured workspace directory."
    args_schema = ListFilesArgs
    timeout_seconds = 5.0
    required_permissions = ["workspace:read"]

    async def execute(self, args: ListFilesArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            target_dir = _resolve_safe_workspace_path(ctx.workspace_dir, args.subdirectory)
            if not target_dir.exists() or not target_dir.is_dir():
                return ToolResult(success=False, error=f"Directory not found: {args.subdirectory}")

            root = Path(ctx.workspace_dir).resolve()
            entries = []
            for item in sorted(target_dir.iterdir()):
                entries.append(
                    {
                        "name": item.name,
                        "path": str(item.relative_to(root)),
                        "type": "directory" if item.is_dir() else "file",
                        "size_bytes": item.stat().st_size if item.is_file() else None,
                    }
                )
            return ToolResult(success=True, data={"directory": args.subdirectory, "entries": entries})
        except PermissionError as exc:
            return ToolResult(success=False, error=str(exc))


class ReadFileArgs(BaseModel):
    path: str = Field(..., description="Relative path to the text/HTML file inside the workspace.")


class ReadFileTool(BaseTool):
    name = "read_workspace_file"
    description = "Read the text content of a supported file (HTML, CSS, JSON, TXT, MD) in the workspace."
    args_schema = ReadFileArgs
    timeout_seconds = 10.0
    required_permissions = ["workspace:read"]
    ALLOWED_EXTENSIONS = {".html", ".htm", ".css", ".txt", ".md", ".json", ".xml", ".csv"}

    async def execute(self, args: ReadFileArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            target = _resolve_safe_workspace_path(ctx.workspace_dir, args.path)
            if not target.exists() or not target.is_file():
                return ToolResult(success=False, error=f"File not found: {args.path}")

            if target.suffix.lower() not in self.ALLOWED_EXTENSIONS:
                return ToolResult(
                    success=False,
                    error=f"Unsupported file extension '{target.suffix}'. Allowed: {sorted(self.ALLOWED_EXTENSIONS)}",
                )

            size = target.stat().st_size
            if size > ctx.max_file_read_bytes:
                return ToolResult(
                    success=False,
                    error=f"File size ({size} bytes) exceeds limit ({ctx.max_file_read_bytes} bytes).",
                )

            content = target.read_text(encoding="utf-8")
            return ToolResult(
                success=True,
                untrusted_data=True,
                data={"path": args.path, "size_bytes": size, "content": content},
            )
        except PermissionError as exc:
            return ToolResult(success=False, error=str(exc))
