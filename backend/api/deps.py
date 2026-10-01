"""What a route needs: settings and a database connection, injected by FastAPI."""

from collections.abc import AsyncIterator
from typing import Annotated

import asyncpg
from fastapi import Depends

from backend.config import Settings, get_settings
from backend.db import database


async def db() -> AsyncIterator[asyncpg.Connection]:
    """One connection, borrowed for this request and returned afterwards."""
    async with database.connection() as conn:
        yield conn


Conn = Annotated[asyncpg.Connection, Depends(db)]
Config = Annotated[Settings, Depends(get_settings)]
