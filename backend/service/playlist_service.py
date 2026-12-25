import logging
import threading
import time
from typing import Any

from spotipy import Spotify

import backend.core.config as config
from backend.utils.utils import jaccard_sim

logger = logging.getLogger(__name__)

CACHE_PLAYLIST_TTL_SECONDS = 1200
_cache_faixas_playlist: dict[
    str, tuple[float, tuple[dict[str, Any], ...]]
] = {}
_cache_faixas_playlist_lock = threading.Lock()


class PlaylistNotFoundError(Exception):
    """Raised when the requested source playlist does not exist."""


class AmbiguousPlaylistError(Exception):
    """Raised when a playlist name matches multiple user playlists."""


class ArtistTracksNotFoundError(Exception):
    """Raised when the source playlist has no tracks for the requested artist."""


def buscar_musica(sp, titulo, artista=""):
    query = f"{titulo} {artista}".strip()

    resultado = sp.search(q=query, type="track", limit=5)
    items = resultado.get("tracks", {}).get("items", [])

    if not items:
        return []

    resultados_com_score = []

    for item in items:
        nome = item["name"]
        artistas = ", ".join(a["name"] for a in item["artists"])

        score = jaccard_sim(titulo, nome)

        resultados_com_score.append({
            "nome": nome,
            "artistas": artistas,
            "id": item["id"],
            "score": round(score, 2)
        })

    resultados_com_score.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    return resultados_com_score

def obter_nome_playlist_id(sp, playlist_id):
    try:
        playlist = sp.playlist(playlist_id)
        return playlist["name"]
    except Exception as e:
        logger.error(f"❌ Erro ao obter nome da playlist: {e}")
        return "playlist_desconecida"
    
def verificar_musica_na_playlist(sp, playlist_id, track_id):
    try:
        resultados = sp.playlist_items(playlist_id, fields="items.track.id,next", additional_types=["track"])
        while resultados:
            for item in resultados["items"]:
                track = item["track"]
                if track and track["id"] == track_id:
                    return True
            if resultados.get("next"):
                resultados = sp.next(resultados)
            else:
                break
        return False
    except Exception as e:
        logger.error(f"❌ Erro ao verificar música na playlist: {e}")
        return False
    
def listar_playlists(sp):
    playlists = []

    resultados = sp.current_user_playlists()

    while resultados:
        for item in resultados["items"]:
            playlists.append({
                "id": item["id"],
                "nome": item["name"],
                "total_musicas": item["tracks"]["total"]
            })

        if resultados["next"]:
            resultados = sp.next(resultados)
        else:
            break
    logger.info(f"✅ Total de playlists encontradas: {len(playlists)}")
    for p in playlists:
        logger.info(f"- {p['nome']} (ID: {p['id']}, Total de músicas: {p['total_musicas']})")
        
    return playlists


def _nome_corresponde(nome: str, procurado: str) -> bool:
    return nome.strip().casefold() == procurado.strip().casefold()


def _obter_ids_faixas_playlist(sp: Spotify, playlist_id: str) -> list[dict[str, Any]]:
    faixas: list[dict[str, Any]] = []
    resultados = sp.playlist_items(
        playlist_id,
        fields="items.track.id,items.track.artists.name,next",
        additional_types=["track"],
    )
    while resultados:
        faixas.extend(resultados.get("items", []))
        if resultados.get("next"):
            resultados = sp.next(resultados)
        else:
            break
    return faixas


def _obter_ids_faixas_playlist_cacheados(
    sp: Spotify, playlist_id: str, forcar_atualizacao: bool
) -> list[dict[str, Any]]:
    agora = time.monotonic()
    with _cache_faixas_playlist_lock:
        entrada = _cache_faixas_playlist.get(playlist_id)
        if (
            not forcar_atualizacao
            and entrada
            and agora - entrada[0] < CACHE_PLAYLIST_TTL_SECONDS
        ):
            return list(entrada[1])

    faixas = _obter_ids_faixas_playlist(sp, playlist_id)
    carregada_em = time.monotonic()
    with _cache_faixas_playlist_lock:
        _cache_faixas_playlist[playlist_id] = (
            carregada_em,
            tuple(faixas),
        )
        expiradas = [
            id_playlist
            for id_playlist, (timestamp_cache, _) in _cache_faixas_playlist.items()
            if carregada_em - timestamp_cache >= CACHE_PLAYLIST_TTL_SECONDS
        ]
        for id_playlist in expiradas:
            del _cache_faixas_playlist[id_playlist]
    return faixas


