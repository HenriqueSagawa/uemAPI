from typing import Annotated

from fastapi import Depends, Query, Request

from app.core.errors import ApiError
from app.schemas.ru import Cardapio, Operacional
from app.services.repository import Snapshot


async def get_snapshot(request: Request) -> Snapshot:
    snapshot: Snapshot | None = request.app.state.snapshot
    if snapshot is None:
        raise ApiError(503, "data_unavailable", "Dados aprovados indisponíveis")
    return snapshot


async def get_ru_cardapio(request: Request) -> Cardapio:
    cardapio: Cardapio | None = request.app.state.ru_cardapio
    if cardapio is None:
        raise ApiError(503, "data_unavailable", "Cardápio do RU indisponível")
    return cardapio


async def get_ru_operacional(request: Request) -> Operacional:
    operacional: Operacional | None = request.app.state.ru_operacional
    if operacional is None:
        raise ApiError(503, "data_unavailable", "Informações operacionais do RU indisponíveis")
    return operacional


SnapshotDep = Annotated[Snapshot, Depends(get_snapshot)]
RuCardapioDep = Annotated[Cardapio, Depends(get_ru_cardapio)]
RuOperacionalDep = Annotated[Operacional, Depends(get_ru_operacional)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
