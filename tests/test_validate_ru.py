import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 2)


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"uemapi_script_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validate_ru_script = _load_script("validate_ru")


def _validate(workspace, today: date = TODAY) -> dict:
    return validate_ru_script.validate_ru(
        workspace.data_dir,
        workspace.inputs,
        workspace.approval,
        workspace.registry,
        today=today,
    )


def _rewrite(path: Path, **changes) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.update(changes)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_valid_snapshot_is_publicable(ru_workspace):
    report = _validate(ru_workspace)

    assert report["publicavel"] is True
    assert report["fontes"] == ["ru_uem"]
    assert report["cardapio"]["dias"] == 5
    assert report["cardapio"]["decisao"] == "aprovado"
    assert report["operacional"]["decisao"] == "aprovado"
    assert report["aprovacao"]["publicacao"] == "ru-teste"


def test_committed_approval_is_valid():
    approval = validate_ru_script.load_ru_approval(
        ROOT / "reviews" / "ru-publicacao" / "aprovacao.json"
    )

    assert approval["campos_auto_atualizaveis"] == ["cardapio"]
    assert date.fromisoformat(approval["data_aprovacao"]) <= date.fromisoformat(
        approval["revisar_em"]
    )


def test_cli_without_snapshot_is_optional(tmp_path, capsys):
    common = [
        "--data-dir",
        str(tmp_path / "vazio"),
        "--inputs",
        str(tmp_path / "inputs.json"),
        "--approval",
        str(tmp_path / "approval.json"),
        "--registry",
        str(tmp_path / "registry.yaml"),
    ]
    assert validate_ru_script.main(common) == 0
    assert "nada a validar" in capsys.readouterr().err

    assert validate_ru_script.main([*common, "--require"]) == 1


def test_partial_snapshot_is_rejected(ru_workspace, capsys):
    (ru_workspace.data_dir / "ru" / "operacional.json").unlink()

    code = validate_ru_script.main(
        [
            "--data-dir",
            str(ru_workspace.data_dir),
            "--inputs",
            str(ru_workspace.inputs),
            "--approval",
            str(ru_workspace.approval),
            "--registry",
            str(ru_workspace.registry),
        ]
    )

    assert code == 1
    assert "incompleto" in capsys.readouterr().err


def test_preview_must_match_published_data(ru_workspace):
    preview_path = ru_workspace.previews["cardapio"]
    payload = json.loads(preview_path.read_text(encoding="utf-8"))
    payload["cardapio"]["aviso"] = "Aviso diferente do dado publicado."
    preview_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(validate_ru_script.RuValidationError, match="prévia diverge"):
        _validate(ru_workspace)


def test_decision_must_match_published_data(ru_workspace):
    _rewrite(ru_workspace.decisions["operacional"], impressao="0" * 64)

    with pytest.raises(validate_ru_script.RuValidationError, match="não corresponde"):
        _validate(ru_workspace)


def test_cardapio_decision_must_be_automatic(ru_workspace):
    _rewrite(ru_workspace.decisions["cardapio"], automatico=False)

    with pytest.raises(validate_ru_script.RuValidationError, match="automatico incompatível"):
        _validate(ru_workspace)


def test_operacional_decision_must_be_manual(ru_workspace):
    _rewrite(ru_workspace.decisions["operacional"], automatico=True)

    with pytest.raises(validate_ru_script.RuValidationError, match="automatico incompatível"):
        _validate(ru_workspace)


def test_pending_decision_blocks_publication(ru_workspace):
    _rewrite(ru_workspace.decisions["operacional"], decisao="pendente", data_decisao=None)

    with pytest.raises(validate_ru_script.RuValidationError, match="decisão não aprovada"):
        _validate(ru_workspace)


def test_approval_must_cover_the_operational_fields(ru_workspace):
    _rewrite(ru_workspace.approval, campos_com_revisao_manual=["precos"])

    with pytest.raises(validate_ru_script.RuValidationError, match="não cobre o operacional"):
        _validate(ru_workspace)


def test_decisions_after_the_approval_remain_covered(ru_workspace):
    _rewrite(ru_workspace.approval, data_aprovacao="2026-11-01")

    report = _validate(ru_workspace)

    assert report["publicavel"] is True


def test_committed_ru_snapshot_is_publicable():
    # O cardápio muda toda semana pela rotina ru-weekly: o teste usa a data da
    # própria captura publicada em vez de fixar uma semana.
    cardapio = json.loads((ROOT / "data" / "ru" / "cardapio.json").read_text(encoding="utf-8"))
    captured_on = date.fromisoformat(cardapio["fonte"]["consultado_em"][:10])

    report = validate_ru_script.validate_ru(
        ROOT / "data",
        ROOT / "reviews" / "ru-inputs.json",
        ROOT / "reviews" / "ru-publicacao" / "aprovacao.json",
        ROOT / "sources" / "registry.yaml",
        today=captured_on,
    )

    assert report["cardapio"]["dias"] == len(cardapio["dias"]) >= 1
    assert report["cardapio"]["decisao"] == "aprovado"
    assert report["operacional"]["decisao"] == "aprovado"


def test_expired_approval_is_rejected(ru_workspace):
    with pytest.raises(validate_ru_script.RuValidationError, match="aprovação do RU vencida"):
        _validate(ru_workspace, today=date(2028, 1, 1))


def test_source_must_be_approved_and_current(ru_workspace):
    ru_workspace.registry.write_text(
        ru_workspace.registry.read_text(encoding="utf-8")
        .replace("status: approved", "status: candidate")
        .replace("reuse_conditions: verified", "reuse_conditions: not_verified")
        .replace('last_verified: "2026-12-02"', 'last_verified: "2026-11-01"'),
        encoding="utf-8",
    )

    with pytest.raises(validate_ru_script.RuValidationError) as exc:
        _validate(ru_workspace)

    message = str(exc.value)
    assert "sem status approved" in message
    assert "sem reutilização verificada" in message
    assert "revisão vencida" in message


def test_source_id_must_match(ru_workspace):
    path = ru_workspace.data_dir / "ru" / "cardapio.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["fonte"]["source_id"] = "outra_fonte"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(validate_ru_script.RuValidationError, match="fonte.source_id"):
        _validate(ru_workspace)


def test_cli_reports_success(ru_workspace, capsys):
    code = validate_ru_script.main(
        [
            "--data-dir",
            str(ru_workspace.data_dir),
            "--inputs",
            str(ru_workspace.inputs),
            "--approval",
            str(ru_workspace.approval),
            "--registry",
            str(ru_workspace.registry),
            "--today",
            TODAY.isoformat(),
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert code == 0
    assert output["publicavel"] is True
