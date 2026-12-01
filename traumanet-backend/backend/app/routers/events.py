"""Router de eventos en tiempo real mediante Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.auth import ActorContext, decode_access_token
from app.core.dependencies import ServiceContainer, get_container

router = APIRouter(prefix="/events", tags=["Tiempo Real (SSE)"])

_optional_bearer = HTTPBearer(auto_error=False)
HEARTBEAT_INTERVAL_SEC = 20.0


def _authenticate_sse(
    request: Request,
    token: str | None = Query(
        default=None,
        description="JWT Bearer opcional en query string para compatibilidad con EventSource nativo.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
) -> ActorContext:
    raw_token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer" and credentials.credentials:
        raw_token = credentials.credentials
    elif token and token.strip():
        raw_token = token.strip()

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere autenticación mediante Authorization: Bearer <token> o ?token=<jwt>.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return decode_access_token(raw_token, request.app.state.container.settings)


def _format_sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get(
    "",
    summary="Stream SSE de eventos operativos en tiempo real (despacho, reservas, capacidad y tramos)",
)
async def stream_events(
    request: Request,
    actor: ActorContext = Depends(_authenticate_sse),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    async def event_generator() -> AsyncIterator[str]:
        async with container.event_bus.subscribe() as queue:
            yield _format_sse(
                {
                    "type": "connected",
                    "rol": actor.role,
                    "hospital_id": actor.hospital_id,
                }
            )
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_INTERVAL_SEC)
                    yield _format_sse(event)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
