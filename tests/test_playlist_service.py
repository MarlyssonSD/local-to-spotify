import unittest
from unittest.mock import Mock, patch

import backend.service.playlist_service as playlist_service
from backend.service.playlist_service import (
    ArtistTracksNotFoundError,
    sincronizar_playlist_artista,
)


def track(track_id: str, *artist_names: str) -> dict:
    return {
        "track": {
            "id": track_id,
            "artists": [{"name": name} for name in artist_names],
        }
    }


def playlist(name: str, playlist_id: str, total: int) -> dict:
    return {
        "id": playlist_id,
        "name": name,
        "tracks": {"total": total},
    }


class ArtistPlaylistSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        playlist_service._cache_faixas_playlist.clear()

    def test_creates_artist_playlist_with_only_exact_artist_tracks(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [playlist("Acervo", "source-id", 3)],
            "next": None,
        }
        spotify.playlist_items.return_value = {
            "items": [
                track("artist-track", "Artista"),
                track("feature-track", "Outro", "Artista"),
                track("unrelated-track", "Artista Similar"),
            ],
            "next": None,
        }
        spotify.current_user.return_value = {"id": "user-id"}
        spotify.user_playlist_create.return_value = {
            "id": "artist-playlist-id",
            "name": "Artista",
        }

        result = sincronizar_playlist_artista(spotify, "Acervo", "Artista")

        self.assertTrue(result["criada"])
        self.assertEqual(result["musicas_encontradas"], 2)
        self.assertEqual(result["musicas_adicionadas"], 2)
        spotify.user_playlist_create.assert_called_once_with(
            user="user-id",
            name="Artista",
            public=False,
        )
        spotify.playlist_add_items.assert_called_once_with(
            "artist-playlist-id",
            ["artist-track", "feature-track"],
        )

    def test_adds_only_missing_tracks_to_existing_artist_playlist(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "source-id", 2),
                playlist("Artista", "artist-playlist-id", 1),
            ],
            "next": None,
        }
        spotify.playlist_items.side_effect = [
            {
                "items": [track("existing-track", "Artista"), track("new-track", "Artista")],
                "next": None,
            },
            {"items": [track("existing-track", "Artista")], "next": None},
        ]

        result = sincronizar_playlist_artista(spotify, "Acervo", "artista")

        self.assertFalse(result["criada"])
        self.assertEqual(result["musicas_encontradas"], 2)
        self.assertEqual(result["musicas_adicionadas"], 1)
        self.assertEqual(result["playlist"]["total_musicas"], 2)
        spotify.user_playlist_create.assert_not_called()
        spotify.playlist_add_items.assert_called_once_with(
            "artist-playlist-id", ["new-track"]
        )

    def test_does_not_create_playlist_when_artist_has_no_source_tracks(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [playlist("Acervo", "source-id", 1)],
            "next": None,
        }
        spotify.playlist_items.return_value = {
            "items": [track("unrelated-track", "Outro Artista")],
            "next": None,
        }

        with self.assertRaises(ArtistTracksNotFoundError):
            sincronizar_playlist_artista(spotify, "Acervo", "Artista")

        spotify.user_playlist_create.assert_not_called()
        spotify.playlist_add_items.assert_not_called()

    def test_reads_all_source_pages_and_adds_tracks_in_batches_of_100(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [playlist("Acervo", "source-id", 205)],
            "next": None,
        }
        pages = [
            {
                "items": [
                    track("track-{0}".format(index), "Artista")
                    for index in range(start, end)
                ],
                "next": "next-page",
            }
            for start, end in ((0, 100), (100, 200))
        ]
        pages.append(
            {
                "items": [
                    track("track-{0}".format(index), "Artista")
                    for index in range(200, 205)
                ],
                "next": None,
            }
        )
        spotify.playlist_items.return_value = pages[0]
        spotify.next.side_effect = pages[1:]
        spotify.current_user.return_value = {"id": "user-id"}
        spotify.user_playlist_create.return_value = {
            "id": "artist-playlist-id",
            "name": "Artista",
        }

        result = sincronizar_playlist_artista(spotify, "Acervo", "Artista")

        self.assertEqual(result["musicas_encontradas"], 205)
        self.assertEqual(
            [call.args[1] for call in spotify.playlist_add_items.call_args_list],
            [
                ["track-{0}".format(index) for index in range(0, 100)],
                ["track-{0}".format(index) for index in range(100, 200)],
                ["track-{0}".format(index) for index in range(200, 205)],
            ],
        )

    def test_reuses_source_playlist_tracks_but_reads_destination_each_time(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "cached-source-id", 1),
                playlist("Artista", "artist-playlist-id", 0),
            ],
            "next": None,
        }
        spotify.playlist_items.side_effect = [
            {"items": [track("source-track", "Artista")], "next": None},
            {"items": [], "next": None},
            {"items": [track("source-track", "Artista")], "next": None},
        ]

        sincronizar_playlist_artista(spotify, "Acervo", "Artista")
        result = sincronizar_playlist_artista(spotify, "Acervo", "Artista")

        self.assertEqual(result["musicas_encontradas"], 1)
        self.assertEqual(result["musicas_adicionadas"], 0)
        self.assertEqual(spotify.playlist_items.call_count, 3)

    def test_forced_refresh_reads_source_playlist_again(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "refresh-source-id", 1),
                playlist("Artista", "artist-playlist-id", 1),
            ],
            "next": None,
        }
        spotify.playlist_items.side_effect = [
            {"items": [track("first-track", "Artista")], "next": None},
            {"items": [], "next": None},
            {"items": [track("second-track", "Artista")], "next": None},
            {"items": [track("first-track", "Artista")], "next": None},
        ]

        sincronizar_playlist_artista(spotify, "Acervo", "Artista")
        result = sincronizar_playlist_artista(
            spotify, "Acervo", "Artista", forcar_atualizacao=True
        )

        self.assertEqual(result["musicas_encontradas"], 1)
        self.assertEqual(spotify.playlist_items.call_count, 4)
        self.assertEqual(
            spotify.playlist_add_items.call_args_list[-1].args,
            (
                "artist-playlist-id",
                ["second-track"],
            ),
        )

    def test_expired_source_playlist_cache_is_reloaded(self) -> None:
        spotify = Mock()
        spotify.playlist_items.side_effect = [
            {"items": [track("first-track", "Artista")], "next": None},
            {"items": [track("second-track", "Artista")], "next": None},
        ]

        with patch(
            "backend.service.playlist_service.time.monotonic",
            side_effect=[
                0,
                0,
                playlist_service.CACHE_PLAYLIST_TTL_SECONDS + 1,
                playlist_service.CACHE_PLAYLIST_TTL_SECONDS + 1,
            ],
        ):
            first = playlist_service._obter_ids_faixas_playlist_cacheados(
                spotify, "expired-source-id", False
            )
            second = playlist_service._obter_ids_faixas_playlist_cacheados(
                spotify, "expired-source-id", False
            )

        self.assertEqual(first[0]["track"]["id"], "first-track")
        self.assertEqual(second[0]["track"]["id"], "second-track")
        self.assertEqual(spotify.playlist_items.call_count, 2)

    def test_syncs_multiple_artists_after_reading_source_playlist_once(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "batch-source-id", 3),
                playlist("Artista A", "artist-a-id", 1),
            ],
            "next": None,
        }
        spotify.playlist_items.side_effect = [
            {
                "items": [
                    track("a-existing", "Artista A"),
                    track("a-new", "Artista A"),
                    track("b-track", "Artista B"),
                ],
                "next": None,
            },
            {"items": [track("a-existing", "Artista A")], "next": None},
        ]
        spotify.current_user.return_value = {"id": "user-id"}
        spotify.user_playlist_create.return_value = {
            "id": "artist-b-id",
            "name": "Artista B",
        }

        result = playlist_service.sincronizar_playlists_artistas(
            spotify,
            "Acervo",
            ["Artista A", "Artista B", "Artista C"],
        )

        artist_a, artist_b, artist_c = result["resultados"]
        self.assertEqual(
            [artist["status"] for artist in result["resultados"]],
            ["sincronizada", "sincronizada", "sem_faixas_na_origem"],
        )
        self.assertEqual(artist_a["musicas_adicionadas"], 1)
        self.assertEqual(artist_b["musicas_adicionadas"], 1)
        self.assertEqual(artist_c["musicas_encontradas"], 0)
        self.assertFalse(artist_c["criada"])
        self.assertNotIn("playlist", artist_c)
        self.assertEqual(spotify.current_user_playlists.call_count, 1)
        self.assertEqual(spotify.playlist_items.call_count, 2)
        self.assertEqual(
            [call.args for call in spotify.playlist_add_items.call_args_list],
            [
                ("artist-a-id", ["a-new"]),
                ("artist-b-id", ["b-track"]),
            ],
        )
        spotify.current_user.assert_called_once_with()

    def test_batch_sync_reports_ambiguous_destination_without_changing_it(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "ambiguous-source-id", 1),
                playlist("Artista", "artist-one-id", 1),
                playlist(" artista ", "artist-two-id", 1),
            ],
            "next": None,
        }
        spotify.playlist_items.return_value = {
            "items": [track("source-track", "Artista")],
            "next": None,
        }

        result = playlist_service.sincronizar_playlists_artistas(
            spotify, "Acervo", ["Artista"]
        )

        self.assertEqual(
            result["resultados"][0]["status"],
            "playlist_destino_ambigua",
        )
        self.assertFalse(result["resultados"][0]["criada"])
        self.assertNotIn("playlist", result["resultados"][0])
        self.assertEqual(result["resultados"][0]["musicas_encontradas"], 1)
        spotify.playlist_items.assert_called_once()
        spotify.playlist_add_items.assert_not_called()
        spotify.user_playlist_create.assert_not_called()

    def test_no_source_tracks_returns_existing_playlist_without_changing_it(self) -> None:
        spotify = Mock()
        spotify.current_user_playlists.return_value = {
            "items": [
                playlist("Acervo", "no-tracks-source-id", 1),
                playlist("Artista", "existing-artist-id", 7),
            ],
            "next": None,
        }
        spotify.playlist_items.return_value = {
            "items": [track("other-track", "Outro Artista")],
            "next": None,
        }

        result = playlist_service.sincronizar_playlists_artistas(
            spotify, "Acervo", ["Artista"]
        )

        artist_result = result["resultados"][0]
        self.assertEqual(artist_result["status"], "sem_faixas_na_origem")
        self.assertEqual(
            artist_result["playlist"],
            {
                "id": "existing-artist-id",
                "nome": "Artista",
                "total_musicas": 7,
            },
        )
        self.assertFalse(artist_result["criada"])
        self.assertEqual(artist_result["musicas_encontradas"], 0)
        self.assertEqual(artist_result["musicas_adicionadas"], 0)
        spotify.playlist_items.assert_called_once()
        spotify.playlist_add_items.assert_not_called()
        spotify.user_playlist_create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
