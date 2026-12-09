import asyncio
import json
import re
import uuid
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field

from app.config import Settings
from app.tools.base import BaseTool, ToolExecutionContext, ToolResult
from app.tools.implementations.file_tools import _resolve_safe_workspace_path


class ValidateHtmlArgs(BaseModel):
    path: str = Field(..., description="Relative path to the HTML file inside the workspace.")


class ValidateHtmlTool(BaseTool):
    name = "validate_html"
    description = "Validate an HTML file in the workspace before PDF conversion and flag external assets or scripts."
    args_schema = ValidateHtmlArgs
    timeout_seconds = 10.0
    required_permissions = ["workspace:read"]

    async def execute(self, args: ValidateHtmlArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            target = _resolve_safe_workspace_path(ctx.workspace_dir, args.path)
            if not target.exists() or not target.is_file():
                return ToolResult(success=False, error=f"HTML file not found: {args.path}")
            if target.suffix.lower() not in {".html", ".htm"}:
                return ToolResult(success=False, error=f"Expected .html/.htm file, got '{target.suffix}'.")

            content = target.read_text(encoding="utf-8")
            external_urls = re.findall(r'(?:src|href)=["\'](https?://[^"\']+)["\']', content, flags=re.IGNORECASE)
            has_scripts = bool(re.search(r"<script\b", content, flags=re.IGNORECASE))

            warnings = []
            if external_urls:
                warnings.append(
                    f"Found {len(external_urls)} external URL(s) that will be blocked by --network=none."
                )
            if has_scripts:
                warnings.append("Contains <script> tags (JavaScript is disabled by default in the sandbox).")

            return ToolResult(
                success=True,
                data={
                    "path": args.path,
                    "valid": True,
                    "size_bytes": target.stat().st_size,
                    "has_scripts": has_scripts,
                    "external_urls": external_urls[:10],
                    "warnings": warnings,
                },
            )
        except Exception as exc:
            return ToolResult(success=False, error=str(exc))


class RenderPdfArgs(BaseModel):
    input_path: str = Field(..., description="Relative path to the HTML file inside the workspace.")
    output_filename: str = Field(..., description="Target PDF filename (e.g., 'sample_invoice.pdf').")
    page_format: Literal["A4", "Letter", "Legal", "Tabloid", "A3", "A5"] = Field(default="A4")
    landscape: bool = Field(default=False, description="True for Landscape, False for Portrait.")
    print_background: bool = Field(default=True)
    enable_js: bool = Field(default=False, description="Keep False unless JavaScript is strictly required.")


class RenderPdfSandboxTool(BaseTool):
    name = "render_html_to_pdf"
    description = "Render a workspace HTML file into a PDF inside an isolated gVisor + Chromium sandbox."
    args_schema = RenderPdfArgs
    timeout_seconds = 40.0
    required_permissions = ["workspace:read", "sandbox:execute"]

    def __init__(self, settings: Settings):
        self.settings = settings

    async def execute(self, args: RenderPdfArgs, ctx: ToolExecutionContext) -> ToolResult:
        try:
            source = _resolve_safe_workspace_path(ctx.workspace_dir, args.input_path)
            if not source.exists() or not source.is_file():
                return ToolResult(success=False, error=f"Source HTML not found: {args.input_path}")

            safe_output_name = Path(args.output_filename).name
            if not safe_output_name.lower().endswith(".pdf"):
                safe_output_name += ".pdf"

            container_name = f"pdf-sandbox-{uuid.uuid4().hex[:12]}"
            render_config = json.dumps(
                {
                    "format": args.page_format,
                    "landscape": args.landscape,
                    "print_background": args.print_background,
                    "enable_js": args.enable_js,
                }
            )

            cmd = [
                "docker", "run", "--rm",
                "--name", container_name,
                f"--runtime={self.settings.sandbox_runtime}",
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--cpus=1.0",
                "--memory=1g",
                "--pids-limit=128",
                "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",
                "--tmpfs", "/dev/shm:rw,noexec,nosuid,size=128m",
                "-v", f"{source.parent.resolve()}:/input:ro",
                "-v", f"{self.settings.resolved_artifacts}:/output:rw",
                self.settings.sandbox_image,
                source.name,
                safe_output_name,
                render_config,
            ]

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=self.settings.sandbox_timeout_seconds,
                )
            except asyncio.TimeoutError:
                # Force-kill the lingering sandbox container
                kill_proc = await asyncio.create_subprocess_exec(
                    "docker", "rm", "-f", container_name,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await kill_proc.communicate()
                return ToolResult(
                    success=False,
                    error=f"Sandbox rendering timed out after {self.settings.sandbox_timeout_seconds}s and was terminated.",
                )

            raw_out = stdout.decode("utf-8", errors="replace").strip()
            raw_err = stderr.decode("utf-8", errors="replace").strip()

            if proc.returncode != 0:
                return ToolResult(
                    success=False,
                    error=f"Sandbox exited with code {proc.returncode}: {raw_out or raw_err}",
                )

            parsed = json.loads(raw_out)
            if not parsed.get("success"):
                return ToolResult(success=False, error=parsed.get("error", "Unknown sandbox error."))

            parsed["artifact_path"] = str(self.settings.resolved_artifacts / safe_output_name)
            return ToolResult(success=True, data=parsed)

        except Exception as exc:
            return ToolResult(success=False, error=f"Sandbox execution failed: {exc}")


class ValidatePdfArgs(BaseModel):
    filename: str = Field(..., description="PDF filename inside the artifacts directory.")


class ValidatePdfArtifactTool(BaseTool):
    name = "validate_pdf_artifact"
    description = "Verify that a generated PDF artifact exists, is non-empty, and has a valid %PDF- header."
    args_schema = ValidatePdfArgs
    timeout_seconds = 5.0
    required_permissions = ["artifacts:read"]

    def __init__(self, settings: Settings):
        self.settings = settings

    async def execute(self, args: ValidatePdfArgs, ctx: ToolExecutionContext) -> ToolResult:
        safe_name = Path(args.filename).name
        target = (self.settings.resolved_artifacts / safe_name).resolve()
        if not target.exists() or not target.is_file():
            return ToolResult(success=False, error=f"Artifact not found: {safe_name}")

        size = target.stat().st_size
        header = target.read_bytes()[:5]
        if header != b"%PDF-":
            return ToolResult(success=False, error=f"Artifact '{safe_name}' is not a valid PDF (bad header).")

        return ToolResult(
            success=True,
            data={
                "filename": safe_name,
                "artifact_path": str(target),
                "size_bytes": size,
                "valid_pdf_header": True,
            },
        )
