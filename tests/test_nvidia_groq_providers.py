"""Focused tests for NVIDIA NIM and Groq provider configuration."""

from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore


def test_config_reads_nvidia_and_groq_keys(tmp_path, monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("NVCF_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "NVIDIA_API_KEY=nvidia-test\n"
        "NVCF_API_KEY=nvcf-unused\n"
        "GROQ_API_KEY=groq-test\n"
        "NVIDIA_NIM_BASE_URL=https://nvidia.example/v1\n"
        "GROQ_BASE_URL=https://groq.example/v1\n",
        encoding="utf-8",
    )

    cfg = LunaConfig.from_env(env_path=env_file)

    assert cfg.nvidia_api_key == "nvidia-test"
    assert cfg.groq_api_key == "groq-test"
    assert cfg.nvidia_base_url == "https://nvidia.example/v1"
    assert cfg.groq_base_url == "https://groq.example/v1"


def test_nvidia_provider_resolves_explicitly(tmp_path):
    cfg = LunaConfig(
        nvidia_api_key="nvidia-test",
        llm_provider="nvidia",
        llm_model="nvidia/nemotron-3-ultra-550b-a55b",
        db_path=tmp_path / "luna.db",
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        ollama_probe=lambda _: False,
    )

    provider, model, key, url = brain.resolve_provider()

    assert provider == "nvidia"
    assert model == "nvidia/nemotron-3-ultra-550b-a55b"
    assert key == "nvidia-test"
    assert url == "https://integrate.api.nvidia.com/v1"


def test_nim_alias_and_groq_provider_resolve(tmp_path):
    nvidia_cfg = LunaConfig(
        nvidia_api_key="nvidia-test",
        llm_provider="nim",
        llm_model="nvidia/nemotron-3-ultra-550b-a55b",
        db_path=tmp_path / "nvidia.db",
    )
    groq_cfg = LunaConfig(
        groq_api_key="groq-test",
        llm_provider="groq",
        llm_model="llama-3.3-70b-versatile",
        db_path=tmp_path / "groq.db",
    )

    nvidia_brain = LunaBrain(
        config=nvidia_cfg,
        memory=MemoryStore(db_path=nvidia_cfg.db_path),
        ollama_probe=lambda _: False,
    )
    groq_brain = LunaBrain(
        config=groq_cfg,
        memory=MemoryStore(db_path=groq_cfg.db_path),
        ollama_probe=lambda _: False,
    )

    assert nvidia_brain.resolve_provider()[0] == "nvidia"
    assert groq_brain.resolve_provider() == (
        "groq",
        "llama-3.3-70b-versatile",
        "groq-test",
        "https://api.groq.com/openai/v1",
    )


def test_missing_provider_keys_return_none(tmp_path):
    nvidia_cfg = LunaConfig(llm_provider="nvidia", db_path=tmp_path / "nvidia.db")
    groq_cfg = LunaConfig(llm_provider="groq", db_path=tmp_path / "groq.db")

    nvidia_brain = LunaBrain(
        config=nvidia_cfg,
        memory=MemoryStore(db_path=nvidia_cfg.db_path),
    )
    groq_brain = LunaBrain(
        config=groq_cfg,
        memory=MemoryStore(db_path=groq_cfg.db_path),
    )

    assert nvidia_brain.resolve_provider()[0] == "none"
    assert groq_brain.resolve_provider()[0] == "none"
