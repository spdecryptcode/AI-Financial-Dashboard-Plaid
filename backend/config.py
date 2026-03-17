from __future__ import annotations

import httpx
from functools import lru_cache
from typing import Literal

from langchain_core.language_models import BaseChatModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Plaid
    plaid_client_id: str = ""
    plaid_secret: str = ""
    plaid_env: str = "sandbox"

    # Database
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/finance"

    # LLM
    llm_provider: Literal["ollama", "vllm"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    vllm_base_url: str = "http://localhost:8080"
    ollama_keep_alive: str = "5m"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Security — AES-256 requires exactly 32 bytes; SECRET_KEY must be 64-char hex
    secret_key: str = ""

    @property
    def secret_key_bytes(self) -> bytes:
        """Return the secret key as raw bytes for AES-256 encryption."""
        raw = bytes.fromhex(self.secret_key)
        if len(raw) != 32:
            raise ValueError("SECRET_KEY must be a 64-character hex string (32 bytes)")
        return raw


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_llm(size: Literal["8b", "14b"], temperature: float = 0.0) -> BaseChatModel:
    """
    LLM factory. Switches between Ollama and vLLM based on LLM_PROVIDER env var.

    Model selection (server GPU):
      "8b"  → llama3.1:8b    — fast routing, classification, alerts
      "14b" → qwen2.5:32b    — strong reasoning, tool calls, financial analysis

    Set OLLAMA_BASE_URL in .env to point at your GPU server, e.g.:
      OLLAMA_BASE_URL=http://192.168.1.100:11434
    """
    settings = get_settings()
    model_map = {"8b": "llama3.1:8b", "14b": "qwen2.5:32b"}
    model_name = model_map[size]

    if settings.llm_provider == "vllm":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model_name,
            base_url=settings.vllm_base_url,
            api_key="not-needed",
            temperature=temperature,
        )
    else:
        from langchain_ollama import ChatOllama

        # 300 s timeout — qwen2.5:32b on a server GPU takes ~5-15 s;
        # generous ceiling handles cold starts and long tool-call chains.
        # num_predict=1024 gives room for detailed financial answers.
        http_client = httpx.Client(timeout=httpx.Timeout(300.0, connect=15.0))
        return ChatOllama(
            model=model_name,
            base_url=settings.ollama_base_url,
            temperature=temperature,
            keep_alive=settings.ollama_keep_alive,
            num_predict=1024,
            http_client=http_client,
        )