def _localizar_playlist_origem(
    playlists: list[dict[str, Any]], playlist_origem: str
) -> dict[str, Any]:
    playlists_origem = [
        playlist
        for playlist in playlists
        if _nome_corresponde(playlist["nome"], playlist_origem)
    ]
    if not playlists_origem:
        raise PlaylistNotFoundError(playlist_origem)
    if len(playlists_origem) > 1:
        raise AmbiguousPlaylistError(playlist_origem)
    return playlists_origem[0]


def _indexar_faixas_por_artista(
    faixas: list[dict[str, Any]],
) -> dict[str, list[str]]:
    ids_por_artista: dict[str, list[str]] = {}
    ids_vistos_por_artista: dict[str, set[str]] = {}
    for item in faixas:
        track = item.get("track")
        if not track or not track.get("id"):
            continue
        track_id = track["id"]
        for artista_info in track.get("artists") or []:
            nome_artista = artista_info.get("name", "").strip().casefold()
            if not nome_artista:
                continue
            ids_vistos = ids_vistos_por_artista.setdefault(nome_artista, set())
            if track_id not in ids_vistos:
                ids_por_artista.setdefault(nome_artista, []).append(track_id)
                ids_vistos.add(track_id)
    return ids_por_artista


def _localizar_playlist_artista(
    playlists: list[dict[str, Any]], artista: str
) -> dict[str, Any] | None:
    playlists_artista = [
        playlist
        for playlist in playlists
        if _nome_corresponde(playlist["nome"], artista)
    ]
    if len(playlists_artista) > 1:
        raise AmbiguousPlaylistError(artista)
    return playlists_artista[0] if playlists_artista else None


def _sincronizar_faixas_artista(
    sp: Spotify,
    artista: str,
    ids_origem: list[str],
    destino: dict[str, Any] | None,
    user_id: str | None = None,
) -> dict[str, Any]:
    if not ids_origem:
        raise ArtistTracksNotFoundError(artista)

    criada = destino is None
    if criada:
        if user_id is None:
            user_id = sp.current_user()["id"]
        playlist_criada = sp.user_playlist_create(
            user=user_id,
            name=artista.strip(),
            public=False,
        )
        destino = {
            "id": playlist_criada["id"],
            "nome": playlist_criada["name"],
            "total_musicas": 0,
        }
        ids_existentes: set[str] = set()
    else:
        ids_existentes = {
            track["track"]["id"]
            for track in _obter_ids_faixas_playlist(sp, destino["id"])
            if track.get("track") and track["track"].get("id")
        }

    ids_para_adicionar = [
        track_id for track_id in ids_origem if track_id not in ids_existentes
    ]
    for inicio in range(0, len(ids_para_adicionar), 100):
        sp.playlist_add_items(
            destino["id"], ids_para_adicionar[inicio : inicio + 100]
        )

    total_musicas = destino["total_musicas"] + len(ids_para_adicionar)
    return {
        "playlist": {
            "id": destino["id"],
            "nome": destino["nome"],
            "total_musicas": total_musicas,
        },
        "criada": criada,
        "musicas_encontradas": len(ids_origem),
        "musicas_adicionadas": len(ids_para_adicionar),
    }


def sincronizar_playlist_artista(
    sp: Spotify,
    playlist_origem: str,
    artista: str,
    forcar_atualizacao: bool = False,
) -> dict[str, Any]:
    """Create or update an artist playlist using tracks from a source playlist."""
    playlists = listar_playlists(sp)
    origem = _localizar_playlist_origem(playlists, playlist_origem)
    faixas = _obter_ids_faixas_playlist_cacheados(
        sp, origem["id"], forcar_atualizacao
    )
    ids_por_artista = _indexar_faixas_por_artista(faixas)
    artista_normalizado = artista.strip().casefold()
    ids_origem = ids_por_artista.get(artista_normalizado, [])
    if not ids_origem:
        raise ArtistTracksNotFoundError(artista)
    destino = _localizar_playlist_artista(playlists, artista)
    return _sincronizar_faixas_artista(sp, artista, ids_origem, destino)


