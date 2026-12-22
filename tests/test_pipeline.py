import json
from pathlib import Path

import pytest
import yaml

from app.pipeline import (
    DATASETS,
    SnapshotError,
    apply_proposals,
    build_snapshot,
    diff_snapshot,
    load_proposals,
    serialize_snapshot,
    write_snapshot,
)
from app.pipeline.normalizations import NormalizationError, Proposal
from app.review.previews import fingerprint
from app.services.repository import DatasetError, load_snapshot, parse_snapshot

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "reviews" / "snapshot-inputs.json"


@pytest.fixture(scope="module")
def built():
    return build_snapshot(MANIFEST)


def test_builds_all_four_datasets_from_reviews(built):
    assert built.report["contagens"] == {
        "campi": 7,
        "centros": 7,
        "departamentos": 49,
        "cursos": 67,
    }
    assert built.report["publicavel"] is False
    snapshot = parse_snapshot(built.datasets)
    assert snapshot.counts == built.report["contagens"]


def test_applies_verified_normalization_without_hiding_evidence(built):
    dem = next(item for item in built.datasets["departamentos"] if item["id"] == "dem")
    assert dem["nome"] == "Departamento de Engenharia Mecânica"
    aplicadas = built.report["normalizacoes_aplicadas"]
    assert aplicadas == [
        {
            "dataset": "departamentos",
            "id": "dem",
            "campo": "nome",
            "valor_observado": "Deparamento de Engenharia Mecânica",
            "valor_proposto": "Departamento de Engenharia Mecânica",
        }
    ]


def test_reports_normalization_that_does_not_fit_canonical_model(built):
    ignoradas = built.report["normalizacoes_ignoradas"]
    assert len(ignoradas) == 1
    assert ignoradas[0]["dataset"] == "cursos"
    assert ignoradas[0]["campo"] == "/informacoes_academicas/0/habilitacoes"
    assert "modelo canônico" in ignoradas[0]["motivo"]


def test_projects_academic_blocks_without_inference(built):
    cursos = {item["id"]: item for item in built.datasets["cursos"]}
    agricola = cursos["car-engenharia-agricola"]
    assert agricola["grau"] == "Engenheiro Agrícola"
    assert agricola["modalidade"] == "presencial"
    assert agricola["campus_id"] == "car"
    assert agricola["departamento_sigla"] is None
    assert "informacoes_academicas" not in agricola
    ausentes = {item["id"] for item in built.report["grau_nao_inferido"]}
    assert "sede-musica" in ausentes
    assert cursos["sede-musica"]["grau"] is None
    assert cursos["sede-administracao"]["grau"] == "Bacharel em Administração"


def test_uses_the_persistent_course_id_mapping(built):
    mapping = json.loads((ROOT / "reviews" / "course-ids.json").read_text(encoding="utf-8"))
    assert len(mapping["cursos"]) == 67
    assert built.report["ids_cursos_utilizados"] == 67
    assert built.report["ids_cursos_nao_utilizados"] == []
    assert built.report["ids_cursos"].endswith("reviews/course-ids.json")
    ids = [item["id"] for item in built.datasets["cursos"]]
    assert len(ids) == len(set(ids)) == 67
    assert "car-engenharia-agricola" in ids


def _course_ids() -> dict:
    return json.loads((ROOT / "reviews" / "course-ids.json").read_text(encoding="utf-8"))


def _manifest_with_ids(tmp_path: Path, ids: dict) -> Path:
    path = tmp_path / "course-ids.json"
    path.write_text(json.dumps(ids, ensure_ascii=False), encoding="utf-8")
    raw = _manifest(tmp_path)
    raw["ids_cursos"] = str(path)
    return _write_manifest(tmp_path, raw)


def test_rejects_a_course_without_a_stable_id(tmp_path):
    ids = _course_ids()
    ids["cursos"] = ids["cursos"][1:]
    with pytest.raises(SnapshotError, match="sem ID estável"):
        build_snapshot(_manifest_with_ids(tmp_path, ids))


def test_rejects_duplicated_course_ids(tmp_path):
    ids = _course_ids()
    ids["cursos"][1]["id"] = ids["cursos"][0]["id"]
    with pytest.raises(SnapshotError, match="ID de curso repetido"):
        build_snapshot(_manifest_with_ids(tmp_path, ids))


