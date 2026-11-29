from __future__ import annotations

import os
from collections.abc import Iterator

# Same plan on every machine: CI runners have fewer cores than a laptop.
os.environ.setdefault("PP_SOLVER_DETERMINISTIC", "1")
# No background re-planning in tests: the dispatcher's looks are driven directly (timing-free).
os.environ.setdefault("PP_DISPATCHER_LIVE", "0")

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def session(client: TestClient) -> dict[str, object]:
    res = client.post("/api/sessions", json={"persona_id": "sm-downtown"})
    assert res.status_code == 201
    body: dict[str, object] = res.json()
    return body


def auth(token: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
