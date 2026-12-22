"""Vínculos entre cursos e centros comprovados por fonte oficial."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.pipeline.io import read_json

ENTRY_KEYS = {"campus_id", "url_detalhe", "id", "centro_sigla", "evidencias"}
EVIDENCE_KEYS = ("source_id", "url", "localizacao", "trecho")


class VinculoError(ValueError):
    """O registro de vínculos está inválido ou sem evidência."""


@dataclass(frozen=True)
class VinculoCentro:
    curso_id: str
    centro_sigla: str


def _filled(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_evidence(evidencias: Any, curso_id: str) -> None:
    if not isinstance(evidencias, list) or not evidencias:
        raise VinculoError(f"vínculo sem evidência: {curso_id}")
    for item in evidencias:
        if (
            not isinstance(item, dict)
            or set(item) != set(EVIDENCE_KEYS)
            or not all(_filled(item[field]) for field in EVIDENCE_KEYS)
            or not item["url"].startswith(("https://", "http://"))
        ):
            raise VinculoError(f"evidência inválida no vínculo: {curso_id}")


def load_vinculos(path: Path) -> dict[str, VinculoCentro]:
    """Carrega os vínculos por câmpus e URL de detalhe, exigindo evidência em cada um."""
    raw = read_json(path)
    if not isinstance(raw, dict) or raw.get("versao") != 1:
        raise VinculoError("registro de vínculos de cursos inválido")
    entries = raw.get("cursos")
    if not isinstance(entries, list) or not entries:
        raise VinculoError("registro de vínculos de cursos sem entradas")
    vinculos: dict[str, VinculoCentro] = {}
    for item in entries:
        if not isinstance(item, dict) or set(item) != ENTRY_KEYS:
            raise VinculoError("entrada inválida no registro de vínculos de cursos")
        if not all(_filled(item[field]) for field in ENTRY_KEYS - {"evidencias"}):
            raise VinculoError("campo vazio no registro de vínculos de cursos")
        _check_evidence(item["evidencias"], item["id"])
        key = f"{item['campus_id']}|{item['url_detalhe']}"
        if key in vinculos:
            raise VinculoError(f"curso repetido no registro de vínculos: {key}")
        vinculos[key] = VinculoCentro(item["id"], item["centro_sigla"])
    return vinculos
