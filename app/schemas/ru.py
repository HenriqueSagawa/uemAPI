"""Schemas do cardápio semanal e das informações operacionais do RU."""

import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, field_validator, model_validator

from app.schemas.common import Fonte, StrictModel

_ID = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
_HORARIO = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FormaPagamento(StrEnum):
    DEBITO = "debito"
    CREDITO = "credito"
    PIX = "pix"
    DINHEIRO = "dinheiro"


class Periodo(StrictModel):
    inicio: date
    fim: date

    @model_validator(mode="after")
    def require_order(self) -> "Periodo":
        if self.fim < self.inicio:
            raise ValueError("fim do período anterior ao início")
        return self


class DiaCardapio(StrictModel):
    data: date
    dia_semana: str = Field(min_length=1)
    rotulo_origem: str = Field(pattern=r"^\d{2}/\d{2}$")
    tradicional: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    vegetariano: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)


class DiaDescartado(StrictModel):
    """Linha do cardápio publicada pela fonte, mas sem data comprovável."""

    rotulo_origem: str = Field(pattern=r"^\d{2}/\d{2}$")
    motivo: str = Field(min_length=1)
    tradicional: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    vegetariano: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)


class Cardapio(StrictModel):
    fonte: Fonte
    periodo: Periodo
    ano_inferido: bool
    aviso: str = Field(min_length=1)
    dias: list[DiaCardapio] = Field(min_length=1)
    dias_descartados: list[DiaDescartado] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_consistent_week(self) -> "Cardapio":
        datas = [dia.data for dia in self.dias]
        if len(set(datas)) != len(datas):
            raise ValueError("datas duplicadas no cardápio")
        if datas != sorted(datas):
            raise ValueError("dias fora de ordem")
        if datas[0] != self.periodo.inicio or datas[-1] != self.periodo.fim:
            raise ValueError("período divergente dos dias publicados")
        semanas = {(data.isocalendar().year, data.isocalendar().week) for data in datas}
        if len(semanas) != 1:
            raise ValueError("dias não pertencem à mesma semana ISO")
        if any(data.weekday() >= 5 for data in datas):
            raise ValueError("cardápio inclui data de fim de semana")
        return self


class CardapioDoDia(DiaCardapio):
    """Um único dia do cardápio semanal, com a proveniência e o aviso da semana."""

    ano_inferido: bool
    aviso: str = Field(min_length=1)
    fonte: Fonte


class Horario(StrictModel):
    id: str = Field(pattern=_ID)
    rotulo: str = Field(min_length=1)
    inicio: str = Field(pattern=_HORARIO)
    fim: str = Field(pattern=_HORARIO)
    texto_original: str = Field(min_length=1)

    @model_validator(mode="after")
    def require_order(self) -> "Horario":
        if self.inicio >= self.fim:
            raise ValueError("horário inicial não anterior ao final")
        return self


class Horarios(StrictModel):
    refeicoes: list[Horario] = Field(min_length=1)
    venda_tickets: list[Horario] = Field(min_length=1)
    almoxarifado: list[Horario]
    administrativo: list[Horario]


class Preco(StrictModel):
    id: str = Field(pattern=_ID)
    categoria: str = Field(min_length=1)
    descricao: str | None = None
    valor_centavos: int = Field(ge=0)
    moeda: Literal["BRL"] = "BRL"
    texto_original: str = Field(min_length=1)


class Pagamento(StrictModel):
    formas: list[FormaPagamento] = Field(min_length=1)
    aviso: str = Field(min_length=1)

    @field_validator("formas")
    @classmethod
    def require_unique(cls, value: list[FormaPagamento]) -> list[FormaPagamento]:
        if len(set(value)) != len(value):
            raise ValueError("formas de pagamento duplicadas")
        return value


class ExigenciaIdentificacao(StrictModel):
    publico: str = Field(pattern=_ID)
    documento: str = Field(min_length=1)


class Identificacao(StrictModel):
    exigencias: list[ExigenciaIdentificacao] = Field(min_length=1)
    alternativa: str = Field(min_length=1)


class EntregaFornecedores(StrictModel):
    horarios: list[Horario] = Field(min_length=1)
    observacao: str = Field(min_length=1)


class DocumentacaoFornecedores(StrictModel):
    alerta: str = Field(min_length=1)
    paragrafos: list[str]


class PagamentoFornecedores(StrictModel):
    texto: str = Field(min_length=1)
    consulta_url: HttpUrl | None = None


class Fornecedores(StrictModel):
    entrega: EntregaFornecedores
    documentacao: DocumentacaoFornecedores
    pagamento: PagamentoFornecedores


class Endereco(StrictModel):
    texto: str = Field(min_length=1)
    cep: str = Field(pattern=r"^\d{5}-\d{3}$")
    cidade: str = Field(min_length=1)
    uf: str = Field(pattern=r"^[A-Z]{2}$")
    telefone: str | None = None


class Contatos(StrictModel):
    emails: list[str]
    telefones: list[str]

    @field_validator("emails")
    @classmethod
    def require_emails(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("e-mails duplicados")
        if any(_EMAIL.fullmatch(email) is None for email in value):
            raise ValueError("e-mail inválido")
        return value


class Operacional(StrictModel):
    fonte: Fonte
    horarios: Horarios
    precos: list[Preco] = Field(min_length=1)
    pagamento: Pagamento
    identificacao: Identificacao
    fornecedores: Fornecedores
    endereco: Endereco
    contatos: Contatos


class Ru(StrictModel):
    id: Literal["ru"] = "ru"
    nome: str = Field(min_length=1)
    cardapio: Cardapio
    operacional: Operacional
