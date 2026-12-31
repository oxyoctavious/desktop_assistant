"""Configuration loader for Luna AI."""

from dataclasses import dataclass
from pathlib import Path
import os
from typing import Optional

from dotenv import load_dotenv

from luna.briefing import format_briefing_at, parse_briefing_at

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class LunaConfig:
    """Runtime settings loaded safely from environment variables."""

    openai_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    hf_token: Optional[str] = None
    nvidia_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    llm_provider: str = "auto"
    llm_model: str = ""
    ollama_base_url: str = "http://localhost:11434/v1"
    hf_base_url: str = "https://router.huggingface.co/v1"
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    voice_pin: Optional[str] = None
    auth_timeout_seconds: int = 300
    max_auth_attempts: int = 3
    max_tokens: int = 420
    history_turns: int = 10
    max_tool_calls: int = 4
    provider_max_attempts: int = 2
    provider_retry_backoff: float = 0.25
    daily_token_budget: int = 0
    session_token_budget: int = 0
    daily_cost_budget_usd: float = 0.0
    session_cost_budget_usd: float = 0.0
    privacy_mode: str = "balanced"
    db_path: Path = BASE_DIR / "data" / "luna.db"
    safe_files_dir: Path = BASE_DIR / "data" / "notes"
    tts_engine: str = "auto"
    tts_voice: str = "en-US-AriaNeural"
    tts_rate: float = 0.95
    web_search: str = "auto"
    online_fallback: bool = True
    briefing_at: Optional[str] = "07:30"

    @classmethod
    def from_env(cls, env_path: Optional[Path] = None) -> "LunaConfig":
        """Load configuration from .env and OS environment without crashing on missing keys."""
        load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"), override=False)

        raw_pin = os.getenv("VOICE_PIN")
        pin = raw_pin.strip().lower() if raw_pin and raw_pin.strip() else None

        provider = os.getenv("LUNA_PROVIDER", "auto").strip().lower() or "auto"
        model = os.getenv("LUNA_MODEL", "").strip()

        def _int_env(name: str, default: int, minimum: int = 1, maximum: Optional[int] = None) -> int:
            raw = os.getenv(name)
            if not raw:
                return default
            try:
                value = int(raw.strip())
            except ValueError:
                return default
            if value < minimum:
                return default
            if maximum is not None and value > maximum:
                return maximum
            return value

        db_raw = os.getenv("LUNA_DB_PATH", "").strip()
        db_path = Path(db_raw) if db_raw else (BASE_DIR / "data" / "luna.db")

        files_raw = os.getenv("LUNA_FILES_DIR", "").strip()
        safe_files_dir = Path(files_raw) if files_raw else (BASE_DIR / "data" / "notes")

        def _float_env(name: str, default: float) -> float:
            raw = os.getenv(name)
            if not raw:
                return default
            try:
                value = float(raw.strip())
            except ValueError:
                return default
            if value <= 0:
                return default
            return min(2.0, max(0.5, value))

        def _usd_env(name: str, default: float = 0.0) -> float:
            raw = os.getenv(name)
            if not raw:
                return default
            try:
                value = float(raw.strip())
            except ValueError:
                return default
            if value < 0:
                return default
            return min(value, 10000.0)

        def _backoff_env(name: str, default: float) -> float:
            raw = os.getenv(name)
            if not raw:
                return default
            try:
                value = float(raw.strip())
            except ValueError:
                return default
            if value < 0:
                return default
            return min(5.0, value)

        tts_engine = os.getenv("LUNA_TTS_ENGINE", "edge").strip().lower() or "edge"
        if tts_engine not in ("auto", "edge", "sapi"):
            tts_engine = "auto"

        web_search = os.getenv("LUNA_WEB_SEARCH", "auto").strip().lower() or "auto"
        if web_search not in ("auto", "on", "off"):
            web_search = "auto"

        raw_online = os.getenv("LUNA_ONLINE_FALLBACK", "").strip().lower()
        if not raw_online:
            online_fallback = True
        else:
            online_fallback = raw_online in ("1", "true", "yes", "on")

        privacy_mode = os.getenv(
            "LUNA_PRIVACY_MODE",
            "balanced",
        ).strip().lower()
        if privacy_mode not in ("local-only", "balanced", "cloud"):
            privacy_mode = "balanced"

        raw_briefing = os.getenv("LUNA_BRIEFING_AT")
        if raw_briefing is None:
            briefing_at: Optional[str] = "07:30"
        else:
            parsed_briefing = parse_briefing_at(raw_briefing)
            briefing_at = (
                format_briefing_at(*parsed_briefing) if parsed_briefing is not None else None
            )

        return cls(
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip() or None,
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip() or None,
            hf_token=(
                os.getenv("HF_TOKEN", "").strip()
                or os.getenv("HUGGINGFACEHUB_API_TOKEN", "").strip()
                or None
            ),
            nvidia_api_key=(
                os.getenv("NVIDIA_API_KEY", "").strip()
                or os.getenv("NVCF_API_KEY", "").strip()
                or None
            ),
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip() or None,
            llm_provider=provider,
            llm_model=model,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip(),
            hf_base_url=os.getenv("HF_BASE_URL", "https://router.huggingface.co/v1").strip(),
            nvidia_base_url=os.getenv(
                "NVIDIA_NIM_BASE_URL",
                "https://integrate.api.nvidia.com/v1",
            ).strip(),
            groq_base_url=os.getenv(
                "GROQ_BASE_URL",
                "https://api.groq.com/openai/v1",
            ).strip(),
            voice_pin=pin,
            auth_timeout_seconds=_int_env("AUTH_TIMEOUT_SECONDS", 300),
            max_auth_attempts=_int_env("MAX_AUTH_ATTEMPTS", 3),
            max_tokens=_int_env("LUNA_MAX_TOKENS", 420, minimum=64, maximum=2048),
            history_turns=_int_env("LUNA_HISTORY_TURNS", 10, minimum=2, maximum=24),
            max_tool_calls=_int_env("LUNA_MAX_TOOL_CALLS", 4, minimum=1, maximum=8),
            provider_max_attempts=_int_env(
                "LUNA_PROVIDER_MAX_ATTEMPTS", 2, minimum=1, maximum=5
            ),
            provider_retry_backoff=_backoff_env(
                "LUNA_PROVIDER_RETRY_BACKOFF", 0.25
            ),
            daily_token_budget=_int_env(
                "LUNA_DAILY_TOKEN_BUDGET", 0, minimum=0
            ),
            session_token_budget=_int_env(
                "LUNA_SESSION_TOKEN_BUDGET", 0, minimum=0
            ),
            daily_cost_budget_usd=_usd_env("LUNA_DAILY_COST_BUDGET_USD", 0.0),
            session_cost_budget_usd=_usd_env("LUNA_SESSION_COST_BUDGET_USD", 0.0),
            privacy_mode=privacy_mode,
            db_path=db_path,
            safe_files_dir=safe_files_dir,
            tts_engine=tts_engine,
            tts_voice=os.getenv("LUNA_TTS_VOICE", "en-US-AriaNeural").strip() or "en-US-AriaNeural",
            tts_rate=_float_env("LUNA_TTS_RATE", 1.05),
            web_search=web_search,
            online_fallback=online_fallback,
            briefing_at=briefing_at,
        )
