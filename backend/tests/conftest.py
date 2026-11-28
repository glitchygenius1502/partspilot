from __future__ import annotations

from collections.abc import Iterator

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
