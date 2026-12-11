from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.collectors.ru import collect_ru
from app.schemas.ru import Cardapio, Operacional, Ru

FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
CAPTURED_AT = datetime(2026, 11, 30, 13, 35, tzinfo=UTC)


@pytest.fixture()
def payloads() -> tuple[dict, dict]:
    cardapio, operacional = collect_ru(FIXTURE.read_text(encoding="utf-8"), CAPTURED_AT)
    return (
        cardapio.model_dump(mode="json"),
        operacional.model_dump(mode="json"),
    )


def test_complete_payload_is_valid(payloads):
    cardapio_data, operacional_data = payloads
    ru = Ru(
        nome="Restaurante Universitário",
        cardapio=Cardapio.model_validate(cardapio_data),
        operacional=Operacional.model_validate(operacional_data),
    )

    assert ru.id == "ru"
    assert ru.cardapio.dias[0].data.isoformat() == "2026-11-30"


def test_rejects_extra_fields(payloads):
    cardapio_data, _ = payloads
    cardapio_data["extra"] = "não permitido"

    with pytest.raises(ValidationError, match="extra_forbidden"):
        Cardapio.model_validate(cardapio_data)


def test_rejects_invalid_time_format(payloads):
    _, operacional_data = payloads
    operacional_data["horarios"]["refeicoes"][0]["inicio"] = "6:40"

    with pytest.raises(ValidationError, match="inicio"):
        Operacional.model_validate(operacional_data)


def test_rejects_time_outside_day(payloads):
    _, operacional_data = payloads
    operacional_data["horarios"]["refeicoes"][0]["fim"] = "25:00"

    with pytest.raises(ValidationError, match="fim"):
        Operacional.model_validate(operacional_data)


def test_rejects_reversed_time(payloads):
    _, operacional_data = payloads
    operacional_data["horarios"]["refeicoes"][0]["inicio"] = "08:00"
    operacional_data["horarios"]["refeicoes"][0]["fim"] = "07:00"

    with pytest.raises(ValidationError, match="horário inicial"):
        Operacional.model_validate(operacional_data)


def test_rejects_inconsistent_period(payloads):
    cardapio_data, _ = payloads
    cardapio_data["periodo"]["fim"] = "2026-12-05"

    with pytest.raises(ValidationError, match="período divergente"):
        Cardapio.model_validate(cardapio_data)


def test_rejects_unsorted_days(payloads):
    cardapio_data, _ = payloads
    cardapio_data["dias"] = list(reversed(cardapio_data["dias"]))

    with pytest.raises(ValidationError, match="fora de ordem"):
        Cardapio.model_validate(cardapio_data)


def test_rejects_negative_price(payloads):
    _, operacional_data = payloads
    operacional_data["precos"][0]["valor_centavos"] = -1

    with pytest.raises(ValidationError, match="greater_than_equal"):
        Operacional.model_validate(operacional_data)


def test_rejects_duplicate_payment_forms(payloads):
    _, operacional_data = payloads
    operacional_data["pagamento"]["formas"].append(
        deepcopy(operacional_data["pagamento"]["formas"][0])
    )

    with pytest.raises(ValidationError, match="formas de pagamento duplicadas"):
        Operacional.model_validate(operacional_data)


def test_rejects_invalid_email(payloads):
    _, operacional_data = payloads
    operacional_data["contatos"]["emails"] = ["sem-arroba"]

    with pytest.raises(ValidationError, match="e-mail inválido"):
        Operacional.model_validate(operacional_data)


def test_rejects_weekend_menu(payloads):
    cardapio_data, _ = payloads
    cardapio_data["dias"] = [
        {
            "data": "2026-12-05",
            "dia_semana": "sábado",
            "rotulo_origem": "05/12",
            "tradicional": ["Prato"],
            "vegetariano": ["Prato"],
        }
    ]
    cardapio_data["periodo"] = {"inicio": "2026-12-05", "fim": "2026-12-05"}

    with pytest.raises(ValidationError, match="fim de semana"):
        Cardapio.model_validate(cardapio_data)
