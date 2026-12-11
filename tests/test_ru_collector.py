from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app.collectors.ru import (
    RuSourceError,
    build_preview,
    collect_ru,
    infer_dates,
)

FIXTURE = Path(__file__).parent / "fixtures" / "ru_page.html"
CAPTURED_AT = datetime(2026, 11, 30, 13, 35, tzinfo=UTC)


def _fixture() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_collects_weekly_menu():
    cardapio, _ = collect_ru(_fixture(), CAPTURED_AT)

    assert cardapio.periodo.inicio == date(2026, 11, 30)
    assert cardapio.periodo.fim == date(2026, 12, 4)
    assert cardapio.ano_inferido is True
    assert [dia.data for dia in cardapio.dias] == [
        date(2026, 11, 30),
        date(2026, 12, 1),
        date(2026, 12, 2),
        date(2026, 12, 3),
        date(2026, 12, 4),
    ]
    assert cardapio.dias[0].dia_semana == "segunda-feira"
    assert cardapio.dias[-1].dia_semana == "sexta-feira"
    assert cardapio.dias[0].rotulo_origem == "30/11"
    assert cardapio.dias[0].tradicional == ["Prato Tradicional A", "Acompanhamento A"]
    assert cardapio.dias[0].vegetariano == ["Prato Vegetariano A", "Acompanhamento A"]
    assert "sujeito a alterações" in cardapio.aviso
    assert cardapio.fonte.source_id == "ru_uem"
    assert cardapio.fonte.url.host == "ru.uem.br"


def test_collects_operational_info():
    _, operacional = collect_ru(_fixture(), CAPTURED_AT)

    assert operacional.horarios.refeicoes[0].id == "cafe-da-manha"
    assert operacional.horarios.refeicoes[0].inicio == "06:40"
    assert operacional.horarios.refeicoes[0].fim == "07:40"
    assert [item.id for item in operacional.horarios.venda_tickets] == ["almoco", "jantar"]
    assert operacional.horarios.venda_tickets[1].inicio == "18:00"
    assert operacional.horarios.almoxarifado[0].id == "recebimento-mercadorias"
    assert operacional.horarios.administrativo[1].fim == "17:30"

    precos = {preco.id: preco for preco in operacional.precos}
    assert precos["alunos"].valor_centavos == 390
    assert precos["servidores-ate-3-salarios"].descricao == "Renda de até 3 salários mínimos"
    assert precos["servidores-acima-de-3-salarios"].valor_centavos == 1000
    assert precos["comunidade-externa"].valor_centavos == 1900
    assert precos["cafe-da-manha"].valor_centavos == 200
    assert all(preco.moeda == "BRL" for preco in operacional.precos)

    assert [forma.value for forma in operacional.pagamento.formas] == [
        "debito",
        "credito",
        "pix",
        "dinheiro",
    ]
    assert {item.publico for item in operacional.identificacao.exigencias} == {
        "alunos",
        "servidores",
    }
    assert "documento oficial com foto" in operacional.identificacao.alternativa

    entrega = operacional.fornecedores.entrega
    assert [item.id for item in entrega.horarios] == ["manha", "tarde"]
    assert "Ordem de Fornecimento" in entrega.observacao
    assert len(operacional.fornecedores.documentacao.paragrafos) == 2
    assert "§ 1º" in operacional.fornecedores.documentacao.paragrafos[0]
    assert "depósito bancário" in operacional.fornecedores.pagamento.texto
    assert operacional.fornecedores.pagamento.consulta_url is None

    endereco = operacional.endereco
    assert endereco.cep == "87000-000"
    assert endereco.cidade == "Maringá"
    assert endereco.uf == "PR"
    assert endereco.telefone == "(44) 3000-0000"
    assert "Avenida Exemplo" in endereco.texto
    assert operacional.contatos.emails == ["sec-ru@exemplo.test", "compras-ru@exemplo.test"]
    assert operacional.contatos.telefones == ["(44) 3000-0000"]


