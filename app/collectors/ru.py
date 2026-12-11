"""Prévia local do cardápio e das informações operacionais do RU."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from app.core.normalize import fold
from app.schemas.common import Fonte
from app.schemas.ru import (
    Cardapio,
    Contatos,
    DiaCardapio,
    DiaDescartado,
    DocumentacaoFornecedores,
    Endereco,
    EntregaFornecedores,
    ExigenciaIdentificacao,
    FormaPagamento,
    Fornecedores,
    Horario,
    Horarios,
    Identificacao,
    Operacional,
    Pagamento,
    PagamentoFornecedores,
    Periodo,
    Preco,
)

SOURCE_URL = "https://ru.uem.br/"
SOURCE_ID = "ru_uem"

VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

DUPLICATE_DATE_REASON = (
    "A fonte publica a mesma data em mais de uma linha; o dia real não pode ser comprovado."
)
DATE_LABEL = re.compile(r"^(?P<dia>\d{2})/(?P<mes>\d{2})$")
TIME_RANGE = re.compile(r"^(?P<h1>\d{1,2})h(?P<m1>\d{2})\s+às\s+(?P<h2>\d{1,2})h(?P<m2>\d{2})$")
PRICE = re.compile(r"^R\$\s*(?P<reais>\d{1,3}(?:\.\d{3})*|\d+),(?P<centos>\d{2})$")
CEP = re.compile(r"CEP:\s*(?P<cep>\d{5}-\d{3})\s*[—–-]\s*(?P<cidade>[^/\n]+)/(?P<uf>[A-Z]{2})")
WHITESPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([,.;:])")

DIAS_SEMANA = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)

PRICE_IDS = {
    ("alunos", ""): "alunos",
    ("servidores", "renda de ate 3 salarios minimos"): "servidores-ate-3-salarios",
    ("servidores", "renda acima de 3 salarios minimos"): "servidores-acima-de-3-salarios",
    ("comunidade externa", ""): "comunidade-externa",
    ("cafe da manha", "exclusivo para alunos e servidores"): "cafe-da-manha",
}

FORMAS_PAGAMENTO = {
    "debito": FormaPagamento.DEBITO,
    "credito": FormaPagamento.CREDITO,
    "pix": FormaPagamento.PIX,
    "dinheiro": FormaPagamento.DINHEIRO,
}

PUBLICOS_IDENTIFICACAO = {"alunos": "alunos", "servidores": "servidores"}

GRUPOS_FUNCIONAMENTO = {
    "refeicoes": "refeicoes",
    "venda de tickets": "venda_tickets",
    "almoxarifado": "almoxarifado",
    "administrativo": "administrativo",
}

HORARIOS_POR_GRUPO = {
    "refeicoes": {"cafe da manha": "cafe-da-manha"},
    "venda_tickets": {"periodo do almoco": "almoco", "periodo do jantar": "jantar"},
    "almoxarifado": {
        "recebimento de mercadorias": "recebimento-mercadorias",
        "periodo da tarde": "tarde",
    },
    "administrativo": {"periodo da manha": "manha", "periodo da tarde": "tarde"},
}

HORARIOS_ENTREGA = {"periodo da manha": "manha", "periodo da tarde": "tarde"}


class RuSourceError(ValueError):
    """A página local não corresponde à estrutura esperada do RU."""


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_Node | str] = field(default_factory=list)

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())


class _TreeParser(HTMLParser):
    """Constrói uma árvore mínima; o HTML do RU é profundo demais para um estado único."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def _walk(node: _Node) -> Iterator[_Node]:
    yield node
    for child in node.children:
        if isinstance(child, _Node):
            yield from _walk(child)


def _find_all(node: _Node, tag: str | None = None, cls: str | None = None) -> list[_Node]:
    return [
        item
        for item in _walk(node)
        if (tag is None or item.tag == tag) and (cls is None or cls in item.classes())
    ]


def _require_one(node: _Node, tag: str | None, cls: str | None, label: str) -> _Node:
    found = _find_all(node, tag, cls)
    if len(found) != 1:
        raise RuSourceError(f"{label}: esperado exatamente um elemento, encontrado {len(found)}")
    return found[0]


def _collect_text(node: _Node | str, parts: list[str], breaks: bool) -> None:
    if isinstance(node, str):
        parts.append(node)
    elif node.tag in {"script", "style"}:
        return
    elif node.tag == "br":
        if breaks:
            parts.append("\n")
        else:
            parts.append(" ")
    else:
        for child in node.children:
            _collect_text(child, parts, breaks)


