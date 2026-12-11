"""Gera a prévia do RU a partir de um HTML local. Sem rede e dry-run por padrão."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.ru import (  # noqa: E402
    SOURCE_URL,
    RuSourceError,
    build_preview,
    collect_ru,
)
from app.pipeline.ru import (  # noqa: E402
    RU_FILENAMES,
    RU_PARTS,
    fingerprint_ru,
    serialize_ru,
    write_ru,
)
from app.schemas.ru import Cardapio, Operacional  # noqa: E402
from app.services.ru_repository import (  # noqa: E402
    RuDataError,
    load_ru_cardapio,
    load_ru_operacional,
)

ROOT = Path(__file__).resolve().parents[1]
RUModel = Cardapio | Operacional
LOADERS = {"cardapio": load_ru_cardapio, "operacional": load_ru_operacional}


def _load_current(part: str, data_dir: Path) -> RUModel | None:
    path = data_dir / "ru" / RU_FILENAMES[part]
    if not path.is_file():
        return None
    return LOADERS[part](data_dir)


def _summary(part: str, model: RUModel) -> dict:
    if part == "cardapio" and isinstance(model, Cardapio):
        return {
            "periodo": model.periodo.model_dump(mode="json"),
            "dias": len(model.dias),
        }
    if part == "operacional" and isinstance(model, Operacional):
        return {
            "precos": len(model.precos),
            "formas_pagamento": [forma.value for forma in model.pagamento.formas],
            "emails": model.contatos.emails,
        }
    raise ValueError(f"modelo incompatível com a parte do RU: {part}")


def _write_json(path: Path, payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    staging = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        staging.write_text(text, encoding="utf-8")
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def _write_batch(
    batch_dir: Path,
    preview: dict,
    capture: dict,
    models: dict[str, RUModel],
    targets: tuple[str, ...],
) -> None:
    if batch_dir.exists() and any(batch_dir.iterdir()):
        raise ValueError("lote de revisão já existe e não pode ser sobrescrito")
    batch_dir.mkdir(parents=True, exist_ok=True)
    _write_json(batch_dir / "capturas.json", {"versao": 1, "capturas": [capture]})
    _write_json(batch_dir / "previa.json", preview)
    if "cardapio" in targets:
        _write_json(
            batch_dir / "decisao-cardapio.json",
            {
                "versao": 1,
                "tipo": "cardapio",
                "decisao": "aprovado",
                "automatico": True,
                "justificativa": (
                    "Atualização semanal do cardápio validada pelo coletor e pelos schemas."
                ),
                "evidencias": [SOURCE_URL, "capturas.json", "previa.json"],
                "data_decisao": capture["consultado_em"],
                "impressao": fingerprint_ru("cardapio", models["cardapio"]),
            },
        )
    if "operacional" in targets:
        _write_json(
            batch_dir / "decisao-operacional.json",
            {
                "versao": 1,
                "tipo": "operacional",
                "decisao": "pendente",
                "automatico": False,
                "justificativa": "Aguardando revisão manual das informações operacionais.",
                "evidencias": ["capturas.json", "previa.json"],
                "data_decisao": None,
                "impressao": fingerprint_ru("operacional", models["operacional"]),
            },
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", required=True, type=Path, help="arquivo HTML salvo localmente")
    parser.add_argument(
        "--consultado-em", required=True, help="data e hora com fuso da captura (ISO 8601)"
    )
    parser.add_argument(
        "--target",
        choices=("cardapio", "operacional", "all"),
        default="all",
        help="parte do RU a gerar",
    )
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument(
        "--batch-dir",
        type=Path,
        help="grava capturas, prévia e decisões em um novo lote de revisão",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--write",
        action="store_true",
        help="substitui os arquivos em data/ru após validar o resultado",
    )
    action.add_argument(
        "--check",
        action="store_true",
        help="falha quando data/ru difere da prévia gerada ou está ausente",
    )
    parser.add_argument(
        "--allow-operacional",
        action="store_true",
        help="autoriza gravar o operacional; exige revisão manual",
    )
    args = parser.parse_args(argv)
    if args.check and args.batch_dir:
        parser.error("--batch-dir não pode ser usado com --check")

    try:
        raw = args.html.read_bytes()
        html = raw.decode("utf-8")
        consultado_em = datetime.fromisoformat(args.consultado_em.replace("Z", "+00:00"))
        if consultado_em.tzinfo is None or consultado_em.utcoffset() is None:
            raise ValueError("consultado_em precisa incluir fuso horário")
        cardapio, operacional = collect_ru(html, consultado_em)
    except (OSError, UnicodeError, ValueError, RuSourceError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2

    models: dict[str, RUModel] = {"cardapio": cardapio, "operacional": operacional}
    targets = RU_PARTS if args.target == "all" else (args.target,)
    if args.write and "operacional" in targets and not args.allow_operacional:
        print(
            "erro: gravar o operacional exige --allow-operacional e revisão manual",
            file=sys.stderr,
        )
        return 2
    capture = {
        "url": SOURCE_URL,
        "consultado_em": consultado_em.isoformat(),
        "arquivo": args.html.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "tamanho_bytes": len(raw),
    }
    report = {
        "modo": "previa",
        "publicavel": False,
        "escrita": False,
        "verificacao": None,
        "data_dir": str(args.data_dir),
        "alvo": args.target,
        "captura": capture,
        "diff": {},
        "resumo": {part: _summary(part, models[part]) for part in targets},
        "impressoes": {part: fingerprint_ru(part, models[part]) for part in targets},
    }

    try:
        for part in targets:
            current = _load_current(part, args.data_dir)
            report["diff"][part] = {
                "anterior": current is not None,
                "alterado": current is None
                or fingerprint_ru(part, current) != report["impressoes"][part],
                "impressao_anterior": fingerprint_ru(part, current) if current else None,
                "impressao_nova": report["impressoes"][part],
            }
    except RuDataError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2

    if args.batch_dir:
        try:
            _write_batch(
                args.batch_dir,
                build_preview(cardapio, operacional, args.html),
                capture,
                models,
                targets,
            )
        except (OSError, ValueError) as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 2

    if args.check:
        problems = []
        for part in targets:
            filename = f"ru/{RU_FILENAMES[part]}"
            path = args.data_dir / "ru" / RU_FILENAMES[part]
            try:
                current_text = path.read_text(encoding="utf-8")
            except OSError:
                problems.append(f"ausente: {filename}")
                continue
            if current_text != serialize_ru(part, models[part]):
                problems.append(f"divergente: {filename}")
        report["verificacao"] = {"ok": not problems, "problemas": problems}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if not problems else 1

    if args.write:
        try:
            write_ru({part: models[part] for part in targets}, args.data_dir)
        except (OSError, ValueError) as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 2
        report["escrita"] = True

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
