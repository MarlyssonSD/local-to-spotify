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


class AuthorizationUrlResponse(BaseModel):
    authorization_url: str


class AuthorizationStatusResponse(BaseModel):
    status: str
