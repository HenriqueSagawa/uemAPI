from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

ORIGIN = "https://site-de-terceiro.example"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(tmp_path: Path):
    application = create_app(Settings(data_dir=tmp_path))

    @application.get("/falha")
    async def falha():
        raise RuntimeError("falha de teste")

    return application


@pytest.fixture
def client(app):
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("path", "status_code"),
    [
        ("/openapi.json", 200),
        ("/rota-inexistente", 404),
        ("/falha", 500),
        ("/v1/cursos", 503),
    ],
)
async def test_any_origin_can_read_responses_and_errors(client, path: str, status_code: int):
    async with client:
        response = await client.get(path, headers={"Origin": ORIGIN})
    assert response.status_code == status_code
    assert response.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in response.headers


async def _preflight(client: AsyncClient, method: str):
    async with client:
        return await client.options(
            "/v1/cursos",
            headers={"Origin": ORIGIN, "Access-Control-Request-Method": method},
        )


@pytest.mark.anyio
async def test_preflight_allows_get(client):
    response = await _preflight(client, "GET")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-methods"] == "GET"


@pytest.mark.anyio
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_preflight_rejects_write_methods(client, method: str):
    response = await _preflight(client, method)
    assert response.status_code == 400
    assert response.headers["access-control-allow-methods"] == "GET"
