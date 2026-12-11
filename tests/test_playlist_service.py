import unittest
from unittest.mock import Mock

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


if __name__ == "__main__":
    unittest.main()