def _text(node: _Node | str) -> str:
    parts: list[str] = []
    _collect_text(node, parts, breaks=False)
    value = " ".join(" ".join(parts).split())
    return WHITESPACE_BEFORE_PUNCTUATION.sub(r"\1", value)


def _multiline(node: _Node | str) -> str:
    parts: list[str] = []
    _collect_text(node, parts, breaks=True)
    lines = [" ".join(line.split()) for line in "".join(parts).split("\n")]
    return "\n".join(line for line in lines if line)


def _direct_text(node: _Node) -> str:
    return " ".join(" ".join(child for child in node.children if isinstance(child, str)).split())


def _parse_time_range(value: str) -> tuple[str, str]:
    match = TIME_RANGE.fullmatch(value)
    if match is None:
        raise RuSourceError(f"horário inesperado: {value}")
    hours = (int(match.group("h1")), int(match.group("h2")))
    minutes = (int(match.group("m1")), int(match.group("m2")))
    if any(hour > 23 for hour in hours) or any(minute > 59 for minute in minutes):
        raise RuSourceError(f"horário inválido: {value}")
    return (
        f"{hours[0]:02d}:{minutes[0]:02d}",
        f"{hours[1]:02d}:{minutes[1]:02d}",
    )


def _horario(rotulo: str, valor: str, horario_id: str) -> Horario:
    inicio, fim = _parse_time_range(valor)
    return Horario(
        id=horario_id,
        rotulo=rotulo,
        inicio=inicio,
        fim=fim,
        texto_original=valor,
    )


def infer_dates(rotulos: list[str], consultado_em: datetime) -> list[date]:
    """Infere o ano das datas dd/mm escolhendo a semana mais próxima da captura."""
    if not rotulos:
        raise RuSourceError("cardápio sem datas")
    parsed: list[tuple[int, int]] = []
    for rotulo in rotulos:
        match = DATE_LABEL.fullmatch(rotulo)
        if match is None:
            raise RuSourceError(f"data inesperada: {rotulo}")
        parsed.append((int(match.group("dia")), int(match.group("mes"))))

    def build(base_year: int) -> list[date] | None:
        dates: list[date] = []
        year = base_year
        for day, month in parsed:
            try:
                current = date(year, month, day)
            except ValueError:
                return None
            if dates and current <= dates[-1]:
                year += 1
                try:
                    current = date(year, month, day)
                except ValueError:
                    return None
            if dates and current <= dates[-1]:
                return None
            dates.append(current)
        if any(item.weekday() >= 5 for item in dates):
            return None
        weeks = {(item.isocalendar().year, item.isocalendar().week) for item in dates}
        if len(weeks) != 1:
            return None
        return dates

    def distance(dates: list[date]) -> int:
        reference = consultado_em.date()
        return min(abs((item - reference).days) for item in dates)

    candidates: list[tuple[int, list[date]]] = []
    seen: set[tuple[date, ...]] = set()
    for year in range(consultado_em.year - 1, consultado_em.year + 2):
        dates = build(year)
        if dates is None or tuple(dates) in seen:
            continue
        seen.add(tuple(dates))
        candidates.append((distance(dates), dates))
    if not candidates:
        raise RuSourceError("não foi possível inferir uma semana válida para o cardápio")
    best = min(item[0] for item in candidates)
    winners = [dates for dist, dates in candidates if dist == best]
    if len(winners) != 1:
        raise RuSourceError("inferência de ano ambígua; revisão manual necessária")
    return winners[0]


def _dishes(option: _Node, rotulo: str) -> list[str]:
    lista = _require_one(option, "ul", "ru-prato", f"pratos de {rotulo}")
    items = _find_all(lista, "li")
    values = [_text(item) for item in items]
    if not values or any(not value for value in values):
        raise RuSourceError(f"pratos vazios em {rotulo}")
    return values


