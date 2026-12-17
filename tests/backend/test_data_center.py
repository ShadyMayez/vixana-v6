"""The Data Center (backend/library/datacenter.py, center_routes.py): buckets and folders, move and copy, bulk
actions, tags and notes, the quality profile, versions with diff and restore, search, usage, share links, lifecycle
rules, events and per-agent access. The older library API must keep working beside it."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.library.datacenter import folder_path, profile_table, table_diff
from backend.library.router import build_library_router
from backend.library.store import Library, LibraryError

CSV = b"age,plan,charge\n30,Basic,20\n41,Premium,90\n25,Premium,70\n52,Basic,25\n"
CSV2 = b"age,plan,charge,city\n30,Basic,20,Cairo\n41,Premium,90,Giza\n25,Premium,70,\n52,Basic,25,Cairo\n99,Basic,1,Giza\n"
BASE = "/api/studio/library/center"


@pytest.fixture()
def home(tmp_path: Path) -> Path:
    (tmp_path / "outputs" / "run_abc").mkdir(parents=True)
    (tmp_path / "outputs" / "run_abc" / "customers.csv").write_bytes(CSV)
    return tmp_path


@pytest.fixture()
def client(home: Path) -> TestClient:
    router, library = build_library_router(home, home / "outputs", node_auth=lambda: ("tok", "local"))
    library.center.threaded = False
    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    c.library = library  # type: ignore[attr-defined]
    return c


def upload(c: TestClient, name: str = "sales.csv", data: bytes = CSV, **form: str) -> dict:
    r = c.post(f"{BASE}/upload", files=[("files", (name, data, "text/csv"))], data=form)
    assert r.status_code == 200, r.text
    return r.json()["added"][0]


# ------------------------------------------------------------------------------------------ buckets and folders
def test_buckets_folders_and_the_old_api_still_works(client: TestClient) -> None:
    first = client.get(f"{BASE}/overview").json()
    assert [b["id"] for b in first["buckets"]][0] == "main"
    made = client.post(f"{BASE}/buckets", json={"name": "Patients", "description": "ward data"}).json()
    assert made["id"] == "patients"
    assert client.post(f"{BASE}/buckets", json={"name": "patients"}).status_code == 400  # same name twice
    assert client.post(f"{BASE}/folders", json={"bucket": "patients", "path": "raw/2024"}).status_code == 200
    obj = upload(client, bucket="patients", folder="raw/2024")
    assert obj["bucket"] == "patients" and obj["folder"] == "raw/2024" and obj["path"] == "patients/raw/2024/sales.csv"
    tree = {t["bucket"]: t["folders"] for t in client.get(f"{BASE}/overview").json()["tree"]}["patients"]
    assert [(f["path"], f["objects"]) for f in tree] == [("raw", 1), ("raw/2024", 1)]
    listed = client.get(f"{BASE}/objects", params={"bucket": "patients", "folder": "raw"}).json()["objects"]
    assert [o["id"] for o in listed] == [obj["id"]]
    assert client.get(f"{BASE}/objects", params={"bucket": "patients", "folder": "raw", "recursive": False}).json()["objects"] == []
    # a folder with something in it, and a bucket with something in it, cannot be dropped
    assert client.delete(f"{BASE}/folders", params={"bucket": "patients", "path": "raw"}).status_code == 400
    assert client.delete(f"{BASE}/buckets/patients").status_code == 400
    # the older routes list the same object, and vixana.load("name") finds it by name or by path
    old = {d["id"]: d for d in client.get("/api/studio/library/datasets").json()["datasets"]}
    assert old[obj["id"]]["bucket"] == "patients"
    lib: Library = client.library  # type: ignore[attr-defined]
    assert lib.find_dataset("local", "sales.csv") == obj["id"] == lib.find_dataset("local", "patients/raw/2024/sales.csv")
    assert len(lib.load("local", lib.find_dataset("local", "sales"))) == 4
    assert client.delete(f"{BASE}/buckets/patients", params={"move_to": "main"}).json()["moved"] == 1
    assert client.get(f"{BASE}/objects", params={"bucket": "main"}).json()["objects"][0]["id"] == obj["id"]


def test_folder_names_are_checked() -> None:
    assert folder_path("/a//b/") == "a/b"
    for bad in ("a/../b", "..", "x" * 61, "/".join("d" * 2 for _ in range(9))):
        with pytest.raises(LibraryError):
            folder_path(bad)


def test_move_copy_and_bulk_actions(client: TestClient) -> None:
    client.post(f"{BASE}/buckets", json={"name": "Archive"})
    a, b = upload(client, "a.csv"), upload(client, "b.csv")
    moved = client.post(f"{BASE}/bulk", json={"ids": [a["id"], b["id"]], "action": "move", "bucket": "archive",
                                              "folder": "old"}).json()
    assert moved["done"] == 2
    assert {o["path"] for o in client.get(f"{BASE}/objects", params={"bucket": "archive"}).json()["objects"]} == {
        "archive/old/a.csv", "archive/old/b.csv"}
    copied = client.post(f"{BASE}/bulk", json={"ids": [a["id"]], "action": "copy", "bucket": "archive",
                                               "folder": "old"}).json()
    assert copied["done"] == 1
    names = sorted(o["name"] for o in client.get(f"{BASE}/objects", params={"bucket": "archive"}).json()["objects"])
    assert names == ["a (copy).csv", "a.csv", "b.csv"]
    # moving onto a name that is taken fails for that object only
    c = upload(client, "a.csv")
    result = client.post(f"{BASE}/bulk", json={"ids": [c["id"], b["id"]], "action": "move", "bucket": "archive",
                                               "folder": "old"}).json()
    assert result["done"] == 1 and "already exists" in result["failed"][0]["error"]
    # tags and "keep forever" in bulk; a kept object is not deleted
    client.post(f"{BASE}/bulk", json={"ids": [a["id"], b["id"]], "action": "tag", "tags": ["Raw", "ward-3"]})
    got = client.get(f"{BASE}/objects", params={"tag": "raw"}).json()["objects"]
    assert {o["id"] for o in got} == {a["id"], b["id"]}
    client.post(f"{BASE}/bulk", json={"ids": [a["id"]], "action": "protect"})
    gone = client.post(f"{BASE}/bulk", json={"ids": [a["id"], b["id"]], "action": "delete"}).json()
    assert gone["done"] == 1 and "keep forever" in gone["failed"][0]["error"]
    assert client.post(f"{BASE}/bulk", json={"ids": [a["id"]], "action": "nope"}).status_code == 400


def test_found_files_are_listed_read_only_and_can_be_kept_into_a_bucket(client: TestClient) -> None:
    client.post(f"{BASE}/buckets", json={"name": "Lab"})
    found = client.get(f"{BASE}/objects", params={"bucket": "found"}).json()["objects"]
    assert [o["id"] for o in found] == ["found:run_abc/customers.csv"] and found[0]["kept"] is False
    assert client.patch(f"{BASE}/object", params={"id": found[0]["id"]}, json={"note": "x"}).status_code == 400
    r = client.post(f"{BASE}/bulk", json={"ids": [found[0]["id"]], "action": "keep", "bucket": "lab"}).json()
    assert r["done"] == 1
    kept = client.get(f"{BASE}/objects", params={"bucket": "lab"}).json()["objects"]
    assert kept[0]["source"] == "kept" and kept[0]["origin"] == "run_abc/customers.csv"


# ------------------------------------------------------------------------------------------ metadata and quality
def test_tags_note_and_the_quality_profile_on_upload(client: TestClient) -> None:
    messy = b"id,score,city\n1,5,A\n1,5,A\n2,,B\n3,,B\n4,,\n"
    obj = upload(client, "messy.csv", messy)
    assert obj["quality"]["duplicates"] == 1 and obj["quality"]["warnings"] >= 2
    detail = client.get(f"{BASE}/object", params={"id": obj["id"]}).json()
    prof = detail["profile"]
    assert prof["rows"] == 5 and prof["columns_count"] == 3 and prof["duplicates"] == 1
    cols = {c["name"]: c for c in prof["columns"]}
    assert cols["score"]["missing"] == 3 and cols["score"]["missing_pct"] == 60.0 and cols["score"]["kind"] == "number"
    assert cols["city"]["missing"] == 1
    assert any("duplicate" in w for w in prof["warnings"]) and any("score" in w for w in prof["warnings"])
    patched = client.patch(f"{BASE}/object", params={"id": obj["id"]},
                           json={"tags": ["Ward 3", "ward 3", " raw "], "note": "from the lab", "protected": True}).json()
    assert patched["tags"] == ["ward 3", "raw"] and patched["note"] == "from the lab" and patched["protected"]
    assert client.patch(f"{BASE}/object", params={"id": obj["id"]}, json={"name": " "}).status_code == 400


def test_profile_of_a_table() -> None:
    import pandas as pd

    p = profile_table(pd.DataFrame({"a": [1, 1, 2], "b": ["x", "x", "x"], "c": [None, 2.0, 1.0]}))
    assert p["rows"] == 3 and p["duplicates"] == 0 and p["missing_cells"] == 1 and p["complete_pct"] == 88.89
    assert [c["constant"] for c in p["columns"]] == [False, True, False]
    assert profile_table(pd.DataFrame({"a": []}))["warnings"] == ["The table has no rows."]


# ------------------------------------------------------------------------------------------ versions
def test_every_save_keeps_the_earlier_version_with_a_diff_and_a_restore(client: TestClient) -> None:
    lib: Library = client.library  # type: ignore[attr-defined]
    base = upload(client, "customers.csv")
    steps = [{"op": "delete_rows", "rows": [0]}]
    first = client.post("/api/studio/library/datasets/prepare/save",
                        json={"id": base["id"], "steps": steps, "name": "clean.csv"}).json()
    assert first["source"] == "prepared" and first["rows"] == 3 and first["version"] == 1
    second = client.post("/api/studio/library/datasets/prepare/save",
                         json={"id": base["id"], "steps": [{"op": "delete_rows", "rows": [0, 1]}], "name": "clean.csv"}).json()
    assert second["id"] == first["id"] and second["rows"] == 2 and second["version"] == 2  # same object, new version
    detail = client.get(f"{BASE}/object", params={"id": first["id"]}).json()
    assert [(v["n"], v["rows"]) for v in detail["version_list"]] == [(2, 2), (1, 3)]
    assert len(lib.load("local", first["id"])) == 2  # vixana.load gets the latest
    diff = client.get(f"{BASE}/versions/diff", params={"id": first["id"], "a": 1, "b": 2}).json()
    assert diff["rows"] == {"old": 3, "new": 2, "change": -1} and diff["values"]["rows_only_in_old"] == 1
    assert client.get(f"{BASE}/versions/preview", params={"id": first["id"], "n": 1}).json()["count"] == 3
    restored = client.post(f"{BASE}/versions/restore", params={"id": first["id"], "n": 1}).json()
    assert restored["version"] == 3 and restored["rows"] == 3
    after = client.get(f"{BASE}/object", params={"id": first["id"]}).json()
    assert [v["n"] for v in after["version_list"]] == [3, 2, 1]  # nothing was lost by restoring
    assert client.post(f"{BASE}/versions/restore", params={"id": first["id"], "n": 3}).status_code == 400
    assert client.delete(f"{BASE}/versions", params={"id": first["id"], "n": 3}).status_code == 400
    assert client.delete(f"{BASE}/versions", params={"id": first["id"], "n": 2}).json()["deleted"]
    # the earlier file is downloadable
    assert client.get(f"{BASE}/versions/download", params={"id": first["id"], "n": 1}).status_code == 200


def test_uploading_a_name_again_and_replacing_rows_make_versions_and_columns_diff(client: TestClient) -> None:
    obj = upload(client, "customers.csv")
    again = upload(client, "customers.csv", CSV2)
    assert again["id"] == obj["id"] and again["versioned"] and again["version"] == 2 and again["rows"] == 5
    d = client.get(f"{BASE}/versions/diff", params={"id": obj["id"], "a": 1}).json()
    assert d["columns"]["added"] == ["city"] and d["columns"]["removed"] == [] and d["rows"]["change"] == 1
    lib: Library = client.library  # type: ignore[attr-defined]
    lib.save_rows("local", "customers.csv", [{"age": 1, "plan": "x", "charge": 2, "city": "z"}], mode="append")
    assert client.get(f"{BASE}/object", params={"id": obj["id"]}).json()["version"] == 3
    assert len(lib.load("local", obj["id"])) == 6
    # deleting the object removes its old versions from disk too
    client.post(f"{BASE}/bulk", json={"ids": [obj["id"]], "action": "delete"})
    assert not (lib.datasets_dir("local") / "_versions" / obj["id"]).exists()


def test_table_diff_reports_retyped_columns() -> None:
    import pandas as pd

    d = table_diff(pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}), pd.DataFrame({"a": [1.5, 2.5], "c": [1, 2]}))
    assert d["columns"]["added"] == ["c"] and d["columns"]["removed"] == ["b"]
    assert d["columns"]["retyped"] == [{"name": "a", "old": "int64", "new": "float64"}]


# ------------------------------------------------------------------------------------------ search and usage
def test_search_names_tags_notes_and_column_names_and_usage(client: TestClient) -> None:
    client.post(f"{BASE}/buckets", json={"name": "Finance"})
    a = upload(client, "invoices.csv", b"amount,customer_id\n1,2\n", bucket="finance", tags="billing")
    b = upload(client, "weather.csv", b"temp,customer\n1,2\n")
    client.patch(f"{BASE}/object", params={"id": b["id"]}, json={"note": "daily readings from the roof"})
    hit = lambda q: {r["id"]: r for r in client.get(f"{BASE}/search", params={"q": q}).json()["results"]}  # noqa: E731
    assert set(hit("invoices")) == {a["id"]} and hit("invoices")[a["id"]]["matches"][0]["in"] == "name"
    assert set(hit("billing")) == {a["id"]}
    assert set(hit("customer_id")) == {a["id"]}
    assert set(hit("customer")) >= {a["id"], b["id"]}  # a column name of both
    assert set(hit("roof")) == {b["id"]}
    assert set(hit("customer roof")) == {b["id"]}  # every word has to match
    assert hit("nothing here") == {}
    use = client.get(f"{BASE}/usage").json()
    assert use["objects"] == 2 and {r["type"] for r in use["by_type"]} == {"csv"}
    assert {r["bucket"]: r["objects"] for r in use["by_bucket"]} == {"finance": 1, "main": 1}


# ------------------------------------------------------------------------------------------ share links
def test_a_share_link_is_read_only_expires_and_can_be_stopped(client: TestClient, home: Path) -> None:
    obj = upload(client)
    made = client.post(f"{BASE}/shares", json={"id": obj["id"], "hours": 1}).json()
    token = made["token"]
    assert made["path"] == f"/api/studio/library/share/{token}"
    r = client.get(made["path"])
    assert r.status_code == 200 and r.content == CSV
    assert client.get(made["path"], params={"view": "json"}).json()["count"] == 4
    assert client.delete(made["path"]).status_code in (404, 405)  # nothing but GET
    # the token itself is not stored
    assert token not in (home / "library" / "shares.json").read_text()
    # not from another machine, nor through a proxy
    assert client.get(made["path"], headers={"x-forwarded-for": "10.0.0.5"}).status_code == 403
    assert client.get("/api/studio/library/share/not-a-real-token-at-all").status_code == 404
    listed = client.get(f"{BASE}/shares").json()["shares"]
    assert listed[0]["uses"] == 2 and listed[0]["name"] == "sales.csv"
    assert client.delete(f"{BASE}/shares/{listed[0]['key']}").json()["revoked"]
    assert client.get(made["path"]).status_code == 404
    # a link to one earlier version keeps serving that version
    upload(client, "sales.csv", CSV2)
    v1 = client.post(f"{BASE}/shares", json={"id": obj["id"], "hours": 24, "version": 1}).json()
    assert client.get(v1["path"]).content == CSV
    assert client.post(f"{BASE}/shares", json={"id": obj["id"], "hours": 5}).status_code == 400
    # an expired link
    short = client.post(f"{BASE}/shares", json={"id": obj["id"], "hours": 1}).json()
    path = home / "library" / "shares.json"
    data = json.loads(path.read_text())
    for entry in data.values():
        entry["expires"] = time.time() - 5
    path.write_text(json.dumps(data))
    assert client.get(short["path"]).status_code == 404


def test_the_share_route_is_open_without_a_session_but_nothing_else_is() -> None:
    from backend.auth.router import SHARE_PATH, _public_hook

    assert SHARE_PATH.match("/studio/library/share/" + "a" * 32)
    get = {"type": "http", "method": "GET"}
    assert _public_hook(get, "/studio/library/share/" + "a" * 32)
    assert not _public_hook({"type": "http", "method": "POST"}, "/studio/library/share/" + "a" * 32)
    assert not _public_hook(get, "/studio/library/center/objects")
    assert not _public_hook(get, "/studio/library/datasets")


# ------------------------------------------------------------------------------------------ lifecycle
def test_lifecycle_clears_old_experiment_copies_and_never_kept_or_uploaded_ones(client: TestClient) -> None:
    lib: Library = client.library  # type: ignore[attr-defined]
    center = lib.center
    old = lib.keep("local", "found:run_abc/customers.csv")  # a copy of experiment data
    pinned = lib.add_file("local", "pinned.csv", CSV, source="kept", origin="run_abc/pinned.csv")
    uploaded = upload(client, "mine.csv")
    young = lib.add_file("local", "young.csv", CSV, source="kept", origin="run_abc/young.csv")
    center.update("local", pinned["id"], protected=True)
    for dataset_id in (old["id"], pinned["id"], uploaded["id"]):
        meta = center._meta("local", dataset_id)  # noqa: SLF001
        meta["created"] = time.time() - 40 * 86400
        center._write_meta("local", meta)  # noqa: SLF001
    assert client.put(f"{BASE}/lifecycle", json={"source": "upload", "older_than_days": 5}).status_code == 400
    assert client.put(f"{BASE}/lifecycle", json={"source": "experiment", "older_than_days": 0}).status_code == 400
    rule = client.put(f"{BASE}/lifecycle", json={"source": "experiment", "older_than_days": 30}).json()
    preview = client.get(f"{BASE}/lifecycle").json()["preview"]
    assert [c["id"] for c in preview["candidates"]] == [old["id"]] and preview["dry_run"]
    assert (lib.datasets_dir("local") / old["file"]).exists()  # a preview deletes nothing
    ran = client.post(f"{BASE}/lifecycle/run", params={"dry_run": False}).json()
    assert [c["id"] for c in ran["cleared"]] == [old["id"]]
    remaining = {o["id"] for o in client.get(f"{BASE}/objects").json()["objects"] if o["kept"]}
    assert remaining == {pinned["id"], uploaded["id"], young["id"]}
    assert any(e["kind"] == "lifecycle.cleared" for e in client.get(f"{BASE}/activity").json()["activity"])
    assert client.delete(f"{BASE}/lifecycle/{rule['id']}").json()["deleted"]
    # the run left the original experiment file alone
    assert (lib.outputs_dir / "run_abc" / "customers.csv").exists()


def test_a_disabled_rule_does_nothing_and_the_experiment_file_is_never_removed(client: TestClient, home: Path) -> None:
    lib: Library = client.library  # type: ignore[attr-defined]
    old = lib.keep("local", "found:run_abc/customers.csv")
    meta = lib.center._meta("local", old["id"])  # noqa: SLF001
    meta["created"] = time.time() - 90 * 86400
    lib.center._write_meta("local", meta)  # noqa: SLF001
    client.put(f"{BASE}/lifecycle", json={"source": "experiment", "older_than_days": 7, "enabled": False})
    assert client.post(f"{BASE}/lifecycle/run", params={"dry_run": False}).json()["cleared"] == []
    client.put(f"{BASE}/lifecycle", json={"id": client.get(f"{BASE}/lifecycle").json()["rules"][0]["id"],
                                          "source": "experiment", "older_than_days": 7, "enabled": True})
    assert len(client.post(f"{BASE}/lifecycle/run", params={"dry_run": False}).json()["cleared"]) == 1
    assert (home / "outputs" / "run_abc" / "customers.csv").exists()


# ------------------------------------------------------------------------------------------ events
def test_a_new_object_calls_a_webhook_or_readies_an_experiment(client: TestClient) -> None:
    lib: Library = client.library  # type: ignore[attr-defined]
    sent: list[tuple[str, dict]] = []
    lib.center.sender = lambda url, payload: (sent.append((url, payload)) or (True, "HTTP 200"))
    client.post(f"{BASE}/buckets", json={"name": "Inbox"})
    hook = client.put(f"{BASE}/events", json={"name": "to n8n", "bucket": "inbox", "pattern": "*.csv",
                                              "action": {"type": "webhook", "url": "http://127.0.0.1:5678/webhook/new-data"}})
    assert hook.status_code == 200, hook.text
    exp = client.put(f"{BASE}/events", json={"name": "train", "bucket": "inbox", "pattern": "train*",
                                             "on": ["created", "version"],
                                             "action": {"type": "experiment", "target": "churn", "minutes": 5}}).json()
    upload(client, "other.csv")  # another bucket: nothing
    assert sent == []
    obj = upload(client, "leads.csv", bucket="inbox")
    assert len(sent) == 1 and sent[0][0].endswith("/webhook/new-data")
    assert sent[0][1]["event"] == "created" and sent[0][1]["object"]["id"] == obj["id"]
    assert sent[0][1]["object"]["path"] == "inbox/leads.csv"
    upload(client, "train-2024.csv", bucket="inbox")
    upload(client, "train-2024.csv", CSV2, bucket="inbox")  # a new version fires the "version" rule
    log = client.get(f"{BASE}/events").json()["log"]
    experiments = [e for e in log if e["kind"] == "event.experiment"]
    assert len(experiments) == 2 and experiments[0]["status"] == "ready" and experiments[0]["target"] == "churn"
    assert [e["status"] for e in log if e["kind"] == "event.webhook"] == ["sent", "sent"]  # leads, train (created)
    assert client.delete(f"{BASE}/events/{exp['id']}").json()["deleted"]


def test_event_webhooks_are_local_and_a_failing_one_never_breaks_a_save(client: TestClient) -> None:
    for url in ("https://example.com/hook", "ftp://127.0.0.1/x", "not a url"):
        r = client.put(f"{BASE}/events", json={"action": {"type": "webhook", "url": url}})
        assert r.status_code == 400, url
    assert client.put(f"{BASE}/events", json={"action": {"type": "email"}}).status_code == 400
    lib: Library = client.library  # type: ignore[attr-defined]

    def boom(url: str, payload: dict) -> tuple[bool, str]:
        raise RuntimeError("n8n is not running")

    lib.center.sender = boom
    client.put(f"{BASE}/events", json={"action": {"type": "webhook", "url": "http://localhost:5678/webhook/x"}})
    obj = upload(client, "new.csv")  # still saved
    assert obj["name"] == "new.csv"
    assert any(e["kind"] == "event.error" for e in client.get(f"{BASE}/activity").json()["activity"])


# ------------------------------------------------------------------------------------------ agent access
def test_a_bucket_can_be_limited_to_some_agents(client: TestClient) -> None:
    lib: Library = client.library  # type: ignore[attr-defined]
    client.post(f"{BASE}/buckets", json={"name": "Private"})
    secret = upload(client, "salaries.csv", bucket="private")
    public = upload(client, "weather.csv")
    r = client.put(f"{BASE}/buckets/private/access", json={"agents": ["Claude", "vixana"]})
    assert r.json()["agents"] == ["claude-code", "vixana"]  # "Claude" is the id claude-code
    ids = lambda agent: {o["id"] for o in client.get(f"{BASE}/agents/{agent}/objects").json()["objects"]}  # noqa: E731
    assert ids("claude-code") >= {secret["id"], public["id"]}
    assert secret["id"] not in ids("codex") and public["id"] in ids("codex")
    assert client.get(f"{BASE}/agents/codex/can-read", params={"id": secret["id"]}).json() == {"allowed": False}
    assert client.get(f"{BASE}/agents/claude-code/can-read", params={"id": secret["id"]}).json() == {"allowed": True}
    assert [o["id"] for o in client.get(f"{BASE}/agents/codex/objects", params={"q": "salaries"}).json()["objects"]] == []
    # the library's own lookup refuses for that agent, and still serves the person and the allowed agent
    with pytest.raises(LibraryError, match="codex may not read"):
        lib.find_dataset("local", "salaries.csv", agent="codex")
    assert lib.find_dataset("local", "salaries.csv", agent="claude-code") == secret["id"]
    assert lib.find_dataset("local", "salaries.csv") == secret["id"]
    # open to every agent again
    assert client.put(f"{BASE}/buckets/private/access", json={"agents": None}).json()["agents"] is None
    assert secret["id"] in ids("codex")
    access = client.get(f"{BASE}/access").json()
    assert "codex" in access["agents"] and {b["id"] for b in access["buckets"]} == {"main", "private"}


# ------------------------------------------------------------------------------------------ in another process
def test_a_notebook_process_sees_the_same_buckets_and_versions(client: TestClient, home: Path) -> None:
    obj = upload(client, "sales.csv")
    client.post(f"{BASE}/buckets", json={"name": "Lab"})
    client.post(f"{BASE}/bulk", json={"ids": [obj["id"]], "action": "move", "bucket": "lab", "folder": "x"})
    other = Library(home, home / "outputs")  # what vixana.load does in a kernel
    assert other.find_dataset("local", "lab/x/sales.csv") == obj["id"]
    other.save_rows("local", "sales.csv", [{"age": 1, "plan": "z", "charge": 1}], mode="replace")
    assert client.get(f"{BASE}/object", params={"id": obj["id"]}).json()["version"] == 2
