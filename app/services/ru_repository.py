"""Carregamento e validação dos snapshots independentes do RU."""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.schemas.ru import Cardapio, Operacional

Model = TypeVar("Model", bound=BaseModel)


class RuDataError(Exception):
    """O snapshot do RU está ausente, inválido ou inconsistente."""


def _unique(values: Iterable[str], label: str) -> None:
    items = list(values)
    if len(items) != len(set(items)):
        raise RuDataError(f"{label} duplicado")


def _load_file(path: Path, model: type[Model]) -> Model:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuDataError(f"{path.name}: arquivo ausente ou inválido") from exc
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise RuDataError(f"{path.name}: conteúdo inválido") from exc


def _validate_operacional(operacional: Operacional) -> None:
    _unique((preco.id for preco in operacional.precos), "preço")
    _unique(
        (exigencia.publico for exigencia in operacional.identificacao.exigencias),
        "público da identificação",
    )
    for group in ("refeicoes", "venda_tickets", "almoxarifado", "administrativo"):
        _unique(
            (horario.id for horario in getattr(operacional.horarios, group)),
            f"horário de {group}",
        )
    _unique(
        (horario.id for horario in operacional.fornecedores.entrega.horarios),
        "horário de entrega",
    )
    _unique(operacional.contatos.telefones, "telefone de contato")


def load_ru_cardapio(data_dir: Path) -> Cardapio:
    """Lê o cardápio semanal publicado; qualquer falha impede o uso do arquivo."""
    return _load_file(data_dir / "ru" / "cardapio.json", Cardapio)


def load_ru_operacional(data_dir: Path) -> Operacional:
    """Lê as informações operacionais revisadas, com verificação de unicidade."""
    operacional = _load_file(data_dir / "ru" / "operacional.json", Operacional)
    _validate_operacional(operacional)
    return operacional