def _parse_cardapio(root: _Node, fonte: Fonte, consultado_em: datetime) -> Cardapio:
    cardapio_node = _require_one(root, "div", "ru-cardapio", "cardápio")
    aviso_node = _require_one(cardapio_node, "p", "ru-aviso-texto", "aviso do cardápio")
    dias_node = _require_one(cardapio_node, "div", "ru-dias", "lista de dias")

    day_nodes = _find_all(dias_node, "div", "ru-dia")
    if not day_nodes:
        raise RuSourceError("cardápio sem dias")
    rotulos: list[str] = []
    opcoes: list[tuple[str, list[str], list[str]]] = []
    for day in day_nodes:
        data_node = _require_one(day, "div", "ru-data", "data do dia")
        strong = _find_all(data_node, "strong")
        if len(strong) != 1:
            raise RuSourceError("data do dia sem um único destaque")
        rotulo = _text(strong[0])
        if DATE_LABEL.fullmatch(rotulo) is None:
            raise RuSourceError(f"data inesperada: {rotulo}")
        rotulos.append(rotulo)

        options = _find_all(day, "div", "ru-opcao")
        tradicional = [item for item in options if "tradicional" in item.classes()]
        vegetariano = [item for item in options if "vegetariano" in item.classes()]
        if len(options) != 2 or len(tradicional) != 1 or len(vegetariano) != 1:
            raise RuSourceError(f"opções inesperadas para {rotulo}")

        opcoes.append((rotulo, _dishes(tradicional[0], rotulo), _dishes(vegetariano[0], rotulo)))

    repetidos = {rotulo for rotulo in rotulos if rotulos.count(rotulo) > 1}
    descartados = [
        DiaDescartado(
            rotulo_origem=rotulo,
            motivo=DUPLICATE_DATE_REASON,
            tradicional=tradicional,
            vegetariano=vegetariano,
        )
        for rotulo, tradicional, vegetariano in opcoes
        if rotulo in repetidos
    ]
    validos = [item for item in opcoes if item[0] not in repetidos]
    if not validos:
        raise RuSourceError("cardápio sem dias com data única")
    datas = infer_dates([item[0] for item in validos], consultado_em)
    dias = [
        DiaCardapio(
            data=data,
            dia_semana=DIAS_SEMANA[data.weekday()],
            rotulo_origem=rotulo,
            tradicional=tradicional,
            vegetariano=vegetariano,
        )
        for data, (rotulo, tradicional, vegetariano) in zip(datas, validos, strict=True)
    ]
    return Cardapio(
        fonte=fonte,
        periodo=Periodo(inicio=datas[0], fim=datas[-1]),
        ano_inferido=True,
        aviso=_text(aviso_node),
        dias=dias,
        dias_descartados=descartados,
    )


def _parse_precos(root: _Node) -> list[Preco]:
    lista = _require_one(root, "div", "valores-ru-lista", "lista de preços")
    articles = _find_all(lista, "article", "valor-item")
    if not articles:
        raise RuSourceError("lista de preços vazia")
    precos: list[Preco] = []
    seen: set[str] = set()
    for article in articles:
        category_node = _require_one(article, "div", "valor-item-categoria", "categoria de preço")
        categoria = _direct_text(category_node)
        small = _find_all(category_node, "small")
        descricao = _text(small[0]) if len(small) == 1 else None
        price_node = _require_one(article, "div", "valor-item-preco", "valor do preço")
        valor = _text(price_node)
        match = PRICE.fullmatch(valor)
        if match is None:
            raise RuSourceError(f"preço inesperado: {valor}")
        key = (fold(categoria), fold(descricao) if descricao else "")
        price_id = PRICE_IDS.get(key)
        if price_id is None:
            raise RuSourceError(f"categoria de preço desconhecida: {categoria} / {descricao}")
        if price_id in seen:
            raise RuSourceError(f"preço duplicado: {price_id}")
        seen.add(price_id)
        centavos = int(match.group("reais").replace(".", "")) * 100 + int(match.group("centos"))
        precos.append(
            Preco(
                id=price_id,
                categoria=categoria,
                descricao=descricao,
                valor_centavos=centavos,
                texto_original=valor,
            )
        )
    expected = {
        "alunos",
        "servidores-ate-3-salarios",
        "servidores-acima-de-3-salarios",
        "comunidade-externa",
        "cafe-da-manha",
    }
    if seen != expected:
        raise RuSourceError(f"categorias de preço divergentes: ausentes={sorted(expected - seen)}")
    return precos


def _parse_pagamento(root: _Node) -> Pagamento:
    bloco = _require_one(root, "div", "pagamento-bloco", "formas de pagamento")
    formas: list[FormaPagamento] = []
    for item in _find_all(bloco, "div", "forma-item"):
        spans = _find_all(item, "span")
        if len(spans) != 1:
            raise RuSourceError("forma de pagamento sem um único rótulo")
        label = _text(spans[0])
        forma = FORMAS_PAGAMENTO.get(fold(label))
        if forma is None:
            raise RuSourceError(f"forma de pagamento desconhecida: {label}")
        formas.append(forma)
    if not formas:
        raise RuSourceError("formas de pagamento ausentes")
    info = _find_all(bloco, "div", "formas-info")
    if len(info) != 1 or len(_find_all(info[0], "span")) != 1:
        raise RuSourceError("aviso de pagamento ausente")
    return Pagamento(formas=formas, aviso=_text(_find_all(info[0], "span")[0]))