def test_reports_mappings_that_are_not_used(tmp_path):
    ids = _course_ids()
    ids["cursos"].append(
        {
            "campus_id": "sede",
            "url_detalhe": "https://www.pen.uem.br/site/public/curso/" + "f" * 40,
            "id": "sede-curso-futuro",
        }
    )
    built = build_snapshot(_manifest_with_ids(tmp_path, ids))
    assert built.report["ids_cursos_utilizados"] == 67
    assert built.report["ids_cursos_nao_utilizados"] == [
        "sede|https://www.pen.uem.br/site/public/curso/" + "f" * 40
    ]


def test_manifest_requires_course_id_mapping(tmp_path):
    raw = _manifest(tmp_path)
    del raw["ids_cursos"]
    with pytest.raises(SnapshotError, match="sem mapeamento"):
        build_snapshot(_write_manifest(tmp_path, raw))


def _vinculos() -> dict:
    path = ROOT / "reviews" / "2026-12-22-vinculos-centros" / "vinculos.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _manifest_with_vinculos(tmp_path: Path, vinculos: dict) -> Path:
    path = tmp_path / "vinculos.json"
    path.write_text(json.dumps(vinculos, ensure_ascii=False), encoding="utf-8")
    raw = _manifest(tmp_path)
    raw["vinculos_centros"] = str(path)
    return _write_manifest(tmp_path, raw)


def test_links_courses_to_centers_from_recorded_evidence(built):
    esperado = {item["id"]: item["centro_sigla"] for item in _vinculos()["cursos"]}
    publicado = {item["id"]: item["centro_sigla"] for item in built.datasets["cursos"]}
    assert publicado == esperado
    assert built.report["cursos_sem_centro"] == []
    assert built.report["vinculos_centros_nao_utilizados"] == []
    assert publicado["sede-ciencia-da-computacao"] == "CTC"
    assert publicado["cau-agronomia"] == "CCA"


def test_every_evidence_source_is_cataloged_and_captured():
    lote = ROOT / "reviews" / "2026-12-22-vinculos-centros"
    capturas = json.loads((lote / "capturas.json").read_text(encoding="utf-8"))["capturas"]
    urls = {item["url"] for item in capturas}
    catalogo = yaml.safe_load((ROOT / "sources" / "registry.yaml").read_text(encoding="utf-8"))
    for curso in _vinculos()["cursos"]:
        for evidencia in curso["evidencias"]:
            assert evidencia["url"] in urls
            assert evidencia["source_id"] in catalogo["sources"]


def test_course_without_recorded_link_stays_null(tmp_path):
    vinculos = _vinculos()
    removido = vinculos["cursos"].pop(0)["id"]
    built = build_snapshot(_manifest_with_vinculos(tmp_path, vinculos))
    curso = next(item for item in built.datasets["cursos"] if item["id"] == removido)
    assert curso["centro_sigla"] is None
    assert built.report["cursos_sem_centro"] == [removido]


def test_manifest_without_links_leaves_all_centers_null(tmp_path):
    raw = _manifest(tmp_path)
    del raw["vinculos_centros"]
    built = build_snapshot(_write_manifest(tmp_path, raw))
    assert len(built.report["cursos_sem_centro"]) == 67


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda items: items[0].update(evidencias=[]), "sem evidência"),
        (lambda items: items[0]["evidencias"][0].update(trecho=" "), "evidência inválida"),
        (lambda items: items.append(items[0]), "curso repetido"),
        (lambda items: items[0].update(id="outro-curso"), "ID divergente"),
        (lambda items: items[0].update(centro_sigla="XYZ"), "centro inexistente"),
        (lambda items: items[0].update(centro_sigla=None), "campo vazio"),
    ],
)
def test_rejects_unproven_or_inconsistent_links(tmp_path, change, message):
    vinculos = _vinculos()
    change(vinculos["cursos"])
    with pytest.raises(SnapshotError, match=message):
        build_snapshot(_manifest_with_vinculos(tmp_path, vinculos))


def test_ignores_preview_fields_outside_the_contract(built):
    assert "url_pagina_vinculada" in built.report["campos_ignorados"]
    for centro in built.datasets["centros"]:
        assert "url_pagina_vinculada" not in centro


def test_keeps_known_coverage_gaps(built):
    cobertura = built.report["inconsistencias_cobertura"]
    assert "cursos da EaD não incluídos" in cobertura
    assert "completude dos departamentos do centro não verificada" in cobertura