def test_preview_is_not_publishable():
    cardapio, operacional = collect_ru(_fixture(), CAPTURED_AT)
    preview = build_preview(cardapio, operacional, FIXTURE)

    assert preview["modo"] == "previa"
    assert preview["publicavel"] is False
    assert preview["entrada"] == FIXTURE.name
    assert preview["cardapio"]["periodo"]["inicio"] == "2026-11-30"
    assert preview["operacional"]["contatos"]["emails"] == [
        "sec-ru@exemplo.test",
        "compras-ru@exemplo.test",
    ]


def test_ignores_personal_contacts():
    _, operacional = collect_ru(_fixture(), CAPTURED_AT)
    serialized = operacional.model_dump_json()

    assert "pessoa.ficticia@exemplo.test" not in serialized
    assert "Nome Fictício" not in serialized


def test_infers_year_across_new_year():
    datas = infer_dates(
        ["29/12", "30/12", "31/12", "01/01", "02/01"],
        datetime(2026, 1, 2, 12, 0, tzinfo=UTC),
    )

    assert datas == [
        date(2025, 12, 29),
        date(2025, 12, 30),
        date(2025, 12, 31),
        date(2026, 1, 1),
        date(2026, 1, 2),
    ]


def test_rejects_weekend_dates():
    with pytest.raises(RuSourceError, match="semana válida"):
        infer_dates(["05/12", "06/12"], datetime(2026, 12, 1, 12, 0, tzinfo=UTC))


def test_rejects_dates_outside_one_week():
    with pytest.raises(RuSourceError, match="semana válida"):
        infer_dates(["30/11", "08/12"], datetime(2026, 11, 30, 12, 0, tzinfo=UTC))


def test_rejects_unknown_payment_form():
    html = _fixture().replace("<span>Dinheiro</span>", "<span>Cheque</span>")

    with pytest.raises(RuSourceError, match="forma de pagamento desconhecida"):
        collect_ru(html, CAPTURED_AT)


def test_rejects_unknown_price_category():
    html = _fixture().replace("Comunidade Externa", "Visitantes")

    with pytest.raises(RuSourceError, match="categoria de preço desconhecida"):
        collect_ru(html, CAPTURED_AT)


def test_rejects_unknown_hour_label():
    html = _fixture().replace("Período do jantar", "Período da noite")

    with pytest.raises(RuSourceError, match="horário desconhecido"):
        collect_ru(html, CAPTURED_AT)


def test_discards_days_with_duplicate_dates():
    html = _fixture().replace("<strong>03/12</strong>", "<strong>02/12</strong>")

    cardapio, _ = collect_ru(html, CAPTURED_AT)

    assert [dia.data for dia in cardapio.dias] == [
        date(2026, 11, 30),
        date(2026, 12, 1),
        date(2026, 12, 4),
    ]
    assert cardapio.periodo.inicio == date(2026, 11, 30)
    assert cardapio.periodo.fim == date(2026, 12, 4)
    assert [dia.rotulo_origem for dia in cardapio.dias_descartados] == ["02/12", "02/12"]
    assert cardapio.dias_descartados[0].tradicional != cardapio.dias_descartados[1].tradicional
    assert all("não pode ser comprovado" in dia.motivo for dia in cardapio.dias_descartados)


def test_keeps_no_discarded_days_when_dates_are_unique():
    cardapio, _ = collect_ru(_fixture(), CAPTURED_AT)

    assert cardapio.dias_descartados == []


def test_rejects_menu_when_every_date_is_duplicated():
    html = _fixture()
    for label in ("01/12", "02/12", "03/12", "04/12"):
        html = html.replace(f"<strong>{label}</strong>", "<strong>30/11</strong>")

    with pytest.raises(RuSourceError, match="sem dias com data única"):
        collect_ru(html, CAPTURED_AT)


def test_rejects_missing_option():
    html = _fixture().replace('class="ru-opcao vegetariano"', 'class="ru-opcao"')

    with pytest.raises(RuSourceError, match="opções inesperadas"):
        collect_ru(html, CAPTURED_AT)


def test_rejects_missing_section():
    html = _fixture().replace('<section class="card-unico-ru">', "<section>")

    with pytest.raises(RuSourceError, match="funcionamento"):
        collect_ru(html, CAPTURED_AT)