def sincronizar_playlists_artistas(
    sp: Spotify,
    playlist_origem: str,
    artistas: list[str],
    forcar_atualizacao: bool = False,
) -> dict[str, Any]:
    """Sync multiple artist playlists while reading the source playlist once."""
    playlists = listar_playlists(sp)
    origem = _localizar_playlist_origem(playlists, playlist_origem)
    faixas = _obter_ids_faixas_playlist_cacheados(
        sp, origem["id"], forcar_atualizacao
    )
    ids_por_artista = _indexar_faixas_por_artista(faixas)
    resultados: list[dict[str, Any] | None] = [None] * len(artistas)
    sincronizacoes: list[
        tuple[int, str, list[str], dict[str, Any] | None]
    ] = []

    for indice, artista in enumerate(artistas):
        ids_origem = ids_por_artista.get(artista.strip().casefold(), [])
        if not ids_origem:
            resultado_sem_faixas: dict[str, Any] = {
                "artista": artista,
                "status": "sem_faixas_na_origem",
                "criada": False,
                "musicas_encontradas": 0,
                "musicas_adicionadas": 0,
            }
            try:
                destino = _localizar_playlist_artista(playlists, artista)
            except AmbiguousPlaylistError:
                destino = None
            if destino is not None:
                resultado_sem_faixas["playlist"] = {
                    "id": destino["id"],
                    "nome": destino["nome"],
                    "total_musicas": destino["total_musicas"],
                }
            resultados[indice] = resultado_sem_faixas
            continue

        try:
            destino = _localizar_playlist_artista(playlists, artista)
        except AmbiguousPlaylistError:
            resultados[indice] = {
                "artista": artista,
                "status": "playlist_destino_ambigua",
                "criada": False,
                "musicas_encontradas": len(ids_origem),
                "musicas_adicionadas": 0,
            }
            continue

        sincronizacoes.append((indice, artista, ids_origem, destino))

    user_id: str | None = None
    if any(destino is None for _, _, _, destino in sincronizacoes):
        user_id = sp.current_user()["id"]

    for indice, artista, ids_origem, destino in sincronizacoes:
        resultado = _sincronizar_faixas_artista(
            sp, artista, ids_origem, destino, user_id
        )
        resultados[indice] = {
            "artista": artista,
            "status": "sincronizada",
            **resultado,
        }

    return {"resultados": [resultado for resultado in resultados if resultado]}


def listar_musicas_curtidas(sp):
    musicas = []

    resultados = sp.current_user_saved_tracks()

    while resultados:
        for item in resultados["items"]:
            track = item["track"]

            musicas.append({
                "nome": track["name"],
                "artista": track["artists"][0]["name"],
                "id": track["id"]
            })

        if resultados["next"]:
            resultados = sp.next(resultados)
        else:
            break
    logger.info(f"✅ Total de músicas curtidas encontradas: {len(musicas)}")
    for m in musicas:
        logger.info(f"- {m['nome']} - {m['artista']} (ID: {m['id']})")
    return musicas

# Verifica se tem música duplicada na playlist 
def verificar_musica_existente_playlist(sp, playlist_id, track_id):
    ''''''
    try:
        resultados = sp.playlist_items(playlist_id, fields="items.track.id,next", additional_types=["track"])
        while resultados:
            for item in resultados["items"]:
                track = item["track"]
                if track and track["id"] == track_id:
                    return True
            if resultados.get("next"):
                resultados = sp.next(resultados)
            else:
                break
        return False
    except Exception as e:
        logger.error(f"❌ Erro ao verificar música duplicada na playlist: {e}")
        return False

# teste de ler listar playlists
if __name__ == "__main__":
    from backend.core import autenticar_spotify as connect
    sp = connect.autentica_spotify()
    # listar_playlists(sp)
    listar_musicas_curtidas(sp)