def test_serialization_and_diff_are_deterministic(built):
    first = serialize_snapshot(built.datasets)
    second = serialize_snapshot(build_snapshot(MANIFEST).datasets)
    assert first == second
    assert list(first) == [f"{name}.json" for name in DATASETS]
    for name in DATASETS:
        ids = [json.loads(first[f"{name}.json"])[0]["id"]] if first[f"{name}.json"] else []
        assert ids == [ids[0].casefold()] if ids else True


def test_diff_detects_changes_against_previous_snapshot(built):
    texts = serialize_snapshot(built.datasets)
    previous = {name: json.loads(texts[f"{name}.json"]) for name in DATASETS}
    current = {name: json.loads(texts[f"{name}.json"]) for name in DATASETS}
    dem = next(item for item in previous["departamentos"] if item["id"] == "dem")
    dem["nome"] = "Deparamento de Engenharia Mecânica"
    current["cursos"] = [item for item in current["cursos"] if item["id"] != "sede-musica"]

    report = diff_snapshot(previous, current)

    assert report["snapshot_anterior"] is True
    alterados = report["datasets"]["departamentos"]["alterados"]
    assert alterados == [{"id": "dem", "campos": ["nome"]}]
    assert report["datasets"]["cursos"]["removidos"] == ["sede-musica"]
    assert report["datasets"]["campi"]["total"] == {"criados": 0, "removidos": 0, "alterados": 0}


def test_write_snapshot_validates_and_persists(tmp_path, built):
    data_dir = tmp_path / "data"
    write_snapshot(built.datasets, data_dir)
    assert sorted(path.name for path in data_dir.iterdir()) == sorted(
        f"{name}.json" for name in DATASETS
    )
    assert load_snapshot(data_dir).counts == built.report["contagens"]


