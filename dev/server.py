"""The development server: the real app, plus live reload. Not part of the production image.

    python -m dev.server

A change in server/, dev/, .env or requirements.txt restarts the app. A change in site/ is sent
to the open pages (livereload.js), which swap a style sheet in place or reload.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path

from watchfiles import Change, DefaultFilter, awatch, run_process

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
HERE = Path(__file__).resolve().parent
TAG = b'<script src="/__dev/livereload.js"></script>'


class ServerFiles(DefaultFilter):
    """What the running server was started from. The rest of the repository does not restart it."""

    def __call__(self, change: Change, path: str) -> bool:
        parts = Path(path).relative_to(ROOT).parts
        return super().__call__(change, path) and (parts[0] in {"server", "dev"} or parts in {(".env",), ("requirements.txt",)})


def install(changes: set[tuple[Change, str]] | None = None) -> None:
    if changes is None or any(Path(path).name == "requirements.txt" for _, path in changes):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--root-user-action=ignore", "-r", ROOT / "requirements.txt"], check=False)


def live(app):
    """Wraps the app: adds the /__dev/ routes and puts the live reload script into every HTML page."""
    from starlette.responses import FileResponse, StreamingResponse

    boot = secrets.token_hex(4)  # a page that sees a new one knows the server was restarted

    async def events():
        yield f"retry: 300\nevent: boot\ndata: {boot}\n\n"
        async for changes in awatch(SITE, debounce=200, rust_timeout=1000, yield_on_timeout=True):
            if changes:
                yield f"event: change\ndata: {json.dumps(sorted({Path(p).relative_to(SITE).as_posix() for _, p in changes}))}\n\n"
            else:
                yield ": still here\n\n"  # also how a closed page is noticed

    async def wrapped(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        if scope["path"] == "/__dev/events":
            return await StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})(scope, receive, send)
        if scope["path"] == "/__dev/livereload.js":
            return await FileResponse(HERE / "livereload.js", headers={"Cache-Control": "no-store"})(scope, receive, send)

        # No 304 for pages: a copy cached from the production server would come without the script.
        scope = {**scope, "headers": [h for h in scope["headers"] if h[0] not in (b"if-none-match", b"if-modified-since")]}
        page = False

        async def send_live(message):
            nonlocal page
            if message["type"] == "http.response.start":
                headers = message["headers"]
                page = scope["method"] == "GET" and any(k.lower() == b"content-type" and v.startswith(b"text/html") for k, v in headers)
                if page:
                    message = {**message, "headers": [
                        (k, str(int(v) + len(TAG)).encode() if k.lower() == b"content-length" else v) for k, v in headers if k.lower() != b"etag"
                    ]}
            elif page and message["type"] == "http.response.body" and not message.get("more_body"):
                message = {**message, "body": message.get("body", b"") + TAG}
            await send(message)

        await app(scope, receive, send_live)

    return wrapped


def serve() -> None:
    import uvicorn

    from server.main import app

    # Live reload keeps a connection open in every page; a restart must not wait for them.
    uvicorn.run(live(app), host="0.0.0.0", port=8000, timeout_graceful_shutdown=1)


if __name__ == "__main__":
    install()
    run_process(ROOT, target="dev.server.serve", target_type="function", callback=install, watch_filter=ServerFiles(), debounce=200)
