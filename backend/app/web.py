"""Web hardening: security headers on every response, and (for the packaged app) the built frontend
served by the API itself with a strict Content-Security-Policy.

In development Vite serves the frontend and proxies /api here, so only the headers apply.
"""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    # The mic is the only device the app uses (voice); nothing else, and only from this origin.
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), payment=(), usb=()",
}
API_PREFIXES = ("/api", "/mcp")


class SecurityHeaders:
    """Pure ASGI (streams and WebSockets pass straight through untouched)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = str(scope.get("path", "")).startswith(API_PREFIXES)

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
                if api:
                    headers.setdefault("Cache-Control", "no-store")  # per-session data: never cached
            await send(message)

        await self.app(scope, receive, with_headers)


def content_security_policy(index_html: str, sockets: tuple[str, ...] = ()) -> str:
    """Scripts only from this origin, plus the one inline script in index.html (the theme set
    before first paint), pinned by its hash. No inline event handlers, no eval, no framing.
    `sockets`: this site's own wss:// address, named outright (some browsers don't count a
    WebSocket to the same host as 'self')."""
    hashes = [
        "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"
        for body in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", index_html, re.DOTALL)
    ]
    return "; ".join(
        [
            "default-src 'self'",
            f"script-src 'self' {' '.join(hashes)}".strip(),
            # React and the motion library set element styles; the radix popovers position with them.
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self'",
            "media-src 'self' blob:",
            " ".join(["connect-src 'self'", *sockets]),
            "worker-src 'self' blob:",
            "manifest-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


class SinglePageApp(StaticFiles):
    """The built frontend. Real files are served as they are (StaticFiles refuses anything that
    resolves outside the build directory); any other page path gets index.html so client-side
    routes like /app/lot work on reload. API paths never fall back to the page."""

    def __init__(self, directory: Path, origins: list[str] | tuple[str, ...] = ()) -> None:
        super().__init__(directory=directory, html=True)
        self.index = (directory / "index.html").read_text()
        sockets = tuple(
            "wss://" + o.removeprefix("https://").rstrip("/") for o in origins if o.startswith("https://")
        )
        self.csp = content_security_policy(self.index, sockets)

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            api = path in ("api", "mcp") or path.startswith(("api/", "mcp/"))
            if exc.status_code != 404 or api or "." in path.rsplit("/", 1)[-1]:
                raise
            response = Response(self.index, media_type="text/html")
        if response.media_type == "text/html" or response.headers.get("content-type", "").startswith(
            "text/html"
        ):
            response.headers["Content-Security-Policy"] = self.csp
            response.headers["Cache-Control"] = "no-cache"  # the page always picks up a new build
        elif path.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"  # hashed names
        return response