def test_write_snapshot_keeps_previous_files_on_failure(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    previous = data_dir / "campi.json"
    previous.write_text("conteúdo anterior", encoding="utf-8")
    invalid = {name: [] for name in DATASETS}
    with pytest.raises(DatasetError):
        write_snapshot(invalid, data_dir)
    assert previous.read_text(encoding="utf-8") == "conteúdo anterior"


def _manifest(tmp_path: Path) -> dict:
    raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
    base = MANIFEST.parent
    for entry in raw["datasets"].values():
        entry["previs"] = [str((base / item).resolve()) for item in entry["previs"]]
        entry["revisoes"] = [str((base / item).resolve()) for item in entry["revisoes"]]
    raw["normalizacoes"] = str((base / raw["normalizacoes"]).resolve())
    raw["ids_cursos"] = str((base / raw["ids_cursos"]).resolve())
    raw["vinculos_centros"] = str((base / raw["vinculos_centros"]).resolve())
    return raw


def _write_manifest(tmp_path: Path, raw: dict) -> Path:
    path = tmp_path / "snapshot-inputs.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path


def test_manifest_refuses_pending_review(tmp_path):
    raw = _manifest(tmp_path)
    raw["datasets"]["departamentos"]["revisoes"][-1] = str(
        (ROOT / "reviews" / "2026-10-16-departamentos" / "ctc" / "revisao.json").resolve()
    )
    with pytest.raises(SnapshotError, match="pendentes"):
        build_snapshot(_write_manifest(tmp_path, raw))


def test_manifest_refuses_missing_or_duplicated_files(tmp_path):
    raw = _manifest(tmp_path)
    raw["datasets"]["campi"]["previs"] = [str(tmp_path / "ausente.json")]
    with pytest.raises(SnapshotError, match="não encontrado"):
        build_snapshot(_write_manifest(tmp_path, raw))

    raw = _manifest(tmp_path)
    raw["datasets"]["campi"]["previs"] = [
        raw["datasets"]["campi"]["previs"][0],
        raw["datasets"]["campi"]["previs"][0],
    ]
    raw["datasets"]["campi"]["revisoes"] = [
        raw["datasets"]["campi"]["revisoes"][0],
        raw["datasets"]["campi"]["revisoes"][0],
    ]
    with pytest.raises(SnapshotError, match="repetido"):
        build_snapshot(_write_manifest(tmp_path, raw))


def test_manifest_requires_exactly_four_datasets(tmp_path):
    raw = _manifest(tmp_path)
    del raw["datasets"]["cursos"]
    with pytest.raises(SnapshotError, match="exatamente os quatro"):
        build_snapshot(_write_manifest(tmp_path, raw))


def test_manifest_requires_a_single_course_consolidation(tmp_path):
    raw = _manifest(tmp_path)
    extra_previa = str(ROOT / "reviews/2026-10-16-campi-centros/campi-previa.json")
    extra_revisao = str(ROOT / "reviews/2026-10-16-campi-centros/campi-revisao.json")
    raw["datasets"]["cursos"]["previs"].append(extra_previa)
    raw["datasets"]["cursos"]["revisoes"].append(extra_revisao)
    with pytest.raises(SnapshotError, match="exatamente um consolidado"):
        build_snapshot(_write_manifest(tmp_path, raw))

    raw = _manifest(tmp_path)
    raw["datasets"]["campi"]["revisoes"].append(
        str(ROOT / "reviews/2026-10-16-campi-centros/centros-revisao.json")
    )
    with pytest.raises(SnapshotError, match="não pareadas"):
        build_snapshot(_write_manifest(tmp_path, raw))


def _proposal(record: dict, **overrides) -> Proposal:
    base = {
        "dataset": "departamentos",
        "id": "dem",
        "campo": "/nome",
        "valor_observado": "antigo",
        "valor_proposto": "novo",
        "impressao_base": fingerprint(record, {}),
    }
    base.update(overrides)
    return Proposal(**base)


def test_apply_proposals_requires_matching_evidence():
    record = {"id": "dem", "nome": "antigo"}
    records = {"departamentos": {"dem": record}}
    digests = {"departamentos": {"dem": fingerprint(record, {})}}

    updated, outcome = apply_proposals((_proposal(record),), records, digests)
    assert updated["departamentos"]["dem"]["nome"] == "novo"
    assert record["nome"] == "antigo"
    assert len(outcome.aplicadas) == 1

    with pytest.raises(NormalizationError, match="impressão base divergente"):
        apply_proposals((_proposal(record, impressao_base="0" * 64),), records, digests)
    with pytest.raises(NormalizationError, match="valor observado divergente"):
        apply_proposals((_proposal(record, valor_observado="outro"),), records, digests)
    with pytest.raises(NormalizationError, match="não encontrado"):
        apply_proposals((_proposal(record, id="inexistente"),), records, digests)


def test_apply_proposals_skips_nested_fields_outside_the_model():
    record = {
        "id": "curso",
        "informacoes_academicas": [{"habilitacoes": ["Licenciatura"]}],
    }
    records = {"cursos": {"car|url": record}}
    digests = {"cursos": {"car|url": fingerprint(record, {})}}
    proposal = _proposal(
        record,
        dataset="cursos",
        id="car|url",
        campo="/informacoes_academicas/0/habilitacoes",
        valor_observado=["Licenciatura"],
        valor_proposto=["Bacharel em Engenharia Agrícola"],
        impressao_base=digests["cursos"]["car|url"],
    )
    updated, outcome = apply_proposals((proposal,), records, digests)
    assert updated["cursos"]["car|url"] == record
    assert outcome.aplicadas == ()
    assert len(outcome.ignoradas) == 1


def test_load_proposals_rejects_ambiguous_documents(tmp_path):
    real = json.loads(
        (ROOT / "reviews/2026-10-22-pendencias/normalizacoes-propostas.json").read_text(
            encoding="utf-8"
        )
    )
    assert (
        len(load_proposals(ROOT / "reviews/2026-10-22-pendencias/normalizacoes-propostas.json"))
        == 2
    )

    duplicate = json.loads(json.dumps(real))
    duplicate["propostas"].append(duplicate["propostas"][0])
    path = tmp_path / "duplicado.json"
    path.write_text(json.dumps(duplicate, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(NormalizationError, match="duplicada"):
        load_proposals(path)

    no_change = json.loads(json.dumps(real))
    no_change["propostas"][0]["valor_proposto"] = no_change["propostas"][0]["valor_observado"]
    path = tmp_path / "sem-alteracao.json"
    path.write_text(json.dumps(no_change, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(NormalizationError, match="sem alteração"):
        load_proposals(path)

    bad_digest = json.loads(json.dumps(real))
    bad_digest["propostas"][0]["impressao_base"] = "x"
    path = tmp_path / "hash-invalido.json"
    path.write_text(json.dumps(bad_digest, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(NormalizationError, match="impressão base inválida"):
        load_proposals(path)
