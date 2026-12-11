"""Serialização determinística, impressão digital e escrita atômica do RU."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from app.schemas.ru import Cardapio, Operacional

RU_PARTS = ("cardapio", "operacional")
RU_MODELS = {"cardapio": Cardapio, "operacional": Operacional}
RU_FILENAMES = {"cardapio": "cardapio.json", "operacional": "operacional.json"}

RuModel = Cardapio | Operacional


def _payload(part: str, model: RuModel) -> dict:
    if part == "cardapio" and isinstance(model, Cardapio):
        return model.model_dump(mode="json")
    if part == "operacional" and isinstance(model, Operacional):
        return model.model_dump(mode="json")
    raise ValueError(f"modelo incompatível com a parte do RU: {part}")


def serialize_ru(part: str, model: RuModel) -> str:
    """Serializa a parte do RU na ordem do schema, com quebra de linha final."""
    return json.dumps(_payload(part, model), ensure_ascii=False, indent=2) + "\n"


def fingerprint_ru(part: str, model: RuModel) -> str:
    """Calcula a impressão estável usada para vincular prévia, decisão e dado."""
    canonical = json.dumps(
        _payload(part, model),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def write_ru(models: dict[str, RuModel], data_dir: Path) -> None:
    """Valida o texto final e substitui apenas as partes informadas do RU."""
    texts = {}
    for part, model in models.items():
        if part not in RU_MODELS:
            raise ValueError(f"parte desconhecida do RU: {part}")
        text = serialize_ru(part, model)
        RU_MODELS[part].model_validate(json.loads(text))
        texts[RU_FILENAMES[part]] = text

    target = data_dir / "ru"
    target.mkdir(parents=True, exist_ok=True)
    staging = target / f".ru-{os.getpid()}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    try:
        for filename, text in texts.items():
            (staging / filename).write_text(text, encoding="utf-8")
        for filename in texts:
            os.replace(staging / filename, target / filename)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
