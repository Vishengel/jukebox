from typing import override

from fastapi import Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

# Without this a browser may keep a file for hours, and mix old scripts with a new page after an update.
# It now asks each time, and gets a short "not modified" when nothing changed
NO_CACHE_HEADERS: dict[str, str] = {"Cache-Control": "no-cache"}


class Assets(StaticFiles):
    @override
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(NO_CACHE_HEADERS)
        return response
