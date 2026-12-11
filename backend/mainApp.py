import logging

import requests
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from spotipy.exceptions import SpotifyException, SpotifyOauthError

from backend.api.routes import router
from backend.core.autenticar_spotify import (
    SpotifyAuthorizationRequired,
    SpotifyConfigurationError,
    SpotifyIntegrationError,
)

logger = logging.getLogger(__name__)
app = FastAPI(title="Local to Spotify API", version="1.0.0")
app.include_router(router)


@app.get("/", include_in_schema=False)
def home() -> dict[str, str]:
    return {"mensagem": "Olá mundo"}


@app.exception_handler(SpotifyAuthorizationRequired)
async def spotify_authorization_required(
    request: Request, error: SpotifyAuthorizationRequired
) -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={
            "detail": {
                "code": "spotify_authorization_required",
                "message": str(error),
                "authorization_endpoint": "/api/v1/auth/authorize",
            }
        },
    )


@app.exception_handler(SpotifyConfigurationError)
async def spotify_configuration_error(
    request: Request, error: SpotifyConfigurationError
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": {
                "code": "spotify_configuration_error",
                "message": "A integração com o Spotify não está configurada.",
            }
        },
    )


@app.exception_handler(SpotifyIntegrationError)
@app.exception_handler(SpotifyOauthError)
@app.exception_handler(requests.exceptions.RequestException)
async def spotify_integration_error(
    request: Request, error: Exception
) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={
            "detail": {
                "code": "spotify_error",
                "message": "Falha na comunicação com o Spotify.",
            }
        },
    )


@app.exception_handler(SpotifyException)
async def spotify_api_error(
    request: Request, error: SpotifyException
) -> JSONResponse:
    if error.http_status == 401:
        return await spotify_authorization_required(
            request,
            SpotifyAuthorizationRequired(
                "A autorização do Spotify expirou ou foi revogada."
            ),
        )
    return await spotify_integration_error(request, error)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
    logger.error("Erro inesperado ao processar uma requisição da API.")
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "code": "internal_server_error",
                "message": "Ocorreu um erro interno no servidor.",
            }
        },
    )
