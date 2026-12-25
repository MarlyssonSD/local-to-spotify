from fastapi import APIRouter, Depends, HTTPException, Query
from spotipy import Spotify

import backend.core.autenticar_spotify as auth
import backend.service.playlist_service as service
from backend.api.schemas import (
    ArtistPlaylistSyncResponse,
    ArtistPlaylistsSyncRequest,
    ArtistPlaylistsSyncResponse,
    AuthorizationStatusResponse,
    AuthorizationUrlResponse,
    HealthResponse,
    MusicSearchResponse,
    PlaylistListResponse,
)

router = APIRouter()


@router.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/api/v1/musicas/buscar",
    response_model=MusicSearchResponse,
    tags=["músicas"],
)
@router.get(
    "/buscar-musica",
    response_model=MusicSearchResponse,
    tags=["músicas"],
    include_in_schema=False,
)
def buscar_musica(
    titulo: str = Query(min_length=1, max_length=200),
    artista: str = Query(default="", max_length=200),
    spotify: Spotify = Depends(auth.autentica_spotify_api),
) -> MusicSearchResponse:
    titulo = titulo.strip()
    artista = artista.strip()
    if not titulo:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_title",
                "message": "O título da música não pode estar vazio.",
            },
        )

    resultados = service.buscar_musica(spotify, titulo, artista)
    if not resultados:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "music_not_found",
                "message": "Nenhuma música correspondente foi encontrada.",
            },
        )
    return MusicSearchResponse(resultados=resultados)


@router.get(
    "/api/v1/playlists",
    response_model=PlaylistListResponse,
    tags=["playlists"],
)
@router.get(
    "/listar-playlists",
    response_model=PlaylistListResponse,
    tags=["playlists"],
    include_in_schema=False,
)
def listar_playlists(
    spotify: Spotify = Depends(auth.autentica_spotify_api),
) -> PlaylistListResponse:
    return PlaylistListResponse(playlists=service.listar_playlists(spotify))


@router.post(
    "/api/v1/playlists/artista/sincronizar",
    response_model=ArtistPlaylistSyncResponse,
    tags=["playlists"],
)
def sincronizar_playlist_artista(
    playlist_origem: str = Query(min_length=1, max_length=200),
    artista: str = Query(min_length=1, max_length=200),
    forcar_atualizacao: bool = Query(
        default=False,
        description="Relê a playlist de origem, ignorando o cache válido.",
    ),
    spotify: Spotify = Depends(auth.autentica_spotify_api),
) -> ArtistPlaylistSyncResponse:
    playlist_origem = playlist_origem.strip()
    artista = artista.strip()
    if not playlist_origem or not artista:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_playlist_or_artist",
                "message": "Informe o nome da playlist de origem e do artista.",
            },
        )

    try:
        resultado = service.sincronizar_playlist_artista(
            spotify,
            playlist_origem,
            artista,
            forcar_atualizacao=forcar_atualizacao,
        )
    except service.PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "source_playlist_not_found",
                "message": "A playlist de origem não foi encontrada.",
            },
        ) from None
    except service.ArtistTracksNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "artist_tracks_not_found",
                "message": "Nenhuma música desse artista foi encontrada na playlist de origem.",
            },
        ) from None
    except service.AmbiguousPlaylistError:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ambiguous_playlist_name",
                "message": "Há mais de uma playlist com esse nome. Renomeie as playlists para continuar.",
            },
        ) from None

    return ArtistPlaylistSyncResponse(**resultado)


@router.post(
    "/api/v1/playlists/artistas/sincronizar",
    response_model=ArtistPlaylistsSyncResponse,
    response_model_exclude_none=True,
    tags=["playlists"],
)
def sincronizar_playlists_artistas(
    request: ArtistPlaylistsSyncRequest,
    spotify: Spotify = Depends(auth.autentica_spotify_api),
) -> ArtistPlaylistsSyncResponse:
    playlist_origem = request.playlist_origem.strip()
    artistas = [artista.strip() for artista in request.artistas]
    if not playlist_origem or any(
        not artista or len(artista) > 200 for artista in artistas
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "invalid_playlist_or_artist",
                "message": "Informe a playlist de origem e nomes de artistas válidos.",
            },
        )

    artistas_normalizados = [artista.casefold() for artista in artistas]
    if len(set(artistas_normalizados)) != len(artistas_normalizados):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "duplicate_artists",
                "message": "Informe cada artista apenas uma vez.",
            },
        )

    try:
        resultado = service.sincronizar_playlists_artistas(
            spotify,
            playlist_origem,
            artistas,
            forcar_atualizacao=request.forcar_atualizacao,
        )
    except service.PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "source_playlist_not_found",
                "message": "A playlist de origem não foi encontrada.",
            },
        ) from None
    except service.AmbiguousPlaylistError:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ambiguous_source_playlist_name",
                "message": "Há mais de uma playlist de origem com esse nome.",
            },
        ) from None

    return ArtistPlaylistsSyncResponse(**resultado)


@router.get(
    "/api/v1/auth/authorize",
    response_model=AuthorizationUrlResponse,
    tags=["autenticação"],
)
def iniciar_autorizacao() -> AuthorizationUrlResponse:
    return AuthorizationUrlResponse(
        authorization_url=auth.criar_url_autorizacao()
    )


@router.get(
    "/api/v1/auth/callback",
    response_model=AuthorizationStatusResponse,
    tags=["autenticação"],
)
def callback_autorizacao(
    state: str = Query(min_length=1),
    code: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> AuthorizationStatusResponse:
    if error:
        try:
            auth.cancelar_autorizacao(state)
        except auth.SpotifyAuthorizationRequired:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_authorization_state",
                    "message": "A solicitação de autorização é inválida ou expirou.",
                },
            ) from None
        raise HTTPException(
            status_code=400,
            detail={
                "code": "spotify_authorization_denied",
                "message": "A autorização do Spotify não foi concedida.",
            },
        )

    if not code:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "missing_authorization_code",
                "message": "O Spotify não retornou um código de autorização.",
            },
        )

    try:
        auth.concluir_autorizacao(code, state)
    except auth.SpotifyAuthorizationRequired:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_authorization",
                "message": "A autorização expirou ou não é válida. Inicie uma nova.",
            },
        ) from None
    except auth.SpotifyIntegrationError:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "spotify_error",
                "message": "Não foi possível concluir a autorização com o Spotify.",
            },
        ) from None
    return AuthorizationStatusResponse(status="authorized")