def _parse_identificacao(root: _Node) -> Identificacao:
    lista = _require_one(root, "ul", "identificacao-lista", "identificação obrigatória")
    exigencias: list[ExigenciaIdentificacao] = []
    for item in _find_all(lista, "li"):
        span = _require_one(item, "span", None, "exigência de identificação")
        strong = _find_all(span, "strong")
        if len(strong) != 1:
            raise RuSourceError("público da identificação ausente")
        publico = _text(strong[0]).rstrip(":")
        documento = " ".join(_text(span).split()).removeprefix(_text(strong[0])).strip()
        if not documento:
            raise RuSourceError(f"documento ausente para {publico}")
        publico_id = PUBLICOS_IDENTIFICACAO.get(fold(publico))
        if publico_id is None:
            raise RuSourceError(f"público de identificação desconhecido: {publico}")
        exigencias.append(ExigenciaIdentificacao(publico=publico_id, documento=documento))
    if not exigencias:
        raise RuSourceError("exigências de identificação ausentes")
    aviso = _require_one(root, "p", "identificacao-aviso", "aviso de identificação")
    return Identificacao(exigencias=exigencias, alternativa=_text(aviso))


def _parse_horarios(root: _Node) -> Horarios:
    section = _require_one(root, "section", "card-unico-ru", "funcionamento")
    groups: dict[str, list[Horario]] = {}
    for article in _find_all(section, "article", "info-centro"):
        title = _require_one(article, "h3", "section-title", "título do funcionamento")
        group = GRUPOS_FUNCIONAMENTO.get(fold(_text(title)))
        if group is None:
            raise RuSourceError(f"grupo de funcionamento desconhecido: {_text(title)}")
        if group in groups:
            raise RuSourceError(f"grupo de funcionamento duplicado: {group}")
        items: list[Horario] = []
        for item in _find_all(article, "div", "horario-item"):
            rotulo = _require_one(item, "span", "horario-rotulo", "rótulo de horário")
            valor = _require_one(item, "span", "horario-valor", "valor de horário")
            label = _text(rotulo)
            horario_id = HORARIOS_POR_GRUPO[group].get(fold(label))
            if horario_id is None:
                raise RuSourceError(f"horário desconhecido em {group}: {label}")
            items.append(_horario(label, _text(valor), horario_id))
        groups[group] = items
    missing = set(GRUPOS_FUNCIONAMENTO.values()) - set(groups)
    if missing:
        raise RuSourceError(f"grupos de funcionamento ausentes: {sorted(missing)}")
    return Horarios(
        refeicoes=groups["refeicoes"],
        venda_tickets=groups["venda_tickets"],
        almoxarifado=groups["almoxarifado"],
        administrativo=groups["administrativo"],
    )


