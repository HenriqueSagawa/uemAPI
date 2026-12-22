import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import campi, centros, cursos, departamentos, health, ru
from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.services.repository import DatasetError, load_snapshot
from app.services.ru_repository import (
    RuDataError,
    load_ru_cardapio,
    load_ru_operacional,
)

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level.upper())

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            application.state.snapshot = load_snapshot(settings.data_dir)
        except DatasetError as exc:
            logger.warning("Snapshot aprovado indisponível: %s", exc)
            application.state.snapshot = None

        try:
            application.state.ru_cardapio = load_ru_cardapio(settings.data_dir)
        except RuDataError as exc:
            logger.warning("Cardápio do RU indisponível: %s", exc)
            application.state.ru_cardapio = None

        try:
            application.state.ru_operacional = load_ru_operacional(settings.data_dir)
        except RuDataError as exc:
            logger.warning("Informações operacionais do RU indisponíveis: %s", exc)
            application.state.ru_operacional = None
        yield

    application = FastAPI(
        title="uemAPI",
        description="API comunitária, independente e não oficial para dados públicos da UEM.",
        version=settings.version,
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.snapshot = None
    application.state.ru_cardapio = None
    application.state.ru_operacional = None
    # API pública, só de leitura e sem credenciais: qualquer origem pode consultá-la.
    application.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])
    register_error_handlers(application)
    for router in (
        campi.router,
        centros.router,
        departamentos.router,
        cursos.router,
        ru.router,
        health.router,
    ):
        application.include_router(router, prefix="/v1")
    return application


app = create_app()
