from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ProxyBilling"
    secret_key: str = "change-me-in-production-use-long-random-string"
    access_token_expire_minutes: int = 60 * 12
    algorithm: str = "HS256"

    database_url: str = "sqlite+aiosqlite:///./data/billing.db"

    # WireGuard
    wg_interface: str = "wg0"
    wg_config_path: Path = Path("/etc/wireguard/wg0.conf")
    wg_network: str = "10.66.66.0/24"
    wg_server_ip: str = "10.66.66.1"
    wg_listen_port: int = 51820
    wg_public_endpoint: str = "YOUR_SERVER_IP"
    wg_dns: str = "1.1.1.1"
    wg_clients_dir: Path | None = None

    # Local balancer
    balancer_listen_host: str = "127.0.0.1"
    balancer_listen_port: int = 1080
    balancer_http_port: int = 8080
    balancer_state_path: Path | None = None
    balancer_config_path: Path | None = None

    # Traffic shaping
    shaper_iface: str = "wg0"

    # Data dirs
    data_dir: Path = Path("./data")
    dry_run: bool = False

    admin_username: str = "admin"
    admin_password: str = "admin123"

    @model_validator(mode="after")
    def _derive_paths(self) -> "Settings":
        if self.wg_clients_dir is None:
            self.wg_clients_dir = self.data_dir / "wg-clients"
        if self.balancer_state_path is None:
            self.balancer_state_path = self.data_dir / "balancer_state.json"
        if self.balancer_config_path is None:
            self.balancer_config_path = self.data_dir / "proxies.json"
        return self


settings = Settings()
