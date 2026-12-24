"""Settings, read from environment variables or a local .env file."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_key: str
    mock: bool
    tts_model: str


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        api_key=os.getenv("SARVAM_API_KEY", "").strip(),
        mock=os.getenv("MOCK_SARVAM", "false").strip().lower() == "true",
        tts_model=os.getenv("SARVAM_TTS_MODEL", "").strip() or "bulbul:v4-flash",
    )
