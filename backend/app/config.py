from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: str = "development"

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    # Required for Twilio <Stream>: public https origin, no trailing slash (→ wss for Media Streams)
    public_base_url: str = ""
    twilio_skip_signature_validation: bool = False
    # Optional shared secret as ?token= on Stream URL + validated on /twilio/media
    twilio_media_stream_token: str = ""

    cors_origins: str = "*"
    allowed_hosts: str = ""

    admin_api_key: str = ""

    # --- NVIDIA PersonaPlex (moshi server) — run separately, see github.com/NVIDIA/personaplex ---
    personaplex_ws_scheme: str = "ws"
    personaplex_host: str = "127.0.0.1"
    personaplex_port: int = 8998
    personaplex_sample_rate: int = 24000
    personaplex_voice_prompt: str = "NATF2.pt"
    personaplex_seed: int = -1
    # Wrap with spaces as Moshi expects for system-style prompts (server adds tags if missing).
    personaplex_text_prompt_base: str = (
        " You work for our dealership voice assistant. "
        "Be concise, friendly, and helpful. "
    )
    personaplex_rag_seed_query: str = "hours service pricing inventory"
    personaplex_rag_top_k: int = 8
    personaplex_verify_ssl: bool = True
    # Readiness: off (skip) | tcp (port open) | ws (Moshi /api/chat handshake; loads GPU on server)
    personaplex_readiness_mode: str = "tcp"
    personaplex_readiness_tcp_timeout: float = 3.0
    personaplex_readiness_ws_timeout: float = 45.0

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
