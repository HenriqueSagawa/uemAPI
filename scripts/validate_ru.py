"""Valida o snapshot do RU, as decisões de revisão e a aprovação de publicação."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402

from app.collectors.ru import SOURCE_URL  # noqa: E402
from app.pipeline.ru import RU_MODELS, RU_PARTS, fingerprint_ru  # noqa: E402
from app.schemas.ru import Cardapio, Operacional  # noqa: E402
from app.services.ru_repository import (  # noqa: E402
    RuDataError,
    load_ru_cardapio,
    load_ru_operacional,
)
from scripts.validate_sources import SourceError, load_registry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "ru_uem"
INPUT_KEYS = {"versao", "cardapio", "operacional"}
ENTRY_KEYS = {"previa", "decisao"}
PREVIEW_KEYS = {"modo", "publicavel", "entrada", "proveniencia", "cardapio", "operacional"}
DECISION_KEYS = {
    "versao",
    "tipo",
    "decisao",
    "automatico",
    "justificativa",
    "evidencias",
    "data_decisao",
    "impressao",
}
APPROVAL_KEYS = {
    "versao",
    "publicacao",
    "aprovado_por",
    "data_aprovacao",
    "escopo",
    "campos_auto_atualizaveis",
    "campos_com_revisao_manual",
    "revisar_em",
    "limitacoes",
}
OPERATIONAL_FIELDS = (
    "horarios",
    "precos",
    "pagamento",
    "identificacao",
    "fornecedores",
    "endereco",
    "contatos",
)
IMPRESSAO = re.compile(r"^[a-f0-9]{64}$")


class RuValidationError(ValueError):
    """O snapshot do RU, as decisões ou a aprovação estão inconsistentes."""


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuValidationError(f"não foi possível ler JSON: {path}") from exc


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RuValidationError(f"{field} ausente")
    return value


def _time(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise RuValidationError(f"{field} inválido")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuValidationError(f"{field} inválido") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RuValidationError(f"{field} sem fuso horário")
    return parsed


def _date(value: Any, field: str) -> date:
    if not isinstance(value, str):
        raise RuValidationError(f"{field} ausente")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise RuValidationError(f"{field} precisa ser AAAA-MM-DD") from exc


def _resolve(base: Path, value: Any, field: str) -> Path:
    _text(value, field)
    if Path(value).is_absolute():
        raise RuValidationError(f"{field} precisa ser relativo ao manifesto")
    path = (base / value).resolve()
    if not path.is_file():
        raise RuValidationError(f"{field} não encontrado: {value}")
    return path


def load_ru_inputs(path: Path) -> dict[str, dict[str, Path]]:
    """Carrega o manifesto que liga cada parte do RU à prévia e à decisão."""
    raw = _read_json(path)
    if not isinstance(raw, dict) or set(raw) != INPUT_KEYS:
        raise RuValidationError("manifesto do RU inválido")
    if raw.get("versao") != 1:
        raise RuValidationError("versão do manifesto do RU inválida")
    base = path.parent
    inputs: dict[str, dict[str, Path]] = {}
    for part in RU_PARTS:
        entry = raw.get(part)
        if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
            raise RuValidationError(f"entrada inválida no manifesto do RU: {part}")
        inputs[part] = {
            "previa": _resolve(base, entry["previa"], f"{part}.previa"),
            "decisao": _resolve(base, entry["decisao"], f"{part}.decisao"),
        }
    return inputs


def load_ru_preview(path: Path, part: str) -> Cardapio | Operacional:
    raw = _read_json(path)
    if not isinstance(raw, dict) or set(raw) != PREVIEW_KEYS:
        raise RuValidationError(f"prévia inválida: {path.name}")
    if raw.get("modo") != "previa" or raw.get("publicavel") is not False:
        raise RuValidationError(f"prévia não identificada como candidata: {path.name}")
    if not isinstance(raw.get("proveniencia"), dict):
        raise RuValidationError(f"proveniência ausente na prévia: {path.name}")
    _text(raw.get("entrada"), f"entrada da prévia {path.name}")
    try:
        return RU_MODELS[part].model_validate(raw.get(part))
    except ValidationError as exc:
        raise RuValidationError(f"conteúdo inválido na prévia: {path.name}") from exc


def load_ru_decision(path: Path, part: str) -> dict[str, Any]:
    raw = _read_json(path)
    if not isinstance(raw, dict) or set(raw) != DECISION_KEYS:
        raise RuValidationError(f"decisão inválida: {path.name}")
    if raw.get("versao") != 1 or raw.get("tipo") != part:
        raise RuValidationError(f"decisão de tipo ou versão inválida: {path.name}")
    if raw.get("decisao") not in {"aprovado", "rejeitado", "pendente"}:
        raise RuValidationError(f"decisão desconhecida: {path.name}")
    if not isinstance(raw.get("automatico"), bool):
        raise RuValidationError(f"campo automatico inválido: {path.name}")
    _text(raw.get("justificativa"), f"justificativa da decisão {path.name}")
    evidencias = raw.get("evidencias")
    if (
        not isinstance(evidencias, list)
        or not evidencias
        or any(not isinstance(item, str) or not item.strip() for item in evidencias)
    ):
        raise RuValidationError(f"evidências ausentes: {path.name}")
    impressao = raw.get("impressao")
    if not isinstance(impressao, str) or IMPRESSAO.fullmatch(impressao) is None:
        raise RuValidationError(f"impressão inválida: {path.name}")
    if raw.get("data_decisao") is not None:
        _time(raw["data_decisao"], f"data_decisao de {path.name}")
    return raw


def load_ru_approval(path: Path) -> dict[str, Any]:
    raw = _read_json(path)
    if not isinstance(raw, dict) or set(raw) != APPROVAL_KEYS:
        raise RuValidationError("registro de aprovação do RU inválido")
    if raw.get("versao") != 1:
        raise RuValidationError("versão da aprovação do RU inválida")
    for field in ("publicacao", "aprovado_por", "escopo"):
        _text(raw.get(field), field)
    _date(raw.get("data_aprovacao"), "data_aprovacao")
    _date(raw.get("revisar_em"), "revisar_em")
    auto = raw.get("campos_auto_atualizaveis")
    if not isinstance(auto, list) or set(auto) != {"cardapio"} or len(auto) != 1:
        raise RuValidationError("campos_auto_atualizaveis deve conter apenas cardapio")
    manual = raw.get("campos_com_revisao_manual")
    if (
        not isinstance(manual, list)
        or len(set(manual)) != len(manual)
        or set(manual) != set(OPERATIONAL_FIELDS)
    ):
        raise RuValidationError("campos_com_revisao_manual não cobre o operacional")
    limitacoes = raw.get("limitacoes")
    if (
        not isinstance(limitacoes, list)
        or not limitacoes
        or any(not isinstance(item, str) or not item.strip() for item in limitacoes)
    ):
        raise RuValidationError("lista de limitações inválida na aprovação do RU")
    return raw


def _check_source(model: Cardapio | Operacional, label: str) -> list[str]:
    problems = []
    if model.fonte.source_id != SOURCE_ID:
        problems.append(f"{label}: fonte.source_id deveria ser {SOURCE_ID}")
    if str(model.fonte.url).rstrip("/") != SOURCE_URL.rstrip("/"):
        problems.append(f"{label}: fonte.url diverge da página principal do RU")
    return problems


def _check_decision(
    decision: dict[str, Any],
    model: Cardapio | Operacional,
    part: str,
    fingerprint: str,
) -> list[str]:
    problems = []
    if decision["decisao"] != "aprovado":
        problems.append(f"{part}: decisão não aprovada")
    expected_automatic = part == "cardapio"
    if decision["automatico"] is not expected_automatic:
        problems.append(f"{part}: campo automatico incompatível com a política")
    if decision["impressao"] != fingerprint:
        problems.append(f"{part}: decisão não corresponde ao dado publicado")
    if decision["data_decisao"] is None:
        problems.append(f"{part}: decisão aprovada sem data")
    elif _time(decision["data_decisao"], f"data_decisao de {part}") < model.fonte.consultado_em:
        problems.append(f"{part}: decisão anterior à captura")
    return problems


def _check_approval(
    approval: dict[str, Any],
    decision_dates: list[datetime],
    today: date,
) -> list[str]:
    problems = []
    approved_at = _date(approval["data_aprovacao"], "data_aprovacao")
    review_at = _date(approval["revisar_em"], "revisar_em")
    if approved_at > today:
        problems.append("data_aprovacao no futuro")
    if review_at < today:
        problems.append("aprovação do RU vencida")
    if review_at <= approved_at:
        problems.append("revisar_em deve ser posterior à aprovação")
    if not decision_dates:
        problems.append("decisões aprovadas sem data")
        return problems
    latest_decision = max(item.date() for item in decision_dates)
    if approved_at < latest_decision:
        problems.append("aprovação anterior à decisão mais recente")
    return problems


def _check_registry(registry: dict[str, dict[str, Any]], today: date) -> list[str]:
    problems = []
    entry = registry.get(SOURCE_ID)
    if entry is None:
        return [f"fonte fora do catálogo: {SOURCE_ID}"]
    datasets = entry["dataset"] if isinstance(entry["dataset"], list) else [entry["dataset"]]
    if "ru" not in datasets:
        problems.append(f"fonte {SOURCE_ID} não declara o dataset ru")
    if entry["status"] != "approved":
        problems.append(f"fonte sem status approved: {SOURCE_ID}")
    if entry["reuse_conditions"] != "verified":
        problems.append(f"fonte sem reutilização verificada: {SOURCE_ID}")
    if entry["collector"] != "ru":
        problems.append(f"coletor da fonte {SOURCE_ID} deveria ser ru")
    if entry["url"].rstrip("/") != SOURCE_URL.rstrip("/"):
        problems.append(f"URL da fonte {SOURCE_ID} diverge da página principal do RU")
    interval = entry["review_interval_days"]
    if not isinstance(interval, int) or isinstance(interval, bool) or interval < 1:
        problems.append(f"fonte sem intervalo de revisão: {SOURCE_ID}")
    elif date.fromisoformat(entry["last_verified"]) + timedelta(days=interval) < today:
        problems.append(f"fonte com revisão vencida: {SOURCE_ID}")
    return problems


def validate_ru(
    data_dir: Path,
    inputs_path: Path,
    approval_path: Path,
    registry_path: Path,
    today: date | None = None,
) -> dict[str, Any]:
    """Confere dados publicados, prévias, decisões, aprovação e catálogo de fontes."""
    today = today or date.today()
    cardapio = load_ru_cardapio(data_dir)
    operacional = load_ru_operacional(data_dir)
    models = {"cardapio": cardapio, "operacional": operacional}
    inputs = load_ru_inputs(inputs_path)
    approval = load_ru_approval(approval_path)
    registry = load_registry(registry_path)

    problems = []
    decision_dates = []
    fingerprints = {}
    decisions = {}
    for part in RU_PARTS:
        model = models[part]
        problems.extend(_check_source(model, part))
        fingerprint = fingerprint_ru(part, model)
        fingerprints[part] = fingerprint
        preview = load_ru_preview(inputs[part]["previa"], part)
        if fingerprint_ru(part, preview) != fingerprint:
            problems.append(f"{part}: prévia diverge do dado publicado")
        decision = load_ru_decision(inputs[part]["decisao"], part)
        decisions[part] = decision
        problems.extend(_check_decision(decision, model, part, fingerprint))
        if decision["data_decisao"] is not None:
            decision_dates.append(_time(decision["data_decisao"], f"data_decisao de {part}"))

    problems.extend(_check_approval(approval, decision_dates, today))
    problems.extend(_check_registry(registry, today))
    if problems:
        raise RuValidationError("; ".join(problems))

    return {
        "publicavel": True,
        "data_dir": str(data_dir),
        "snapshot_consultado_em": max(
            model.fonte.consultado_em for model in models.values()
        ).isoformat(),
        "aprovacao": {
            "publicacao": approval["publicacao"],
            "data_aprovacao": approval["data_aprovacao"],
            "revisar_em": approval["revisar_em"],
        },
        "fontes": [SOURCE_ID],
        "cardapio": {
            "periodo": cardapio.periodo.model_dump(mode="json"),
            "dias": len(cardapio.dias),
            "impressao": fingerprints["cardapio"],
            "decisao": decisions["cardapio"]["decisao"],
        },
        "operacional": {
            "precos": len(operacional.precos),
            "formas_pagamento": [forma.value for forma in operacional.pagamento.formas],
            "impressao": fingerprints["operacional"],
            "decisao": decisions["operacional"]["decisao"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--inputs", type=Path, default=ROOT / "reviews" / "ru-inputs.json")
    parser.add_argument(
        "--approval",
        type=Path,
        default=ROOT / "reviews" / "ru-publicacao" / "aprovacao.json",
    )
    parser.add_argument("--registry", type=Path, default=ROOT / "sources" / "registry.yaml")
    parser.add_argument(
        "--require",
        action="store_true",
        help="falha quando o snapshot do RU ainda não existe",
    )
    parser.add_argument("--today", type=date.fromisoformat, help="data de referência AAAA-MM-DD")
    args = parser.parse_args(argv)

    files = [args.data_dir / "ru" / name for name in ("cardapio.json", "operacional.json")]
    present = [path for path in files if path.is_file()]
    if not present:
        print(f"snapshot do RU ausente em {args.data_dir / 'ru'}; nada a validar", file=sys.stderr)
        return 1 if args.require else 0
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        print(f"erro: snapshot do RU incompleto; ausentes: {', '.join(missing)}", file=sys.stderr)
        return 1

    try:
        report = validate_ru(
            args.data_dir,
            args.inputs,
            args.approval,
            args.registry,
            today=args.today,
        )
    except (RuValidationError, RuDataError, SourceError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
