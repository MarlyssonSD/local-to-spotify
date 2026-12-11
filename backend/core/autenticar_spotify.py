import logging
import os
import secrets
import threading
import time
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from spotipy import Spotify
from spotipy.exceptions import SpotifyOauthError
from spotipy.oauth2 import SpotifyOAuth

import backend.core.config as config

logger = logging.getLogger(__name__)
logging.getLogger("spotipy.oauth2").setLevel(logging.WARNING)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE_PATH = PROJECT_ROOT / ".cache"
AUTHORIZATION_STATE_TTL = 600

load_dotenv(PROJECT_ROOT / ".env")

_oauth_lock = threading.Lock()
_state_lock = threading.Lock()
_pending_states: dict[str, float] = {}


class SpotifyConfigurationError(Exception):
    """Raised when required Spotify environment variables are missing."""


class SpotifyAuthorizationRequired(Exception):
    """Raised when the Spotify account must authorize or reauthorize the app."""


class SpotifyIntegrationError(Exception):
    """Raised when Spotify authentication cannot be completed."""


def _create_oauth_manager(open_browser: bool) -> SpotifyOAuth:
    required_variables = (
        "SPOTIPY_CLIENT_ID",
        "SPOTIPY_CLIENT_SECRET",
        "SPOTIPY_REDIRECT_URI",
    )
    missing_variables = [
        name for name in required_variables if not os.getenv(name)
    ]
    if missing_variables:
        raise SpotifyConfigurationError(
            "As variáveis de ambiente do Spotify não estão configuradas."
        )

    return SpotifyOAuth(
        client_id=os.environ["SPOTIPY_CLIENT_ID"],
        client_secret=os.environ["SPOTIPY_CLIENT_SECRET"],
        redirect_uri=os.environ["SPOTIPY_REDIRECT_URI"],
        scope=config.SCOPE_PRIVATE,
        cache_path=str(CACHE_PATH),
        requests_timeout=15,
        open_browser=open_browser,
    )


@lru_cache(maxsize=1)
def get_oauth_manager() -> SpotifyOAuth:
    """Return one OAuth manager for API requests and reuse its token cache."""
    return _create_oauth_manager(open_browser=False)


def criar_url_autorizacao() -> str:
    manager = get_oauth_manager()
    state = secrets.token_urlsafe(32)
    now = time.monotonic()

    with _state_lock:
        expired_states = [
            pending_state
            for pending_state, expires_at in _pending_states.items()
            if expires_at <= now
        ]
        for pending_state in expired_states:
            del _pending_states[pending_state]
        _pending_states[state] = now + AUTHORIZATION_STATE_TTL

    return manager.get_authorize_url(state=state)


def _consume_authorization_state(state: str) -> bool:
    with _state_lock:
        expires_at = _pending_states.pop(state, None)
    return expires_at is not None and expires_at > time.monotonic()


def cancelar_autorizacao(state: str) -> None:
    if not _consume_authorization_state(state):
        raise SpotifyAuthorizationRequired(
            "A solicitação de autorização é inválida ou expirou."
        )


def concluir_autorizacao(code: str, state: str) -> None:
    if not _consume_authorization_state(state):
        raise SpotifyAuthorizationRequired(
            "A solicitação de autorização é inválida ou expirou."
        )

    manager = get_oauth_manager()
    try:
        with _oauth_lock:
            manager.get_access_token(code=code, as_dict=False, check_cache=False)
    except SpotifyOauthError as error:
        if error.error == "invalid_grant":
            raise SpotifyAuthorizationRequired(
                "O código de autorização expirou. Inicie uma nova autorização."
            ) from None
        raise SpotifyIntegrationError(
            "Não foi possível concluir a autorização com o Spotify."
        ) from None


def _clear_cached_token() -> None:
    try:
        CACHE_PATH.unlink(missing_ok=True)
    except OSError:
        logger.warning("Não foi possível remover o cache inválido do Spotify.")


def autentica_spotify_api() -> Spotify:
    """Create an API client without starting an interactive OAuth flow."""
    manager = get_oauth_manager()
    try:
        with _oauth_lock:
            token_info = manager.cache_handler.get_cached_token()
            if token_info is None:
                raise SpotifyAuthorizationRequired(
                    "Autorize o acesso ao Spotify para continuar."
                )
            token_info = manager.validate_token(token_info)
    except SpotifyOauthError as error:
        if error.error == "invalid_grant":
            _clear_cached_token()
            raise SpotifyAuthorizationRequired(
                "A autorização do Spotify expirou ou foi revogada."
            ) from None
        raise SpotifyIntegrationError(
            "Não foi possível autenticar com o Spotify."
        ) from None

    if token_info is None:
        raise SpotifyAuthorizationRequired(
            "Autorize novamente o acesso ao Spotify para continuar."
        )

    return Spotify(auth_manager=manager, requests_timeout=15)


def autentica_spotify() -> Spotify:
    """Keep the original interactive authentication behavior for CLI scripts."""
    manager = _create_oauth_manager(open_browser=True)
    spotify = Spotify(auth_manager=manager, requests_timeout=15)
    try:
        spotify.current_user()
    except SpotifyOauthError as error:
        if error.error == "invalid_grant":
            _clear_cached_token()
            raise SpotifyAuthorizationRequired(
                "A autorização foi revogada. Execute novamente para autorizar."
            ) from None
        raise SpotifyIntegrationError(
            "Não foi possível autenticar com o Spotify."
        ) from None

    logger.info("Autenticação do Spotify concluída.")
    return spotify
