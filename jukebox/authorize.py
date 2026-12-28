"""Log in to Spotify once, in the terminal: docker exec -it jukebox python -m jukebox.authorize."""

from jukebox.config import Config
from jukebox.spotify import create_oauth

if __name__ == "__main__":
    config = Config()
    config.data_path.mkdir(parents=True, exist_ok=True)
    print("Open the link below, log in, and paste the whole address you land on. That page may show an error.")
    create_oauth(config).get_access_token(as_dict=False)
    print("Logged in.")
