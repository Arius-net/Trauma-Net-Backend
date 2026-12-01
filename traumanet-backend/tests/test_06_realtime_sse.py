"""Pruebas de eventos en tiempo real vía SSE (GET /api/v1/events)."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
import socket
import threading
import time

import httpx
import uvicorn
from fastapi.testclient import TestClient

from tests.conftest import make_frap_payload


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextmanager
def _live_uvicorn(app):
    port = _find_free_port()
    config = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 5.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "El servidor uvicorn de pruebas no inició a tiempo."

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_sse_rejects_missing_or_invalid_jwt(client: TestClient) -> None:
    r_missing = client.get("/api/v1/events")
    assert r_missing.status_code == 401

    r_bad_query = client.get("/api/v1/events?token=token.invalido.firmado")
    assert r_bad_query.status_code == 401

    r_bad_header = client.get(
        "/api/v1/events",
        headers={"Authorization": "Bearer token.invalido.firmado"},
    )
    assert r_bad_header.status_code == 401


def test_sse_stream_delivers_events_for_dispatch_confirm_capacity_and_tramo(
    app,
    cleanup_registry: list[str],
    auth_headers: dict[str, dict[str, str]],
) -> None:
    crum_token = auth_headers["CRUM"]["Authorization"].split(" ", 1)[1]

    async def _run(base_url: str) -> list[dict]:
        received: list[dict] = []

        async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as ac:
            async with ac.stream("GET", f"/api/v1/events?token={crum_token}") as stream:
                assert stream.status_code == 200
                assert "text/event-stream" in stream.headers.get("content-type", "")
                lines = stream.aiter_lines()

                async def _next_event() -> dict:
                    while True:
                        line = await asyncio.wait_for(lines.__anext__(), timeout=5.0)
                        if line.startswith("data: "):
                            return json.loads(line[6:])

                # 1) Evento inicial de conexión
                connected = await _next_event()
                assert connected["type"] == "connected"
                assert connected["rol"] == "CRUM"

                # 2) Despacho (Decisión 1) -> dispatch.assigned
                r_disp = await ac.post(
                    "/api/v1/dispatch/evaluate-and-assign",
                    headers=auth_headers["PARAMEDICO"],
                    json={
                        "frap": make_frap_payload(
                            tipo_incidente="politrauma",
                            municipio="Tuxtla Gutiérrez",
                            syn_id="SYN-SSE001",
                            ambulancia_id=None,
                        ),
                        "preferred_hospital_id": 1,
                        "strict_preferred_hospital": True,
                    },
                )
                assert r_disp.status_code == 201, r_disp.text
                disp_body = r_disp.json()
                cleanup_registry.append(disp_body["frap_id"])
                ev_disp = await _next_event()
                received.append(ev_disp)
                assert ev_disp["type"] == "dispatch.assigned"
                assert ev_disp["data"]["frap_id"] == disp_body["frap_id"]
                assert ev_disp["data"]["hospital_id"] == 1

                # 3) Confirmación por JEFE_H1 -> reservation.confirmed
                reserva_id = disp_body["reserva"]["reserva_id"]
                r_conf = await ac.post(
                    f"/api/v1/reservas/{reserva_id}/confirm",
                    headers=auth_headers["JEFE_H1"],
                )
                assert r_conf.status_code == 200, r_conf.text
                ev_conf = await _next_event()
                received.append(ev_conf)
                assert ev_conf["type"] == "reservation.confirmed"
                assert ev_conf["data"]["reserva_id"] == reserva_id
                assert ev_conf["data"]["hospital_id"] == 1

                # 4) Actualización de capacidad -> capacity.updated
                r_cap = await ac.put(
                    "/api/v1/hospitals/5/capacity",
                    headers=auth_headers["JEFE_H5"],
                    json={"tipo_recurso": "cama_uci", "total": 5, "ocupados": 3},
                )
                assert r_cap.status_code == 200, r_cap.text
                ev_cap = await _next_event()
                received.append(ev_cap)
                assert ev_cap["type"] == "capacity.updated"
                assert ev_cap["data"]["hospital_id"] == 5

                # 5) Cambio de estado de tramo -> tramo.updated (y restauración)
                try:
                    r_tramo = await ac.patch(
                        "/api/v1/network/tramos/T-TUX-COM",
                        headers=auth_headers["CRUM"],
                        json={"estado_via": "demora"},
                    )
                    assert r_tramo.status_code == 200, r_tramo.text
                    ev_tramo = await _next_event()
                    received.append(ev_tramo)
                    assert ev_tramo["type"] == "tramo.updated"
                    assert ev_tramo["data"]["tramo_id"] == "T-TUX-COM"
                    assert ev_tramo["data"]["estado_via"] == "demora"
                finally:
                    await ac.patch(
                        "/api/v1/network/tramos/T-TUX-COM",
                        headers=auth_headers["CRUM"],
                        json={"estado_via": "normal"},
                    )

        return received

    with _live_uvicorn(app) as base_url:
        events = asyncio.run(_run(base_url))

    assert [e["type"] for e in events] == [
        "dispatch.assigned",
        "reservation.confirmed",
        "capacity.updated",
        "tramo.updated",
    ]


def test_sse_accepts_bearer_authorization_header(
    app,
    auth_headers: dict[str, dict[str, str]],
) -> None:
    async def _run(base_url: str) -> dict:
        async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as ac:
            async with ac.stream("GET", "/api/v1/events", headers=auth_headers["JEFE_H1"]) as stream:
                assert stream.status_code == 200
                async for line in stream.aiter_lines():
                    if line.startswith("data: "):
                        return json.loads(line[6:])
        raise AssertionError("No se recibió evento inicial connected")

    with _live_uvicorn(app) as base_url:
        first = asyncio.run(_run(base_url))

    assert first["type"] == "connected"
    assert first["rol"] == "JEFE_URGENCIAS"
    assert first["hospital_id"] == 1
