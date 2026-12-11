"""Rotina semanal do RU: publica o cardápio novo e sinaliza mudanças no operacional.

Recebe uma captura já baixada da página principal do RU. Sem rede.

1. Confere que a primeira publicação e a aprovação permanente existem.
2. Compara a captura com `data/ru/` ignorando o horário da consulta.
3. Se o cardápio mudou, grava um lote em `reviews/ru/AAAA-MM-DD/`, atualiza
   `data/ru/cardapio.json`, aponta o manifesto para o lote novo, renova
   `last_verified` da fonte `ru_uem` e valida tudo com `validate_ru`.

O operacional nunca é gravado aqui: quando ele diverge da captura, o relatório
marca `operacional_alterado` para que a revisão manual seja aberta.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.ru import RuSourceError, collect_ru  # noqa: E402
from app.pipeline.ru import RU_FILENAMES, RU_PARTS  # noqa: E402
from app.schemas.ru import Cardapio, Operacional  # noqa: E402
from app.services.ru_repository import (  # noqa: E402
    RuDataError,
    load_ru_cardapio,
    load_ru_operacional,
)
from scripts import update_ru, validate_ru  # noqa: E402
from scripts.validate_sources import SourceError, load_registry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = validate_ru.SOURCE_ID


class RuWeeklyError(RuntimeError):
    """A rotina semanal não pode publicar com segurança."""


def _content(model: Cardapio | Operacional) -> dict[str, Any]:
    """Conteúdo comparável: o horário da consulta muda a cada captura."""
    payload = model.model_dump(mode="json")
    payload["fonte"].pop("consultado_em", None)
    return payload


def check_gate(
    data_dir: Path, approval_path: Path, registry_path: Path, today: date
) -> dict[str, Any]:
    """Exige a primeira publicação, a aprovação vigente e a fonte aprovada.

    O intervalo de revisão da fonte não entra aqui: é justamente a rotina que o
    renova, e uma semana perdida não pode travar as seguintes.
    """
    missing = [
        f"ru/{name}" for name in RU_FILENAMES.values() if not (data_dir / "ru" / name).is_file()
    ]
    if missing:
        raise RuWeeklyError(
            "primeira publicação do RU ausente; publique e revise manualmente antes "
            f"de automatizar (faltam: {', '.join(missing)})"
        )
    approval = validate_ru.load_ru_approval(approval_path)
    problems = []
    if date.fromisoformat(approval["data_aprovacao"]) > today:
        problems.append("aprovação do RU com data no futuro")
    if date.fromisoformat(approval["revisar_em"]) < today:
        problems.append("aprovação do RU vencida; renove reviews/ru-publicacao/")
    entry = load_registry(registry_path).get(SOURCE_ID)
    if entry is None:
        problems.append(f"fonte fora do catálogo: {SOURCE_ID}")
    else:
        if entry["status"] != "approved":
            problems.append(f"fonte sem status approved: {SOURCE_ID}")
        if entry["reuse_conditions"] != "verified":
            problems.append(f"fonte sem reutilização verificada: {SOURCE_ID}")
    if problems:
        raise RuWeeklyError("automação do RU bloqueada: " + "; ".join(problems))
    return approval


def batch_dir_for(reviews_dir: Path, day: date) -> Path:
    """Lote do dia; uma segunda captura no mesmo dia recebe sufixo `-2`, `-3`..."""
    base = reviews_dir / "ru" / day.isoformat()
    candidate, suffix = base, 1
    while candidate.exists() and any(candidate.iterdir()):
        suffix += 1
        candidate = base.with_name(f"{base.name}-{suffix}")
    return candidate


def update_manifest(inputs_path: Path, batch_dir: Path) -> None:
    """Aponta somente a entrada do cardápio para o lote novo."""
    manifest = json.loads(inputs_path.read_text(encoding="utf-8"))
    relative = batch_dir.relative_to(inputs_path.parent).as_posix()
    manifest["cardapio"] = {
        "previa": f"{relative}/previa.json",
        "decisao": f"{relative}/decisao-cardapio.json",
    }
    inputs_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def bump_last_verified(registry_path: Path, day: date) -> bool:
    """Renova `last_verified` da fonte do RU preservando o restante do YAML."""
    lines = registry_path.read_text(encoding="utf-8").splitlines(keepends=True)
    header = re.compile(rf"^  {SOURCE_ID}:\s*$")
    sibling = re.compile(r"^  \S")
    field = re.compile(r'^(    last_verified:\s*)"?(\d{4}-\d{2}-\d{2})"?(\s*)$')
    inside = False
    for index, line in enumerate(lines):
        if header.match(line):
            inside = True
            continue
        if inside and sibling.match(line):
            break
        if inside and (match := field.match(line)):
            if date.fromisoformat(match.group(2)) >= day:
                return False
            lines[index] = f'{match.group(1)}"{day.isoformat()}"{match.group(3)}'
            registry_path.write_text("".join(lines), encoding="utf-8")
            return True
    raise RuWeeklyError(f"last_verified da fonte {SOURCE_ID} não encontrado no catálogo")


def run(
    html_path: Path,
    consultado_em: datetime,
    root: Path = ROOT,
) -> dict[str, Any]:
    data_dir = root / "data"
    reviews_dir = root / "reviews"
    inputs_path = reviews_dir / "ru-inputs.json"
    approval_path = reviews_dir / "ru-publicacao" / "aprovacao.json"
    registry_path = root / "sources" / "registry.yaml"
    today = consultado_em.date()

    check_gate(data_dir, approval_path, registry_path, today)

    html = html_path.read_bytes().decode("utf-8")
    novo = dict(zip(RU_PARTS, collect_ru(html, consultado_em), strict=True))
    atual = {"cardapio": load_ru_cardapio(data_dir), "operacional": load_ru_operacional(data_dir)}
    alterado = {part: _content(novo[part]) != _content(atual[part]) for part in RU_PARTS}

    cardapio = novo["cardapio"]
    report: dict[str, Any] = {
        "status": "sem_alteracao",
        "consultado_em": consultado_em.isoformat(),
        "periodo": cardapio.periodo.model_dump(mode="json"),
        "periodo_anterior": atual["cardapio"].periodo.model_dump(mode="json"),
        "dias": len(cardapio.dias),
        "dias_descartados": [dia.rotulo_origem for dia in cardapio.dias_descartados],
        "operacional_alterado": alterado["operacional"],
        "lote": None,
    }
    if not alterado["cardapio"]:
        return report

    if cardapio.periodo.inicio < atual["cardapio"].periodo.inicio:
        raise RuWeeklyError(
            "a captura traz um cardápio anterior ao publicado "
            f"({cardapio.periodo.inicio} < {atual['cardapio'].periodo.inicio})"
        )

    batch_dir = batch_dir_for(reviews_dir, today)
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = update_ru.main(
            [
                "--html",
                str(html_path),
                "--consultado-em",
                consultado_em.isoformat(),
                "--target",
                "cardapio",
                "--data-dir",
                str(data_dir),
                "--batch-dir",
                str(batch_dir),
                "--write",
            ]
        )
    if code != 0:
        raise RuWeeklyError(f"update_ru falhou ({code}): {output.getvalue().strip()}")

    update_manifest(inputs_path, batch_dir)
    bump_last_verified(registry_path, today)
    validate_ru.validate_ru(data_dir, inputs_path, approval_path, registry_path, today=today)

    report["status"] = "publicado"
    report["lote"] = batch_dir.relative_to(root).as_posix()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="captura salva da página do RU")
    parser.add_argument("--consultado-em", help="data e hora com fuso da captura (ISO 8601)")
    parser.add_argument(
        "--gate-only",
        action="store_true",
        help="só confere a primeira publicação, a aprovação e a fonte; sem captura",
    )
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.gate_only:
        try:
            check_gate(
                args.root / "data",
                args.root / "reviews" / "ru-publicacao" / "aprovacao.json",
                args.root / "sources" / "registry.yaml",
                date.today(),
            )
        except (OSError, ValueError, SourceError, RuWeeklyError) as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 1
        print("pré-requisitos da automação do RU atendidos")
        return 0
    if args.html is None or args.consultado_em is None:
        parser.error("--html e --consultado-em são obrigatórios sem --gate-only")

    try:
        consultado_em = datetime.fromisoformat(args.consultado_em.replace("Z", "+00:00"))
        if consultado_em.tzinfo is None or consultado_em.utcoffset() is None:
            raise ValueError("consultado_em precisa incluir fuso horário")
        report = run(args.html, consultado_em, args.root)
    except (
        OSError,
        UnicodeError,
        ValueError,
        RuSourceError,
        RuDataError,
        SourceError,
        RuWeeklyError,
    ) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
