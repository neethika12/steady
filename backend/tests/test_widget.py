"""Widget keys and the widget's read-only summary."""

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import new_client, ok


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


def test_widget_key_reads_only_the_summary(client):
    k = ok(client.post("/api/auth/widget-keys", json={"name": "MacBook"}), 201)
    assert k["key"].startswith("stdy_") and k["prefix"] == k["key"][:12]
    listed = ok(client.get("/api/auth/widget-keys"))
    assert [x["name"] for x in listed] == ["MacBook"] and "key" not in listed[0]  # the key is shown once only
    anon = TestClient(app, base_url="https://testserver")
    ok(anon.get("/api/widget/summary", headers=bearer(k["key"])))
    # The key is read-only and limited to the widget: it opens nothing else, and writes nothing.
    assert anon.get("/api/tasks", headers=bearer(k["key"])).status_code == 401
    assert anon.post("/api/tasks", json={"title": "x"}, headers=bearer(k["key"])).status_code == 401
    assert anon.get("/api/widget/summary").status_code == 401
    assert anon.get("/api/widget/summary", headers=bearer("stdy_made-up")).status_code == 401
    # Revoked keys stop working at once.
    assert client.delete(f"/api/auth/widget-keys/{k['id']}").status_code == 204
    r = anon.get("/api/widget/summary", headers=bearer(k["key"]))
    assert r.status_code == 401 and r.json()["detail"]["code"] == "bad_widget_key"


def test_summary_shows_today_for_the_keys_owner_only(client):
    today = ok(client.get("/api/settings"))["today"]
    ok(client.post("/api/tasks", json={"title": "Write report", "planned_date": today, "planned_time": "09:30",
                                       "priority": "high"}), 201)
    ok(client.post("/api/tasks", json={"title": "Call bank", "planned_date": today}), 201)
    ok(client.post("/api/tasks", json={"title": "Someday idea"}), 201)  # Inbox
    h = ok(client.post("/api/habits", json={"name": "Read", "start_date": today, "schedule": {"schedule_type": "daily"}}), 201)
    ok(client.put(f"/api/habits/{h['id']}/checkins/{today}", json={"value": 1}))
    o = ok(client.post("/api/finance/setup", json={"accounts": [{"name": "Bank", "type": "debit", "balance_cents": 10000}]}))
    cat = next(c for c in ok(client.get("/api/finance/categories")) if c["name"] == "Groceries")
    ok(client.post("/api/finance/transactions", json={"kind": "expense", "amount_cents": 1250, "occurred_on": today,
                                                      "account_id": o["accounts"][0]["id"], "category_id": cat["id"]}), 201)
    key = ok(client.post("/api/auth/widget-keys", json={}), 201)["key"]

    s = ok(TestClient(app, base_url="https://testserver").get("/api/widget/summary", headers=bearer(key)))
    assert s["date"] == today and s["name"] == "Test Person"
    assert s["tasks"]["total"] == 2 and [t["title"] for t in s["tasks"]["items"]] == ["Write report", "Call bank"]
    assert s["tasks"]["items"][0]["time"] == "09:30"
    assert (s["habits"]["done"], s["habits"]["scheduled"], s["habits"]["items"][0]["name"]) == (1, 1, "Read")
    assert (s["money"]["spent_today_cents"], s["money"]["spent_month_cents"]) == (1250, 1250)
    assert s["inbox_count"] == 1

    with new_client("other@example.com", "other password 1") as other:
        assert other.get("/api/auth/widget-keys").json() == []  # can't see the first person's keys
        theirs = ok(other.post("/api/auth/widget-keys", json={}), 201)["key"]
        s2 = ok(TestClient(app, base_url="https://testserver").get("/api/widget/summary", headers=bearer(theirs)))
        assert s2["tasks"]["total"] == 0 and s2["inbox_count"] == 0  # their own (empty) day
        mine = client.get("/api/auth/widget-keys").json()[0]["id"]
        assert other.delete(f"/api/auth/widget-keys/{mine}").status_code == 204  # no-op on someone else's key
    ok(TestClient(app, base_url="https://testserver").get("/api/widget/summary", headers=bearer(key)))  # still works
