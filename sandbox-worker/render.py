import asyncio
import json
import os
import sys
from pathlib import Path
from playwright.async_api import async_playwright

ALLOWED_FORMATS = {"A4", "Letter", "Legal", "Tabloid", "A3", "A5"}


async def render_pdf(input_file: Path, output_file: Path, config: dict) -> dict:
    if not input_file.exists() or not input_file.is_file():
        raise FileNotFoundError(f"Input HTML not found: {input_file}")

    page_format = config.get("format", "A4")
    if page_format not in ALLOWED_FORMATS:
        raise ValueError(f"Unsupported format '{page_format}'. Allowed: {sorted(ALLOWED_FORMATS)}")

    landscape = bool(config.get("landscape", False))
    print_background = bool(config.get("print_background", True))
    margin = config.get(
        "margin",
        {"top": "15mm", "right": "15mm", "bottom": "15mm", "left": "15mm"},
    )
    timeout_ms = int(config.get("timeout_ms", 20000))

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",             # gVisor (runsc) provides the kernel sandbox
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",  # Avoid /dev/shm exhaustion in tight containers
                "--disable-gpu",
                "--disable-extensions",
                "--disable-background-networking",
            ],
        )
        try:
            context = await browser.new_context(java_script_enabled=bool(config.get("enable_js", False)))
            page = await context.new_page()

            # Defense-in-depth: abort any non-file:// network requests
            async def block_external(route):
                if route.request.url.startswith("file://"):
                    await route.continue_()
                else:
                    await route.abort("blockedbyclient")

            await page.route("**/*", block_external)

            await page.goto(
                input_file.resolve().as_uri(),
                wait_until="load",
                timeout=timeout_ms,
            )

            await page.pdf(
                path=str(output_file),
                format=page_format,
                landscape=landscape,
                print_background=print_background,
                margin=margin,
            )
        finally:
            await browser.close()

    size_bytes = output_file.stat().st_size
    return {
        "success": True,
        "output_file": output_file.name,
        "size_bytes": size_bytes,
        "format": page_format,
        "landscape": landscape,
    }


def main() -> None:
    if len(sys.argv) < 3:
        print(json.dumps({"success": False, "error": "Usage: render.py <input_filename> <output_filename> [json_config]"}))
        sys.exit(1)

    input_path = Path("/input") / Path(sys.argv[1]).name
    output_path = Path("/output") / Path(sys.argv[2]).name
    config = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}

    try:
        result = asyncio.run(render_pdf(input_path, output_path, config))
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps({"success": False, "error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
