import logging.config

import uvicorn
from selecta.spotify import SpotifyClient, SpotifyPlayer, SpotifyProvider

from jukebox.conductor import Conductor
from jukebox.config import Config
from jukebox.log_config import LOG_CONFIG
from jukebox.party import Party
from jukebox.song_search import SongSearch
from jukebox.spotify import create_oauth
from jukebox.web.app import Services, create_app


def create_services(config: Config) -> Services:
    client = SpotifyClient(create_oauth(config))
    provider = SpotifyProvider(client)
    party = Party(config.party_path)
    return Services(
        client=client,
        provider=provider,
        party=party,
        conductor=Conductor(SpotifyPlayer(client), party, own_speaker_name=config.speaker_name),
        song_search=SongSearch(provider),
    )


if __name__ == "__main__":
    logging.config.dictConfig(LOG_CONFIG)
    config = Config()
    # Without proxy headers: who asks is decided by the real address of the connection
    uvicorn.run(
        create_app(config, create_services(config)),
        host="0.0.0.0",
        port=config.port,
        log_config=None,
        access_log=False,
        proxy_headers=False,
    )
