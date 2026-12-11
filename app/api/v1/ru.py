from fastapi import APIRouter

from app.api.v1.dependencies import RuCardapioDep, RuOperacionalDep
from app.api.v1.responses import SINGLETON_ERRORS
from app.schemas.ru import Cardapio, Ru

router = APIRouter(prefix="/ru", tags=["Restaurante Universitário"])


@router.get("", response_model=Ru, responses=SINGLETON_ERRORS)
async def get_ru(cardapio: RuCardapioDep, operacional: RuOperacionalDep):
    return Ru(nome="Restaurante Universitário", cardapio=cardapio, operacional=operacional)


@router.get("/cardapio", response_model=Cardapio, responses=SINGLETON_ERRORS)
async def get_cardapio(cardapio: RuCardapioDep):
    return cardapio
