from ipaddress import IPv4Network
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT_PATH = Path(__file__).parents[1]


class Config(BaseSettings):
    spotipy_client_id: str
    spotipy_client_secret: SecretStr
    spotipy_redirect_uri: str
    # Shared with the guest container only: it opens nothing but the guests' part of the API
    guest_key: SecretStr
    party_code: SecretStr  # In the address of the QR code: without it there is only a 404
    guest_url: str  # Where guests open the page, e.g. https://raspberrypi.example.ts.net:8443
    # Devices here may use the admin page without Tailscale, e.g. 192.168.1.0/24. Without it only over Tailscale
    home_network: IPv4Network | None = None
    host_name: str = "Jelle"  # Shown with the songs that are added on the admin page
    speaker_name: str = "Woonkamer"
    port: int = 4570
    data_path: Path = PROJECT_ROOT_PATH / "data"

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT_PATH / ".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def token_path(self) -> Path:
        return self.data_path / "spotify_token.json"

    @property
    def party_path(self) -> Path:
        return self.data_path / "party.json"

    @property
    def guest_link(self) -> str:
        return f"{self.guest_url.rstrip('/')}/{self.party_code.get_secret_value()}/"
