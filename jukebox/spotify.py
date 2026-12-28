from selecta.spotify import SpotifyAppConfig, SpotifyPlayer, make_oauth
from spotipy import SpotifyOAuth

from jukebox.config import Config

SCOPE: tuple[str, ...] = (
    *SpotifyPlayer.SCOPE,
    *SpotifyPlayer.WEB_PLAYER_SCOPE,
    "playlist-read-private",
    "playlist-read-collaborative",
)


def create_oauth(config: Config) -> SpotifyOAuth:
    app_config = SpotifyAppConfig(
        client_id=config.spotipy_client_id,
        client_secret=config.spotipy_client_secret.get_secret_value(),
        redirect_uri=config.spotipy_redirect_uri,
    )
    return make_oauth(app_config, SCOPE, config.token_path)
