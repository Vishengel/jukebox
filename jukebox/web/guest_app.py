"""
The guests' page, in a container of its own as it is on the internet during the party.

It doesn't know the Spotify login and only passes on what guests may do.
"""

import logging.config
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
import uvicorn
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Path as UrlPath,
    Query,
    Request,
    Response,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings

from jukebox.log_config import LOG_CONFIG
from jukebox.web.access import GUEST_KEY_HEADER
from jukebox.web.api_models import AddSongRequest, MoveSongRequest
from jukebox.web.request_limiter import RequestLimiter

STATIC_PATH = Path(__file__).parent / "static" / "guest"
PORT: int = 4571
EntryIdPath = UrlPath(pattern=r"^[0-9a-f]{12}$")
# The state is asked by every phone every few seconds, so one answer serves them all
STATE_CACHE_SECONDS: float = 1.0
MAX_BODY_BYTES: int = 10_000
SECURITY_HEADERS: dict[str, str] = {
    "Cache-Control": "no-cache",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: https://*.scdn.co https://*.spotifycdn.com; "
        "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
}


class GuestConfig(BaseSettings):
    party_code: SecretStr
    guest_key: SecretStr
    jukebox_url: str = "http://host.docker.internal:4570"


def create_guest_app(
    config: GuestConfig,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    limiter = RequestLimiter(clock)
    client = httpx.AsyncClient(
        base_url=config.jukebox_url,
        headers={GUEST_KEY_HEADER: config.guest_key.get_secret_value()},
        timeout=15,
        transport=transport,
    )
    cached_state: dict[str, tuple[float, Response]] = {}

    @asynccontextmanager
    async def close_client(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="jukebox guests", lifespan=close_client, docs_url=None, redoc_url=None, openapi_url=None)

    async def check_guest(
        request: Request,
        x_party_code: Annotated[str, Header(max_length=100)] = "",
        x_guest_id: Annotated[str, Header(max_length=40)] = "",
    ) -> None:
        if not secrets.compare_digest(x_party_code.encode(), config.party_code.get_secret_value().encode()):
            raise HTTPException(status_code=401, detail="Scan the QR code on the TV")
        # A body without a length could go on forever
        if request.headers.get("transfer-encoding") or int(request.headers.get("content-length", 0)) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Too much data")
        if not limiter.is_allowed(x_guest_id, is_state=request.url.path.endswith("/state")):
            raise HTTPException(status_code=429, detail="Easy there, try again in a moment")

    guests_only = [Depends(check_guest)]

    async def forward(
        method: str, path: str, params: dict[str, str] | None = None, body: BaseModel | None = None
    ) -> Response:
        try:
            json = body.model_dump() if body else None
            answer = await client.request(method, f"/api/party/{path}", params=params, json=json)
        except httpx.HTTPError as e:
            raise HTTPException(status_code=502, detail="The jukebox doesn't answer") from e
        if method != "GET":
            cached_state.clear()  # So the guest sees the change right away
        return Response(answer.content, status_code=answer.status_code, media_type="application/json")

    @app.get("/api/party/state", dependencies=guests_only)
    async def get_state() -> Response:
        if (cached := cached_state.get("state")) and clock() - cached[0] < STATE_CACHE_SECONDS:
            return cached[1]
        state = await forward("GET", "state")
        if state.status_code == httpx.codes.OK:
            cached_state["state"] = (clock(), state)
        return state

    @app.get("/api/party/search", dependencies=guests_only)
    async def search(q: Annotated[str, Query(min_length=2, max_length=100)]) -> Response:
        return await forward("GET", "search", params={"q": q})

    @app.post("/api/party/queue", dependencies=guests_only)
    async def add_song(request: AddSongRequest) -> Response:
        return await forward("POST", "queue", body=request)

    @app.delete("/api/party/queue/{entry_id}", dependencies=guests_only)
    async def remove_song(entry_id: Annotated[str, EntryIdPath]) -> Response:
        return await forward("DELETE", f"queue/{entry_id}")

    @app.post("/api/party/queue/{entry_id}/move", dependencies=guests_only)
    async def move_song(entry_id: Annotated[str, EntryIdPath], request: MoveSongRequest) -> Response:
        return await forward("POST", f"queue/{entry_id}/move", body=request)

    @app.get("/")
    def get_page() -> FileResponse:
        return FileResponse(STATIC_PATH / "index.html", headers=SECURITY_HEADERS)

    app.mount("/static/guest", StaticFiles(directory=STATIC_PATH), name="static")
    return app


if __name__ == "__main__":
    logging.config.dictConfig(LOG_CONFIG)
    uvicorn.run(create_guest_app(GuestConfig()), host="0.0.0.0", port=PORT, log_config=None, access_log=False)
