import secrets

from fastapi.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class PartyCodeGate:
    """
    Serves everything under /<party code>/, and the same bare 404 for all other addresses.

    Bots find the host's name in the public list of certificates. This way they don't see what runs here.
    """

    def __init__(self, app: ASGIApp, party_code: str) -> None:
        self.app = app
        self._party_code = party_code.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        code, slash, path = scope["path"].removeprefix("/").partition("/")
        if scope["type"] != "http" or not slash or not secrets.compare_digest(code.encode(), self._party_code):
            await PlainTextResponse("Not Found", status_code=404)(scope, receive, send)
            return
        path = f"/{path}"
        await self.app({**scope, "path": path, "raw_path": path.encode()}, receive, send)
