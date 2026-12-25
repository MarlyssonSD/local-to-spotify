from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str


class MusicSearchResult(BaseModel):
    id: str
    nome: str
    artistas: str
    score: float = Field(ge=0, le=1)


class MusicSearchResponse(BaseModel):
    resultados: list[MusicSearchResult]


class PlaylistResponse(BaseModel):
    id: str
    nome: str
    total_musicas: int


class PlaylistListResponse(BaseModel):
    playlists: list[PlaylistResponse]


class ArtistPlaylistSyncResponse(BaseModel):
    playlist: PlaylistResponse
    criada: bool
    musicas_encontradas: int
    musicas_adicionadas: int


class ArtistPlaylistsSyncRequest(BaseModel):
    playlist_origem: str = Field(min_length=1, max_length=200)
    artistas: list[str] = Field(min_length=1)
    forcar_atualizacao: bool = False


class ArtistPlaylistBatchResult(BaseModel):
    artista: str
    status: Literal[
        "sincronizada",
        "sem_faixas_na_origem",
        "playlist_destino_ambigua",
    ]
    playlist: PlaylistResponse | None = None
    criada: bool
    musicas_encontradas: int
    musicas_adicionadas: int


class ArtistPlaylistsSyncResponse(BaseModel):
    resultados: list[ArtistPlaylistBatchResult]


class AuthorizationUrlResponse(BaseModel):
    authorization_url: str


class AuthorizationStatusResponse(BaseModel):
    status: str
