from fastapi import APIRouter

from app.api.v1.dependencies import HojeDep, RuCardapioDep, RuOperacionalDep
from app.api.v1.responses import DAY_ERRORS, SINGLETON_ERRORS
from app.core.errors import ApiError
from app.schemas.ru import Cardapio, CardapioDoDia, Ru

router = APIRouter(prefix="/ru", tags=["Restaurante Universitário"])


@router.get("", response_model=Ru, responses=SINGLETON_ERRORS)
async def get_ru(cardapio: RuCardapioDep, operacional: RuOperacionalDep):
    return Ru(nome="Restaurante Universitário", cardapio=cardapio, operacional=operacional)


@router.get("/cardapio", response_model=Cardapio, responses=SINGLETON_ERRORS)
async def get_cardapio(cardapio: RuCardapioDep):
    return cardapio


@router.get("/hoje", response_model=CardapioDoDia, responses=DAY_ERRORS)
async def get_hoje(cardapio: RuCardapioDep, hoje: HojeDep):
    dia = next((dia for dia in cardapio.dias if dia.data == hoje), None)
    if dia is None:
        mensagem = "Não há cardápio publicado para hoje"
        # O rótulo dd/mm não tem ano: só vale dentro da semana publicada.
        mesma_semana = hoje.isocalendar()[:2] == cardapio.periodo.inicio.isocalendar()[:2]
        rotulo = hoje.strftime("%d/%m")
        if mesma_semana and any(d.rotulo_origem == rotulo for d in cardapio.dias_descartados):
            mensagem = (
                "A fonte publica mais de um cardápio para hoje; "
                "consulte dias_descartados em /v1/ru/cardapio"
            )
        raise ApiError(404, "not_found", mensagem, {"data": hoje.isoformat()})
    return CardapioDoDia(
        **dia.model_dump(),
        ano_inferido=cardapio.ano_inferido,
        aviso=cardapio.aviso,
        fonte=cardapio.fonte,
    )
