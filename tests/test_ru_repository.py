import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.collectors.ru import collect_ru
from app.services.ru_repository import (
    RuDataError,
    load_ru_cardapio,
    load_ru_operacional,
)

FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
CAPTURED_AT = datetime(2026, 11, 30, 13, 35, tzinfo=UTC)


def _payloads() -> tuple[dict, dict]:
    cardapio, operacional = collect_ru(FIXTURE.read_text(encoding="utf-8"), CAPTURED_AT)
    return cardapio.model_dump(mode="json"), operacional.model_dump(mode="json")


def _write(data_dir: Path, name: str, payload: dict) -> Path:
    directory = data_dir / "ru"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_loads_cardapio_and_operacional(tmp_path: Path):
    cardapio_data, operacional_data = _payloads()
    _write(tmp_path, "cardapio.json", cardapio_data)
    _write(tmp_path, "operacional.json", operacional_data)

    cardapio = load_ru_cardapio(tmp_path)
    operacional = load_ru_operacional(tmp_path)

    assert cardapio.periodo.inicio.isoformat() == "2026-11-30"
    assert len(cardapio.dias) == 5
    assert [preco.id for preco in operacional.precos][0] == "alunos"
    assert operacional.contatos.emails == ["sec-ru@exemplo.test", "compras-ru@exemplo.test"]


def test_missing_cardapio_is_rejected(tmp_path: Path):
    _, operacional_data = _payloads()
    _write(tmp_path, "operacional.json", operacional_data)

    with pytest.raises(RuDataError, match="cardapio.json"):
        load_ru_cardapio(tmp_path)


def test_missing_operacional_is_rejected(tmp_path: Path):
    cardapio_data, _ = _payloads()
    _write(tmp_path, "cardapio.json", cardapio_data)

    with pytest.raises(RuDataError, match="operacional.json"):
        load_ru_operacional(tmp_path)


def test_invalid_json_is_rejected(tmp_path: Path):
    path = tmp_path / "ru" / "cardapio.json"
    path.parent.mkdir()
    path.write_text("{", encoding="utf-8")

    with pytest.raises(RuDataError, match="arquivo ausente ou inválido"):
        load_ru_cardapio(tmp_path)


def test_extra_field_is_rejected(tmp_path: Path):
    cardapio_data, _ = _payloads()
    cardapio_data["campo_extra"] = "não permitido"
    _write(tmp_path, "cardapio.json", cardapio_data)

    with pytest.raises(RuDataError, match="conteúdo inválido"):
        load_ru_cardapio(tmp_path)


def test_duplicate_price_is_rejected(tmp_path: Path):
    _, operacional_data = _payloads()
    operacional_data["precos"].append(dict(operacional_data["precos"][0]))
    _write(tmp_path, "operacional.json", operacional_data)

    with pytest.raises(RuDataError, match="preço duplicado"):
        load_ru_operacional(tmp_path)


def test_duplicate_hour_is_rejected(tmp_path: Path):
    _, operacional_data = _payloads()
    operacional_data["horarios"]["administrativo"][1]["id"] = "manha"
    _write(tmp_path, "operacional.json", operacional_data)

    with pytest.raises(RuDataError, match="horário de administrativo duplicado"):
        load_ru_operacional(tmp_path)


def test_duplicate_phone_is_rejected(tmp_path: Path):
    _, operacional_data = _payloads()
    operacional_data["contatos"]["telefones"].append("(44) 3000-0000")
    _write(tmp_path, "operacional.json", operacional_data)

    with pytest.raises(RuDataError, match="telefone de contato duplicado"):
        load_ru_operacional(tmp_path)


def test_invalid_week_is_rejected(tmp_path: Path):
    cardapio_data, _ = _payloads()
    last = dict(cardapio_data["dias"][-1])
    last["data"] = "2026-12-08"
    cardapio_data["dias"] = [cardapio_data["dias"][0], last]
    cardapio_data["periodo"] = {"inicio": "2026-11-30", "fim": "2026-12-08"}
    _write(tmp_path, "cardapio.json", cardapio_data)

    with pytest.raises(RuDataError, match="conteúdo inválido"):
        load_ru_cardapio(tmp_path)
