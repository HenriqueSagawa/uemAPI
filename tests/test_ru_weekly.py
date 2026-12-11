import importlib.util
import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
LATER = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"uemapi_script_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ru_weekly = _load_script("ru_weekly")
validate_ru = _load_script("validate_ru")


@pytest.fixture
def workspace(ru_workspace):
    sources = ru_workspace.root / "sources"
    sources.mkdir()
    shutil.move(ru_workspace.registry, sources / "registry.yaml")
    return ru_workspace


def _capture(tmp_path: Path, *replacements: tuple[str, str]) -> Path:
    html = FIXTURE.read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in html
        html = html.replace(old, new, 1)
    path = tmp_path / "captura.html"
    path.write_text(html, encoding="utf-8")
    return path


def _registry_date(workspace) -> str:
    text = (workspace.root / "sources" / "registry.yaml").read_text(encoding="utf-8")
    return next(line for line in text.splitlines() if "last_verified" in line).split('"')[1]


def test_unchanged_menu_writes_nothing(workspace, tmp_path):
    before = (workspace.data_dir / "ru" / "cardapio.json").read_text(encoding="utf-8")

    report = ru_weekly.run(_capture(tmp_path), LATER, workspace.root)

    assert report["status"] == "sem_alteracao"
    assert report["lote"] is None
    assert report["operacional_alterado"] is False
    assert (workspace.data_dir / "ru" / "cardapio.json").read_text(encoding="utf-8") == before
    assert not (workspace.reviews / "ru" / "2026-12-04").exists()
    assert _registry_date(workspace) == "2026-12-02"


def test_new_menu_is_published_and_validated(workspace, tmp_path):
    operacional_before = (workspace.data_dir / "ru" / "operacional.json").read_text(
        encoding="utf-8"
    )
    capture = _capture(tmp_path, ("Prato Tradicional A", "Prato Tradicional Novo"))
    later = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)

    report = ru_weekly.run(capture, later, workspace.root)

    assert report["status"] == "publicado"
    assert report["lote"] == "reviews/ru/2026-12-03"
    batch = workspace.reviews / "ru" / "2026-12-03"
    assert {p.name for p in batch.iterdir()} == {
        "capturas.json",
        "previa.json",
        "decisao-cardapio.json",
    }
    cardapio = json.loads((workspace.data_dir / "ru" / "cardapio.json").read_text("utf-8"))
    assert "Prato Tradicional Novo" in cardapio["dias"][0]["tradicional"]
    assert (workspace.data_dir / "ru" / "operacional.json").read_text(
        encoding="utf-8"
    ) == operacional_before

    manifest = json.loads(workspace.inputs.read_text(encoding="utf-8"))
    assert manifest["cardapio"]["decisao"] == "ru/2026-12-03/decisao-cardapio.json"
    assert manifest["operacional"]["decisao"] == "ru/2026-11-30/decisao-operacional.json"
    assert _registry_date(workspace) == "2026-12-03"

    validate_ru.validate_ru(
        workspace.data_dir,
        workspace.inputs,
        workspace.approval,
        workspace.root / "sources" / "registry.yaml",
        today=date(2026, 12, 10),
    )


def test_operational_drift_is_reported_but_not_written(workspace, tmp_path):
    before = (workspace.data_dir / "ru" / "operacional.json").read_text(encoding="utf-8")
    capture = _capture(tmp_path, ("R$ 3,90", "R$ 4,50"))

    report = ru_weekly.run(capture, LATER, workspace.root)

    assert report["status"] == "sem_alteracao"
    assert report["operacional_alterado"] is True
    assert (workspace.data_dir / "ru" / "operacional.json").read_text(encoding="utf-8") == before


def test_second_capture_on_the_same_day_gets_a_new_batch(workspace, tmp_path):
    first = _capture(tmp_path, ("Prato Tradicional A", "Prato Tradicional B1"))
    ru_weekly.run(first, LATER, workspace.root)
    second = _capture(tmp_path, ("Prato Tradicional A", "Prato Tradicional B2"))

    report = ru_weekly.run(second, LATER.replace(hour=18), workspace.root)

    assert report["lote"] == "reviews/ru/2026-12-04-2"


def test_gate_requires_first_publication(workspace, tmp_path):
    shutil.rmtree(workspace.data_dir / "ru")

    with pytest.raises(ru_weekly.RuWeeklyError, match="primeira publicação"):
        ru_weekly.run(_capture(tmp_path), LATER, workspace.root)


def test_gate_requires_current_approval(workspace, tmp_path):
    with pytest.raises(ru_weekly.RuWeeklyError, match="aprovação do RU vencida"):
        ru_weekly.run(_capture(tmp_path), datetime(2028, 1, 3, tzinfo=UTC), workspace.root)


def test_gate_requires_approved_source(workspace, tmp_path):
    registry = workspace.root / "sources" / "registry.yaml"
    registry.write_text(
        registry.read_text(encoding="utf-8").replace("status: approved", "status: candidate"),
        encoding="utf-8",
    )

    with pytest.raises(ru_weekly.RuWeeklyError, match="sem status approved"):
        ru_weekly.run(_capture(tmp_path), LATER, workspace.root)


def test_gate_ignores_expired_review_interval(workspace, tmp_path):
    later = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
    capture = _capture(tmp_path, ("Prato Tradicional A", "Prato Tradicional C"))

    report = ru_weekly.run(capture, later, workspace.root)

    assert report["status"] == "publicado"
    assert _registry_date(workspace) == "2026-12-10"


def test_gate_only_cli(workspace, capsys):
    assert ru_weekly.main(["--gate-only", "--root", str(workspace.root)]) == 0
    shutil.rmtree(workspace.data_dir / "ru")
    assert ru_weekly.main(["--gate-only", "--root", str(workspace.root)]) == 1
    assert "primeira publicação" in capsys.readouterr().err
