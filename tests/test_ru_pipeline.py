import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from app.pipeline.ru import fingerprint_ru, serialize_ru

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "ru_page.html"
CAPTURED_AT = "2026-11-30T13:35:00Z"


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"uemapi_script_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


update_ru = _load_script("update_ru")
validate_ru = _load_script("validate_ru")


def _args(data_dir: Path, *extra: str) -> list[str]:
    return [
        "--html",
        str(FIXTURE),
        "--consultado-em",
        CAPTURED_AT,
        "--data-dir",
        str(data_dir),
        *extra,
    ]


def _run(capsys, *args: str) -> tuple[int, dict, str]:
    code = update_ru.main(list(args))
    out = capsys.readouterr()
    return code, json.loads(out.out) if out.out else {}, out.err


def test_dry_run_does_not_write_by_default(tmp_path, capsys, ru_workspace):
    data_dir = tmp_path / "novo"
    code, report, _ = _run(capsys, *_args(data_dir))

    assert code == 0
    assert report["modo"] == "previa"
    assert report["publicavel"] is False
    assert report["escrita"] is False
    assert report["diff"]["cardapio"]["anterior"] is False
    assert report["resumo"]["cardapio"]["dias"] == 5
    assert not data_dir.exists()

    assert serialize_ru("cardapio", ru_workspace.cardapio)
    assert fingerprint_ru("cardapio", ru_workspace.cardapio) != fingerprint_ru(
        "cardapio", ru_workspace.cardapio.model_copy(update={"aviso": "outro aviso"})
    )


def test_write_cardapio_only_and_check(tmp_path, capsys):
    data_dir = tmp_path / "data"
    code, report, _ = _run(capsys, *_args(data_dir, "--target", "cardapio", "--write"))

    assert code == 0
    assert report["escrita"] is True
    assert (data_dir / "ru" / "cardapio.json").is_file()
    assert not (data_dir / "ru" / "operacional.json").exists()

    code, report, _ = _run(capsys, *_args(data_dir, "--target", "cardapio", "--check"))
    assert code == 0
    assert report["verificacao"] == {"ok": True, "problemas": []}


def test_write_operacional_requires_explicit_authorization(tmp_path, capsys):
    data_dir = tmp_path / "data"

    code, report, err = _run(capsys, *_args(data_dir, "--write"))
    assert code == 2
    assert report == {}
    assert "--allow-operacional" in err
    assert not data_dir.exists()

    code, report, _ = _run(capsys, *_args(data_dir, "--write", "--allow-operacional"))
    assert code == 0
    assert report["escrita"] is True
    assert (data_dir / "ru" / "cardapio.json").is_file()
    assert (data_dir / "ru" / "operacional.json").is_file()

    code, report, _ = _run(capsys, *_args(data_dir, "--check"))
    assert code == 0
    assert report["verificacao"] == {"ok": True, "problemas": []}


def test_check_detects_drift_and_missing_files(tmp_path, capsys):
    data_dir = tmp_path / "data"
    assert _run(capsys, *_args(data_dir, "--write", "--allow-operacional"))[0] == 0
    cardapio = data_dir / "ru" / "cardapio.json"
    cardapio.write_text(cardapio.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    (data_dir / "ru" / "operacional.json").unlink()

    code, report, _ = _run(capsys, *_args(data_dir, "--check"))

    assert code == 1
    assert report["verificacao"]["ok"] is False
    assert report["verificacao"]["problemas"] == [
        "divergente: ru/cardapio.json",
        "ausente: ru/operacional.json",
    ]


def test_batch_records_capture_and_decisions(tmp_path, capsys):
    data_dir = tmp_path / "data"
    batch = tmp_path / "reviews" / "ru" / "2026-11-30"

    code, report, _ = _run(
        capsys, *_args(data_dir, "--target", "cardapio", "--batch-dir", str(batch))
    )

    assert code == 0
    assert report["captura"]["sha256"] == report["captura"]["sha256"].lower()
    assert len(report["captura"]["sha256"]) == 64
    assert (batch / "capturas.json").is_file()
    assert (batch / "previa.json").is_file()

    capturas = json.loads((batch / "capturas.json").read_text(encoding="utf-8"))
    assert capturas["capturas"][0]["url"] == "https://ru.uem.br/"
    preview = json.loads((batch / "previa.json").read_text(encoding="utf-8"))
    assert preview["entrada"] == FIXTURE.name
    cardapio_decision = json.loads((batch / "decisao-cardapio.json").read_text(encoding="utf-8"))
    assert cardapio_decision["decisao"] == "aprovado"
    assert cardapio_decision["automatico"] is True
    assert not (batch / "decisao-operacional.json").exists()

    code, report, err = _run(capsys, *_args(data_dir, "--batch-dir", str(batch)))
    assert code == 2
    assert report == {}
    assert "já existe" in err


def test_batch_is_rejected_with_check(tmp_path, capsys):
    with pytest.raises(SystemExit):
        update_ru.main(_args(tmp_path / "data", "--check", "--batch-dir", str(tmp_path / "lote")))
    assert "não pode ser usado" in capsys.readouterr().err


def test_invalid_html_is_reported(tmp_path, capsys):
    broken = tmp_path / "ru.html"
    broken.write_text("<html></html>", encoding="utf-8")

    code = update_ru.main(
        [
            "--html",
            str(broken),
            "--consultado-em",
            CAPTURED_AT,
            "--data-dir",
            str(tmp_path / "data"),
        ]
    )
    out = capsys.readouterr()

    assert code == 2
    assert out.out == ""
    assert "cardápio" in out.err


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generated_batch_can_be_reviewed_and_published(tmp_path, capsys):
    data_dir = tmp_path / "data"
    reviews = tmp_path / "reviews"
    batch = reviews / "ru" / "2026-11-30"

    code, _, _ = _run(
        capsys,
        *_args(
            data_dir,
            "--write",
            "--allow-operacional",
            "--batch-dir",
            str(batch),
        ),
    )
    assert code == 0

    decision_path = batch / "decisao-operacional.json"
    decision = json.loads(decision_path.read_text(encoding="utf-8"))
    decision.update(
        {
            "decisao": "aprovado",
            "data_decisao": "2026-12-02T10:00:00Z",
            "justificativa": "Informações operacionais conferidas na revisão manual.",
        }
    )
    _write_json(decision_path, decision)

    inputs = reviews / "ru-inputs.json"
    _write_json(
        inputs,
        {
            "versao": 1,
            "cardapio": {
                "previa": "ru/2026-11-30/previa.json",
                "decisao": "ru/2026-11-30/decisao-cardapio.json",
            },
            "operacional": {
                "previa": "ru/2026-11-30/previa.json",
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
            "escopo": "Teste do fluxo completo do RU.",
            "campos_auto_atualizaveis": ["cardapio"],
            "campos_com_revisao_manual": [
                "horarios",
                "precos",
                "pagamento",
                "identificacao",
                "fornecedores",
                "endereco",
                "contatos",
            ],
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

    report = validate_ru.validate_ru(data_dir, inputs, approval, registry, today=date(2026, 12, 2))

    assert report["publicavel"] is True
    assert report["cardapio"]["decisao"] == "aprovado"
    assert report["operacional"]["decisao"] == "aprovado"
