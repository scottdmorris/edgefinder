"""Keep visitor requests separate from operational work on a public instance."""

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY = 16 * 1024
MAX_QUERY = 1024
CALCULATIONS = {"/api/slip", "/api/slip/handoff/kalshi", "/api/slip/handoff/fanduel", "/api/live/track", "/api/review/slip"}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
        "script-src 'self'; style-src 'self'; img-src 'self' data: https://cdn.nba.com; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class PublicPreview:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["app"].state.public_preview:
            await self.app(scope, receive, send)
            return

        async def send_secured(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(SECURITY_HEADERS)
            await send(message)

        async def reject(status: int, detail: str) -> None:
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send_secured)

        path, method = scope["path"], scope["method"]
        if path in {"/api/docs", "/api/docs/oauth2-redirect", "/api/openapi.json", "/redoc"}:
            await reject(404, "Page not found.")
            return
        if method not in {"GET", "HEAD"} and (method != "POST" or path not in CALCULATIONS):
            await reject(403, "This action is unavailable in the public preview.")
            return
        if len(scope["query_string"]) > MAX_QUERY:
            await reject(414, "Query is too long.")
            return
        if method == "POST":
            content_type = Headers(scope=scope).get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                await reject(415, "Send a JSON request.")
                return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_BODY:
                    await reject(413, "Request is too large.")
                    return
                body.extend(chunk)
                if not message.get("more_body"):
                    break

            # Replay even an empty request exactly once so validation can report it normally.
            consumed = False

            async def replay_once() -> Message:
                nonlocal consumed
                if consumed:
                    return await receive()
                consumed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, replay_once, send_secured)
            return
        await self.app(scope, receive, send_secured)