def _parse_fornecedores(root: _Node) -> tuple[Fornecedores, Endereco, list[str]]:
    section = _require_one(root, "section", "fornecedores-pulldown", "fornecedores")

    entrega_items: list[Horario] = []
    for item in _find_all(section, "div", "entrega-horario"):
        spans = _find_all(item, "span")
        strong = _find_all(item, "strong")
        if len(spans) != 1 or len(strong) != 1:
            raise RuSourceError("horário de entrega incompleto")
        label = _text(spans[0])
        horario_id = HORARIOS_ENTREGA.get(fold(label))
        if horario_id is None:
            raise RuSourceError(f"horário de entrega desconhecido: {label}")
        entrega_items.append(_horario(label, _text(strong[0]), horario_id))
    if not entrega_items:
        raise RuSourceError("horários de entrega ausentes")
    observacao = _require_one(section, "p", "entrega-observacao", "observação de entrega")

    alerta = _require_one(section, "p", "documentacao-alerta", "alerta de documentação")
    paragrafos = [_text(item) for item in _find_all(section, "div", "documentacao-paragrafo")]

    payment_text = _require_one(section, "div", "pagamentos-texto", "texto de pagamento")
    links = _find_all(section, "a", "pagamentos-botao")
    if len(links) != 1:
        raise RuSourceError("consulta de pagamentos sem um único link")
    href = links[0].attrs.get("href", "")
    consulta_url = None if href in {"", "#"} else href
    if consulta_url is not None:
        parsed = urlsplit(consulta_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise RuSourceError(f"URL de consulta de pagamentos inesperada: {href}")

    address_node = _require_one(section, "p", "fornecedores-endereco", "endereço")
    address_text = _multiline(address_node)
    match = CEP.search(address_text)
    if match is None:
        raise RuSourceError("CEP do RU não reconhecido")
    phones = [
        _text(item)
        for item in _find_all(address_node, "a")
        if item.attrs.get("href", "").startswith("tel:")
    ]
    telefone = phones[0] if len(phones) == 1 else None

    fornecedores = Fornecedores(
        entrega=EntregaFornecedores(
            horarios=entrega_items,
            observacao=_text(observacao),
        ),
        documentacao=DocumentacaoFornecedores(
            alerta=_text(alerta),
            paragrafos=paragrafos,
        ),
        pagamento=PagamentoFornecedores(
            texto=_text(payment_text),
            consulta_url=consulta_url,
        ),
    )
    endereco = Endereco(
        texto=address_text,
        cep=match.group("cep"),
        cidade=match.group("cidade").strip(),
        uf=match.group("uf"),
        telefone=telefone,
    )
    return fornecedores, endereco, [telefone] if telefone else []


def _parse_contatos(root: _Node, telefones: list[str]) -> Contatos:
    section = _require_one(root, "section", "contatos-pulldown", "contatos")
    general = _require_one(section, "div", "contato-ru-emails", "e-mails gerais")
    emails: list[str] = []
    for link in _find_all(general, "a", "contato-ru-email-link"):
        href = link.attrs.get("href", "")
        if not href.startswith("mailto:"):
            raise RuSourceError(f"e-mail sem link mailto: {href}")
        email = href.removeprefix("mailto:").strip()
        if email != _text(link):
            raise RuSourceError(f"e-mail divergente do rótulo: {email}")
        emails.append(email)
    if not emails:
        raise RuSourceError("e-mails gerais ausentes")
    return Contatos(emails=emails, telefones=telefones)


def collect_ru(html: str, consultado_em: datetime) -> tuple[Cardapio, Operacional]:
    """Extrai o cardápio e as informações operacionais da página principal do RU."""
    parser = _TreeParser()
    parser.feed(html)
    parser.close()
    if parser.stack != [parser.root]:
        raise RuSourceError("HTML do RU incompleto")

    fonte = Fonte(source_id=SOURCE_ID, url=SOURCE_URL, consultado_em=consultado_em)
    cardapio = _parse_cardapio(parser.root, fonte, consultado_em)
    fornecedores, endereco, telefones = _parse_fornecedores(parser.root)
    operacional = Operacional(
        fonte=fonte,
        horarios=_parse_horarios(parser.root),
        precos=_parse_precos(parser.root),
        pagamento=_parse_pagamento(parser.root),
        identificacao=_parse_identificacao(parser.root),
        fornecedores=fornecedores,
        endereco=endereco,
        contatos=_parse_contatos(parser.root, telefones),
    )
    return cardapio, operacional


def build_preview(cardapio: Cardapio, operacional: Operacional, html_path: Path) -> dict:
    return {
        "modo": "previa",
        "publicavel": False,
        "entrada": html_path.name,
        "proveniencia": {
            "fonte_url": (
                "O campo fonte.url aponta para a página principal do RU; "
                "não comprova a origem do arquivo local."
            ),
            "verificado_no_html": [
                "cardápio semanal",
                "preços por categoria",
                "formas de pagamento",
                "identificação obrigatória",
                "horários de funcionamento",
                "regras de fornecedores",
                "endereço",
                "e-mails gerais",
            ],
            "transformacoes_locais": [
                "ano das datas inferido a partir da semana mais próxima da captura",
                "preços convertidos para centavos",
                "horários normalizados para HH:MM",
                "contatos nominais e e-mails pessoais descartados",
            ],
            "cardapio_atualizado_automaticamente": True,
            "operacional_sujeito_a_revisao": True,
            "pendente": ["revisão dos registros", "condições de reutilização"],
        },
        "cardapio": cardapio.model_dump(mode="json"),
        "operacional": operacional.model_dump(mode="json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Gera uma prévia local do RU")
    parser.add_argument("--html", required=True, type=Path, help="arquivo HTML salvo localmente")
    parser.add_argument(
        "--consultado-em", required=True, help="data e hora com fuso da captura (ISO 8601)"
    )
    args = parser.parse_args()
    try:
        consultado_em = datetime.fromisoformat(args.consultado_em.replace("Z", "+00:00"))
        if consultado_em.tzinfo is None:
            raise ValueError("consultado_em precisa incluir fuso horário")
        html = args.html.read_text(encoding="utf-8")
        cardapio, operacional = collect_ru(html, consultado_em)
    except (OSError, UnicodeError, ValueError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            build_preview(cardapio, operacional, args.html),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
