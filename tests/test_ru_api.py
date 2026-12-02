import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.collectors.ru import collect_ru
from app.core.config import Settings
from app.main import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
CAPTURED_AT = datetime(2026, 11, 30, 13, 35, tzinfo=UTC)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _write_academic(data_dir: Path) -> None:
    fonte = {
        "source_id": "teste_publico",
        "url": "https://example.org/dados",
        "consultado_em": "2026-09-24T12:00:00Z",
    }
    datasets = {
        "campi": [{"id": "sede", "nome": "Câmpus Sede", "sigla": None, "fonte": fonte}],
        "centros": [{"id": "ctc", "nome": "Centro de Tecnologia", "sigla": "CTC", "fonte": fonte}],
        "departamentos": [
            {
                "id": "din",
                "nome": "Departamento de Informática",
                "sigla": "DIN",
                "centro_sigla": "CTC",
                "campus_id": "sede",
                "fonte": fonte,
            }
        ],
        "cursos": [
            {
                "id": "computacao-sede",
                "nome": "Ciência da Computação",
                "grau": "bacharelado",
                "modalidade": "presencial",
                "campus_id": "sede",
                "centro_sigla": "CTC",
                "departamento_sigla": "DIN",
                "fonte": fonte,
            }
        ],
    }
    for name, records in datasets.items():
        (data_dir / f"{name}.json").write_text(
            json.dumps(records, ensure_ascii=False), encoding="utf-8"
        )


def _write_ru(data_dir: Path, cardapio: bool = True, operacional: bool = True) -> None:
    cardapio_model, operacional_model = collect_ru(FIXTURE.read_text(encoding="utf-8"), CAPTURED_AT)
    directory = data_dir / "ru"
    directory.mkdir(parents=True, exist_ok=True)
    if cardapio:
        (directory / "cardapio.json").write_text(cardapio_model.model_dump_json(), encoding="utf-8")
    if operacional:
        (directory / "operacional.json").write_text(
            operacional_model.model_dump_json(), encoding="utf-8"
        )


def _app(data_dir: Path):
    return create_app(Settings(data_dir=data_dir))


@pytest.mark.anyio
async def test_ru_routes_with_both_snapshots(tmp_path: Path):
    _write_academic(tmp_path)
    _write_ru(tmp_path)

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ready"
            assert health.json()["ru"] == {"cardapio": "ready", "operacional": "ready"}

            ru = await client.get("/v1/ru")
            assert ru.status_code == 200
            body = ru.json()
            assert body["id"] == "ru"
            assert body["nome"] == "Restaurante Universitário"
            assert body["cardapio"]["periodo"] == {
                "inicio": "2026-11-30",
                "fim": "2026-12-04",
            }
            assert body["operacional"]["precos"][0]["valor_centavos"] == 390

            cardapio = await client.get("/v1/ru/cardapio")
            assert cardapio.status_code == 200
            assert len(cardapio.json()["dias"]) == 5
            assert cardapio.json()["fonte"]["source_id"] == "ru_uem"

            assert (await client.get("/v1/cursos")).status_code == 200


@pytest.mark.anyio
async def test_ru_missing_keeps_academic_api_available(tmp_path: Path):
    _write_academic(tmp_path)

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/v1/health")
            assert health.status_code == 200
            assert health.json()["ru"] == {
                "cardapio": "unavailable",
                "operacional": "unavailable",
            }

            ru = await client.get("/v1/ru")
            assert ru.status_code == 503
            assert ru.json()["error"]["code"] == "data_unavailable"

            cardapio = await client.get("/v1/ru/cardapio")
            assert cardapio.status_code == 503
            assert (await client.get("/v1/cursos")).status_code == 200


@pytest.mark.anyio
async def test_cardapio_works_without_operacional(tmp_path: Path):
    _write_academic(tmp_path)
    _write_ru(tmp_path, operacional=False)

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/v1/health")
            assert health.json()["ru"] == {
                "cardapio": "ready",
                "operacional": "unavailable",
            }
            assert (await client.get("/v1/ru")).status_code == 503
            cardapio = await client.get("/v1/ru/cardapio")
            assert cardapio.status_code == 200
            assert cardapio.json()["periodo"]["inicio"] == "2026-11-30"


@pytest.mark.anyio
async def test_operacional_alone_does_not_expose_resource(tmp_path: Path):
    _write_academic(tmp_path)
    _write_ru(tmp_path, cardapio=False)

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/v1/ru")).status_code == 503
            assert (await client.get("/v1/ru/cardapio")).status_code == 503


@pytest.mark.anyio
async def test_invalid_operacional_does_not_break_cardapio(tmp_path: Path):
    _write_academic(tmp_path)
    _write_ru(tmp_path)
    (tmp_path / "ru" / "operacional.json").write_text("{", encoding="utf-8")

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/v1/health")
            assert health.json()["ru"] == {
                "cardapio": "ready",
                "operacional": "unavailable",
            }
            assert (await client.get("/v1/ru")).status_code == 503
            assert (await client.get("/v1/ru/cardapio")).status_code == 200


@pytest.mark.anyio
async def test_ru_works_without_academic_snapshot(tmp_path: Path):
    _write_ru(tmp_path)

    app = _app(tmp_path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/v1/health")
            assert health.status_code == 503
            assert health.json()["status"] == "unavailable"
            assert health.json()["ru"] == {"cardapio": "ready", "operacional": "ready"}

            assert (await client.get("/v1/ru")).status_code == 200
            assert (await client.get("/v1/ru/cardapio")).status_code == 200
            assert (await client.get("/v1/cursos")).status_code == 503
