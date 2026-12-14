"""Deploy through Coolify (backend/deploy): the connection is kept private, a public and a private repository are
deployed with the right calls, and errors are said plainly. Coolify and GitHub are faked."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend.deploy import coolify
from backend.deploy.coolify import Deploy, DeployError


def make(tmp_path: Path, monkeypatch, files: str = "main.py\n"):
    calls: list[tuple[str, str, dict]] = []
    gh: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "coolify.example.com"
        if request.headers["authorization"] != "Bearer secret-token":
            return httpx.Response(401, json={"message": "Unauthenticated"})
        path = request.url.path.removeprefix("/api/v1")
        body = json.loads(request.content) if request.content else dict(request.url.params)
        calls.append((request.method, path, body))
        if path == "/version":
            return httpx.Response(200, text="v4.1.0")
        if path == "/deploy":
            return httpx.Response(200, json={"deployments": [{"deployment_uuid": "dep-1234", "message": "queued"}]})
        if path.startswith("/deployments/"):
            return httpx.Response(200, json={"status": "finished", "logs": json.dumps([{"output": "built"}, {"output": "x", "hidden": True}])})
        if path == "/applications/app-1234":
            return httpx.Response(200, json={"fqdn": "https://a.example.com", "status": "running"})
        return httpx.Response(201, json={"uuid": {"/projects": "proj-1234", "/security/keys": "key-1234"}.get(path, "app-1234")})

    def run(argv, **kw):
        if argv[0] == "ssh-keygen":
            key = Path(argv[-1])
            key.write_text("PRIVATE")
            key.with_suffix(".pub").write_text("PUBLIC")
        else:
            gh.append(argv[1:])
        return SimpleNamespace(returncode=0, stdout=files if "contents" in " ".join(argv) else "octo\n", stderr="")

    monkeypatch.setattr(coolify.shutil, "which", lambda name: "/usr/bin/gh")
    return Deploy(tmp_path, transport=httpx.MockTransport(handler), run=run), calls, gh


def test_connection_is_private_and_checked(tmp_path, monkeypatch) -> None:
    deploy, _, _ = make(tmp_path, monkeypatch)
    with pytest.raises(DeployError, match="refused the token"):
        deploy.connect("https://coolify.example.com", "wrong")
    assert not deploy.path.exists()
    with pytest.raises(DeployError, match="looks like"):
        deploy.connect("file:///etc", "x")
    out = deploy.connect("https://coolify.example.com/", "secret-token")
    assert out["connected"] and out["version"] == "v4.1.0" and "secret" not in json.dumps(out)
    assert stat.S_IMODE(deploy.path.stat().st_mode) == 0o600
    assert not deploy.disconnect()["connected"]


def test_public_repository_uses_nixpacks(tmp_path, monkeypatch) -> None:
    deploy, calls, gh = make(tmp_path, monkeypatch)
    deploy.connect("https://coolify.example.com", "secret-token")
    out = deploy.deploy(repo="octo/Shop", branch="main", server="srv-1234", port=8000)
    assert out["deployment"] == "dep-1234" and out["build_pack"] == "nixpacks"
    method, path, body = next(c for c in calls if c[1] == "/applications/public")
    assert body["git_repository"] == "https://github.com/octo/Shop" and body["ports_exposes"] == "8000"
    assert body["project_uuid"] == "proj-1234"
    assert not any("deploy-key" in c for c in gh)
    seen = deploy.progress("dep-1234", "app-1234")
    assert seen == {"status": "finished", "log": ["built"], "url": "https://a.example.com", "app_status": "running"}
    for bad in ({"repo": "x; rm", "branch": "main"}, {"repo": "a/b", "branch": "-x"}, {"repo": "a/b", "branch": "a..b"}):
        with pytest.raises(DeployError):
            deploy.deploy(server="srv-1234", **bad)


def test_private_repository_gets_a_deploy_key(tmp_path, monkeypatch) -> None:
    deploy, calls, gh = make(tmp_path, monkeypatch, files="Dockerfile\napp.py\n")
    deploy.connect("https://coolify.example.com", "secret-token")
    out = deploy.deploy(repo="octo/shop", branch="main", server="srv-1234", project="proj-9999", private=True)
    assert out["build_pack"] == "dockerfile"
    assert next(c for c in calls if c[1] == "/security/keys")[2]["private_key"] == "PRIVATE"
    body = next(c for c in calls if c[1] == "/applications/private-deploy-key")[2]
    assert body["git_repository"] == "git@github.com:octo/shop.git" and body["private_key_uuid"] == "key-1234"
    added = next(a for a in gh if a[:3] == ["repo", "deploy-key", "add"])
    assert added[3].endswith(".pub") and "--allow-write" not in added
    assert not Path(added[3]).exists()  # nothing of the key stays here


def test_the_door_to_coolify() -> None:
    """The real Coolify behind a local address: its cookies work there, Vixana's never leave, other sites are refused."""
    import asyncio

    from backend.deploy.gateway import Gateway

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/":
            return httpx.Response(302, headers={"location": "https://c.example.com/login"})
        return httpx.Response(200, headers=[("content-type", "text/html"), ("x-frame-options", "DENY"),
                                            ("set-cookie", "s=1; path=/; secure; httponly; domain=c.example.com")],
                              text='<a href="https://c.example.com/x">{"u":"https:\\/\\/c.example.com\\/y"}</a>')

    door = Gateway("https://c.example.com", "http://127.0.0.1:47322", transport=httpx.MockTransport(handler))

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=door), base_url="http://127.0.0.1:47322") as c:
            r = await c.get("/")
            assert r.headers["location"] == "http://127.0.0.1:47322/login"
            r = await c.get("/login", headers={"cookie": "vixana_session=a; n8n-auth=b; s=1",
                                               "origin": "http://127.0.0.1:47322"})
            assert "x-frame-options" not in r.headers
            assert r.headers["set-cookie"] == "s=1; path=/; httponly"
            assert "c.example.com" not in r.text
            assert seen[-1].headers["cookie"] == "s=1" and seen[-1].headers["origin"] == "https://c.example.com"
            assert seen[-1].headers["host"] == "c.example.com"
            assert (await c.get("/", headers={"origin": "http://127.0.0.1:3000"})).status_code == 403
            assert (await c.get("/", headers={"host": "evil.example"})).status_code == 403

    asyncio.run(go())
