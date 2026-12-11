import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.collectors.ru import SOURCE_URL, build_preview, collect_ru
from app.pipeline.ru import fingerprint_ru, write_ru
from app.schemas.ru import Cardapio, Operacional

FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
CAPTURED_AT = datetime(2026, 11, 30, 13, 35, tzinfo=UTC)
OPERATIONAL_FIELDS = [
    "horarios",
    "precos",
    "pagamento",
    "identificacao",
    "fornecedores",
    "endereco",
    "contatos",
]


@dataclass(frozen=True)
class RuWorkspace:
    root: Path
    data_dir: Path
    reviews: Path
    registry: Path
    inputs: Path
    approval: Path
    previews: dict[str, Path]
    decisions: dict[str, Path]
    cardapio: Cardapio
    operacional: Operacional


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@pytest.fixture
def ru_workspace(tmp_path: Path) -> RuWorkspace:
    cardapio, operacional = collect_ru(FIXTURE.read_text(encoding="utf-8"), CAPTURED_AT)
    data_dir = tmp_path / "data"
    write_ru({"cardapio": cardapio, "operacional": operacional}, data_dir)

    reviews = tmp_path / "reviews"
    batch = reviews / "ru" / "2026-11-30"
    preview = build_preview(cardapio, operacional, FIXTURE)
    previews = {
        "cardapio": batch / "cardapio-previa.json",
        "operacional": batch / "operacional-previa.json",
    }
    for path in previews.values():
        _write_json(path, preview)

    models = {"cardapio": cardapio, "operacional": operacional}
    decisions = {
        "cardapio": batch / "decisao-cardapio.json",
        "operacional": batch / "decisao-operacional.json",
    }
    for part, path in decisions.items():
        _write_json(
            path,
            {
                "versao": 1,
                "tipo": part,
                "decisao": "aprovado",
                "automatico": part == "cardapio",
                "justificativa": "Decisão registrada para o teste.",
                "evidencias": [SOURCE_URL],
                "data_decisao": "2026-11-30T13:35:00Z",
                "impressao": fingerprint_ru(part, models[part]),
            },
        )

    inputs = reviews / "ru-inputs.json"
    _write_json(
        inputs,
        {
            "versao": 1,
            "cardapio": {
                "previa": "ru/2026-11-30/cardapio-previa.json",
                "decisao": "ru/2026-11-30/decisao-cardapio.json",
            },
            "operacional": {
                "previa": "ru/2026-11-30/operacional-previa.json",
                "decisao": "ru/2026-11-30/decisao-operacional.json",
            },
        },
    )

    approval = reviews / "ru-publicacao" / "aprovacao.json"
    _write_json(
        approval,
        {
            "versao": 1,
            "publicacao": "ru-teste",
            "aprovado_por": "teste",
            "data_aprovacao": "2026-12-02",
            "escopo": "Teste do fluxo de publicação do RU.",
            "campos_auto_atualizaveis": ["cardapio"],
            "campos_com_revisao_manual": OPERATIONAL_FIELDS,
            "revisar_em": "2027-12-31",
            "limitacoes": ["O ano das datas é inferido."],
        },
    )

    registry = tmp_path / "registry.yaml"
    registry.write_text(
        "sources:\n"
        "  ru_uem:\n"
        "    dataset: ru\n"
        "    url: https://ru.uem.br/\n"
        "    type: html\n"
        "    collector: ru\n"
        "    access: public\n"
        "    role: primary\n"
        "    status: approved\n"
        '    last_verified: "2026-12-02"\n'
        "    review_interval_days: 7\n"
        "    reuse_conditions: verified\n"
        "    notes: fonte de teste\n",
        encoding="utf-8",
    )

    return RuWorkspace(
        root=tmp_path,
        data_dir=data_dir,
        reviews=reviews,
        registry=registry,
        inputs=inputs,
        approval=approval,
        previews=previews,
        decisions=decisions,
        cardapio=cardapio,
        operacional=operacional,
    )
