from collections.abc import Iterable
from typing import TypeVar

from app.core.normalize import fold
from app.schemas.common import Page, PageMeta

T = TypeVar("T")


def same_text(value: str | None, expected: str) -> bool:
    """Compara textos sem diferenciar acentos, maiúsculas ou espaços repetidos."""
    return value is not None and fold(value) == fold(expected)


def search_by_name(records: Iterable[T], q: str) -> tuple[T, ...]:
    """Mantém os registros cujo nome contém todos os termos da busca, em qualquer ordem."""
    terms = fold(q).split()
    if not terms:
        return ()
    return tuple(item for item in records if all(term in fold(item.nome) for term in terms))


def paginate(records: Iterable[T], page: int, page_size: int) -> Page[T]:
    ordered = sorted(records, key=lambda record: (record.nome.casefold(), record.id))
    total = len(ordered)
    start = (page - 1) * page_size
    return Page(
        data=ordered[start : start + page_size],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )
