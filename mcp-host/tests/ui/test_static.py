import httpx
import pytest
import pytest_asyncio

from mcp_host import main

ORIGIN = "http://127.0.0.1:8000"
ASSETS = {
    "app.js": "text/javascript",
    "api.js": "text/javascript",
    "chat.js": "text/javascript",
    "traces.js": "text/javascript",
    "traces.css": "text/css",
    "scenarios.js": "text/javascript",
    "advisor.js": "text/javascript",
    "styles.css": "text/css",
    "mark.svg": "image/svg+xml",
    "cards.svg": "image/svg+xml",
}
PRIVATE_MARKER = "private-evidence-fixture"


@pytest.fixture
def ui(tmp_path, monkeypatch):
    directory = tmp_path / "ui"
    assets = directory / "assets"
    assets.mkdir(parents=True)
    (directory / "index.html").write_bytes(b"<!doctype html><title>Asesor</title>")
    for name in ASSETS:
        (assets / name).write_bytes(name.encode())
    (assets / "private.json").write_bytes(PRIVATE_MARKER.encode())
    (directory / "private.json").write_bytes(PRIVATE_MARKER.encode())
    monkeypatch.setattr(main, "UI_DIRECTORY", directory)
    return directory


@pytest_asyncio.fixture
async def client(ui, monkeypatch):
    monkeypatch.setenv("APP_PROFILE", "test")
    monkeypatch.setenv("HOST_HTTP__HOST", "127.0.0.1")
    monkeypatch.setenv("HOST_HTTP__PORT", "8000")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.create_app()), base_url=ORIGIN
    ) as browser:
        yield browser


def expect_error(response, status, code):
    assert response.status_code == status
    assert response.json() == {"code": code}
    assert response.headers["cache-control"] == "no-store"
    assert PRIVATE_MARKER not in response.text


@pytest.mark.asyncio
async def test_static_routes_serve_only_local_files_with_security_headers(client, ui):
    public_files = {"/": ("index.html", "text/html")}
    public_files.update(
        (f"/assets/{name}", (f"assets/{name}", mime)) for name, mime in ASSETS.items()
    )
    for url, (filename, mime) in public_files.items():
        response = await client.get(url)
        assert response.status_code == 200
        assert response.content == (ui / filename).read_bytes()
        assert response.headers["content-type"].split(";")[0] == mime
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert "set-cookie" not in response.headers
        csp = response.headers["content-security-policy"]
        assert set(csp.split("; ")) == {
            "default-src 'none'", "script-src 'self'", "style-src 'self'",
            "img-src 'self'", "connect-src 'self'", "base-uri 'none'",
            "form-action 'self'", "frame-ancestors 'none'",
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/assets/app.js"])
async def test_static_routes_require_exact_host_and_origin_and_reject_input(client, path):
    assert (await client.get(path, headers={"Origin": ORIGIN})).status_code == 200
    for headers in (
        {"Host": "other:8000"},
        [("Host", "127.0.0.1:8000"), ("Host", "127.0.0.1:8000")],
        {"Origin": "null"},
        {"Origin": ORIGIN + ".bad"},
        [("Origin", ORIGIN), ("Origin", ORIGIN)],
    ):
        expect_error(await client.get(path, headers=headers), 403, "csrf_failed")
    for query in ("?v=1", "?&&"):
        expect_error(await client.get(path + query), 422, "invalid_input")
    expect_error(await client.request("GET", path, content=b"{}"), 422, "invalid_input")
    expect_error(await client.post(path), 422, "invalid_input")


@pytest.mark.asyncio
async def test_static_paths_reject_aliases_and_private_content(client):
    for path in (
        "/assets", "/assets/", "/assets/app.js/", "/assets/APP.JS", "/assets/app.js:private",
        "/index.html", "/private.json", "/assets/private.json", "/assets/index.html",
        "/assets/%61pp.js", "/%2f", "/assets/%2e%2e/private.json",
        "/assets/%2e%2e%5cprivate.json", "/assets/%252e%252e%252fprivate.json",
    ):
        expect_error(await client.get(path), 404, "not_found")
    expect_error(await client.get("/api/advisor/cases/c1"), 401, "invalid_credentials")


@pytest.mark.asyncio
async def test_missing_ui_files_fail_closed(client, ui):
    (ui / "index.html").unlink()
    (ui / "assets" / "app.js").unlink()
    (ui / "assets" / "app.js").mkdir()
    expect_error(await client.get("/"), 404, "not_found")
    expect_error(await client.get("/assets/app.js"), 404, "not_found")


def test_public_bundle_contains_no_case_data():
    directory = main.UI_DIRECTORY
    assert main.ASSET_TYPES == ASSETS
    files = [directory / "index.html", *(directory / "assets" / name for name in ASSETS)]
    for asset in files:
        content = asset.read_text(encoding="utf-8")
        for marker in ("MOV-1002", "MOV-1007", "REC-0001", "EXT-0001", "Electro Perú",
                       "ATT-01", "4521", "18:25:08", "FRAUD_ADVISOR_PASSWORD"):
            assert marker not in content, (asset.name, marker)
