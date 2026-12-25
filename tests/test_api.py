import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from unittest.mock import ANY, Mock, patch

from fastapi.testclient import TestClient
from spotipy.exceptions import SpotifyException, SpotifyOauthError

from backend.api.routes import auth, service
from backend.core.autenticar_spotify import autentica_spotify_api
from backend.mainApp import app


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app, raise_server_exceptions=False)
        app.dependency_overrides[autentica_spotify_api] = lambda: object()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_health_check_does_not_require_spotify_authentication(self) -> None:
        response = self.client.get("/api/v1/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_music_search_validates_query_and_returns_ranked_results(self) -> None:
        expected = {
            "id": "track-id",
            "nome": "Nome da Música",
            "artistas": "Artista",
            "score": 1.0,
        }
        with patch(
            "backend.api.routes.service.buscar_musica", return_value=[expected]
        ) as search:
            response = self.client.get(
                "/api/v1/musicas/buscar",
                params={"titulo": " Nome da Música ", "artista": " Artista "},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"resultados": [expected]})
        search.assert_called_once_with(ANY, "Nome da Música", "Artista")

    def test_music_search_rejects_missing_title_and_returns_not_found(self) -> None:
        missing_title = self.client.get("/api/v1/musicas/buscar")
        self.assertEqual(missing_title.status_code, 422)

        blank_title = self.client.get(
            "/api/v1/musicas/buscar", params={"titulo": "   "}
        )
        self.assertEqual(blank_title.status_code, 422)

        with patch("backend.api.routes.service.buscar_musica", return_value=[]):
            not_found = self.client.get(
                "/api/v1/musicas/buscar", params={"titulo": "inexistente"}
            )

        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(
            not_found.json()["detail"]["code"],
            "music_not_found",
        )

    def test_playlists_endpoint_returns_domain_fields(self) -> None:
        playlists = [
            {"id": "playlist-id", "nome": "Favoritas", "total_musicas": 3}
        ]
        with patch(
            "backend.api.routes.service.listar_playlists", return_value=playlists
        ):
            response = self.client.get("/api/v1/playlists")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"playlists": playlists})

    def test_artist_playlist_sync_endpoint_trims_parameters_and_returns_result(self) -> None:
        result = {
            "playlist": {
                "id": "artist-playlist-id",
                "nome": "Artista",
                "total_musicas": 2,
            },
            "criada": True,
            "musicas_encontradas": 2,
            "musicas_adicionadas": 2,
        }
        with patch(
            "backend.api.routes.service.sincronizar_playlist_artista",
            return_value=result,
        ) as sync:
            response = self.client.post(
                "/api/v1/playlists/artista/sincronizar",
                params={"playlist_origem": " Acervo ", "artista": " Artista "},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), result)
        sync.assert_called_once_with(
            ANY, "Acervo", "Artista", forcar_atualizacao=False
        )

    def test_artist_playlist_sync_can_force_source_playlist_refresh(self) -> None:
        result = {
            "playlist": {
                "id": "artist-playlist-id",
                "nome": "Artista",
                "total_musicas": 0,
            },
            "criada": False,
            "musicas_encontradas": 0,
            "musicas_adicionadas": 0,
        }
        with patch(
            "backend.api.routes.service.sincronizar_playlist_artista",
            return_value=result,
        ) as sync:
            response = self.client.post(
                "/api/v1/playlists/artista/sincronizar",
                params={
                    "playlist_origem": "Acervo",
                    "artista": "Artista",
                    "forcar_atualizacao": "true",
                },
            )

        self.assertEqual(response.status_code, 200)
        sync.assert_called_once_with(
            ANY, "Acervo", "Artista", forcar_atualizacao=True
        )

    def test_batch_artist_sync_trims_names_and_returns_per_artist_results(self) -> None:
        result = {
            "resultados": [
                {
                    "artista": "Artista A",
                    "status": "sincronizada",
                    "playlist": {
                        "id": "artist-a-id",
                        "nome": "Artista A",
                        "total_musicas": 2,
                    },
                    "criada": False,
                    "musicas_encontradas": 2,
                    "musicas_adicionadas": 1,
                },
                {
                    "artista": "Artista B",
                    "status": "sem_faixas_na_origem",
                    "criada": False,
                    "musicas_encontradas": 0,
                    "musicas_adicionadas": 0,
                },
            ]
        }
        with patch(
            "backend.api.routes.service.sincronizar_playlists_artistas",
            return_value=result,
        ) as sync:
            response = self.client.post(
                "/api/v1/playlists/artistas/sincronizar",
                json={
                    "playlist_origem": " Acervo ",
                    "artistas": [" Artista A ", "Artista B"],
                    "forcar_atualizacao": True,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), result)
        sync.assert_called_once_with(
            ANY,
            "Acervo",
            ["Artista A", "Artista B"],
            forcar_atualizacao=True,
        )

    def test_batch_artist_sync_omits_missing_playlist_instead_of_returning_null(self) -> None:
        result = {
            "resultados": [
                {
                    "artista": "Artista",
                    "status": "sem_faixas_na_origem",
                    "criada": False,
                    "musicas_encontradas": 0,
                    "musicas_adicionadas": 0,
                }
            ]
        }
        with patch(
            "backend.api.routes.service.sincronizar_playlists_artistas",
            return_value=result,
        ):
            response = self.client.post(
                "/api/v1/playlists/artistas/sincronizar",
                json={"playlist_origem": "Acervo", "artistas": ["Artista"]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), result)

    def test_batch_artist_sync_rejects_duplicate_artist_names(self) -> None:
        with patch(
            "backend.api.routes.service.sincronizar_playlists_artistas"
        ) as sync:
            response = self.client.post(
                "/api/v1/playlists/artistas/sincronizar",
                json={
                    "playlist_origem": "Acervo",
                    "artistas": ["Artista", " artista "],
                },
            )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["code"], "duplicate_artists")
        sync.assert_not_called()

    def test_artist_playlist_sync_returns_not_found_for_missing_tracks(self) -> None:
        with patch(
            "backend.api.routes.service.sincronizar_playlist_artista",
            side_effect=service.ArtistTracksNotFoundError(),
        ):
            response = self.client.post(
                "/api/v1/playlists/artista/sincronizar",
                params={"playlist_origem": "Acervo", "artista": "Inexistente"},
            )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["detail"]["code"],
            "artist_tracks_not_found",
        )

    def test_spotify_errors_are_sanitized(self) -> None:
        with patch(
            "backend.api.routes.service.listar_playlists",
            side_effect=SpotifyException(500, -1, "private upstream detail"),
        ):
            response = self.client.get("/api/v1/playlists")

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private upstream detail", response.text)

    def test_missing_token_requests_authorization_without_starting_oauth(self) -> None:
        app.dependency_overrides.clear()
        manager = Mock()
        manager.cache_handler.get_cached_token.return_value = None

        with patch.object(auth, "get_oauth_manager", return_value=manager):
            response = self.client.get("/api/v1/playlists")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["detail"]["authorization_endpoint"],
            "/api/v1/auth/authorize",
        )
        manager.validate_token.assert_not_called()

    def test_oauth_callback_never_returns_tokens(self) -> None:
        manager = Mock()
        manager.get_authorize_url.side_effect = (
            lambda state: f"https://accounts.spotify.com/authorize?state={state}"
        )
        manager.get_access_token.return_value = "secret-access-token"

        with patch.object(auth, "get_oauth_manager", return_value=manager):
            authorization = self.client.get("/api/v1/auth/authorize")
            state = parse_qs(urlparse(authorization.json()["authorization_url"]).query)[
                "state"
            ][0]
            callback = self.client.get(
                "/api/v1/auth/callback",
                params={"code": "authorization-code", "state": state},
            )

        self.assertEqual(authorization.status_code, 200)
        self.assertEqual(callback.status_code, 200)
        self.assertEqual(callback.json(), {"status": "authorized"})
        self.assertNotIn("secret-access-token", callback.text)
        manager.get_access_token.assert_called_once_with(
            code="authorization-code", as_dict=False, check_cache=False
        )

    def test_revoked_refresh_token_is_cleared_and_requires_authorization(self) -> None:
        manager = Mock()
        manager.cache_handler.get_cached_token.return_value = {
            "refresh_token": "revoked-token"
        }
        manager.validate_token.side_effect = SpotifyOauthError(
            "invalid refresh token", error="invalid_grant"
        )

        with TemporaryDirectory() as directory:
            cache_path = Path(directory) / ".cache"
            cache_path.write_text("invalid token cache", encoding="utf-8")
            with (
                patch.object(auth, "CACHE_PATH", cache_path),
                patch.object(auth, "get_oauth_manager", return_value=manager),
            ):
                with self.assertRaises(auth.SpotifyAuthorizationRequired):
                    autentica_spotify_api()

            self.assertFalse(cache_path.exists())


if __name__ == "__main__":
    unittest.main()
