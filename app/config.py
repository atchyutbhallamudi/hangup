"""Settings, read from environment variables or a local .env file."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from app.access import short_name


@dataclass(frozen=True)
class Settings:
    api_key: str
    mock: bool
    tts_model: str
    open_access: bool = False  # true = nobody needs a code, for a server only you can reach
    code_secret: str = ""
    admin_password: str = ""
    blocked: frozenset[str] = frozenset()  # names whose codes no longer work
    database_url: str = ""  # Postgres, for the guardians

    @property
    def needs_code(self) -> bool:
        return not (self.mock or self.open_access)


def long_enough(name: str, length: int) -> str:
    """Treat a short secret as missing, because it could be guessed."""
    value = os.getenv(name, "").strip()
    return value if len(value) >= length else ""


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        api_key=os.getenv("SARVAM_API_KEY", "").strip(),
        mock=os.getenv("MOCK_SARVAM", "false").strip().lower() == "true",
        tts_model=os.getenv("SARVAM_TTS_MODEL", "").strip() or "bulbul:v4-flash",
        open_access=os.getenv("OPEN_ACCESS", "false").strip().lower() == "true",
        code_secret=long_enough("CODE_SECRET", 32),
        admin_password=long_enough("ADMIN_PASSWORD", 12),
        blocked=frozenset(map(short_name, os.getenv("BLOCKED_CODES", "").split(","))) - {""},
        database_url=os.getenv("DATABASE_URL", "").strip(),
    )
