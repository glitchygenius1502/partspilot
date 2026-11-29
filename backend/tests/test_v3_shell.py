"""v3 Phase A: search everywhere (scoped per seat) and the public summary (aggregate only)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_m8_personas import Day


def test_search_finds_ros_parts_and_people_in_the_seats_scope(client: TestClient) -> None:
    d = Day(client)
    hits = client.get("/api/search", params={"q": "4460"}, headers=d.seat("sm-downtown")).json()
    assert [r["number"] for r in hits["ros"]] == ["4460"]
    parts = client.get("/api/search", params={"q": "0446506135"}, headers=d.seat("sm-downtown")).json()
    assert parts["parts"][0]["part_no"] == "04465-06135"  # dashes don't matter
    people = client.get("/api/search", params={"q": "maria"}, headers=d.seat("sm-downtown")).json()
    assert people["people"][0]["name"] == "Maria Gonzalez"
    # Staff see the group's floor (own store first); a technician sees only their own store.
    wide: dict[str, str | int] = {"q": "camry", "limit": 20}
    group = client.get("/api/search", params=wide, headers=d.seat("sm-downtown")).json()
    assert {r["store_id"] for r in group["ros"]} <= {"downtown", "northgate", "westside"}
    tech = client.get("/api/search", params=wide, headers=d.seat("tech-maria")).json()
    assert tech["ros"] and {r["store_id"] for r in tech["ros"]} == {"downtown"}
    assert client.get("/api/search", params={"q": "4460"}, headers=d.seat("cust-elena")).status_code == 403
    assert client.get("/api/search", params={"q": "4460"}).status_code == 401


def test_public_summary_is_open_but_aggregate_only(client: TestClient) -> None:
    res = client.get("/api/public/summary")
    assert res.status_code == 200 and "public" in res.headers["cache-control"]
    body = res.json()
    assert body["days"] >= 100 and body["promises_kept"]["after"] > body["promises_kept"]["before"]
    text = res.text.lower()
    for private in ("token", "session", "elena", "marco", "phone"):
        assert private not in text
