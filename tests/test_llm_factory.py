"""Tests for LLM factory and config loading.

Validates: FR-7, FR-8
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from fortriage.llm import (
    LLMConfig,
    LLMConfigError,
    LLMProvider,
    get_provider,
    load_llm_config,
)


# ── get_provider ─────────────────────────────────────────────────────────────


class TestGetProvider:
    def _make_config(self, **extra_kwargs) -> LLMConfig:
        return LLMConfig(
            api_key="test-key",
            model="test-model",
            timeout_seconds=10.0,
            extra=extra_kwargs,
        )

    def test_known_adapter_gemini_native(self) -> None:
        provider = get_provider(self._make_config(), "gemini_native")
        assert isinstance(provider, LLMProvider)

    def test_known_adapter_chat_completions(self) -> None:
        config = self._make_config(base_url="https://example.com/v1")
        provider = get_provider(config, "chat_completions")
        assert isinstance(provider, LLMProvider)

    def test_known_adapter_responses_api(self) -> None:
        config = self._make_config(base_url="https://example.com/v1")
        provider = get_provider(config, "responses_api")
        assert isinstance(provider, LLMProvider)

    def test_unknown_adapter_raises_config_error(self) -> None:
        with pytest.raises(LLMConfigError, match="Unknown adapter"):
            get_provider(self._make_config(), "nonexistent_adapter")

    def test_adapter_receives_config_extra(self) -> None:
        """Extra dict is passed through to the adapter (chat_completions
        needs base_url — if it constructs successfully, extra was received)."""
        config = self._make_config(base_url="https://api.example.com/v1")
        provider = get_provider(config, "chat_completions")
        assert isinstance(provider, LLMProvider)

    def test_adapter_config_validation_surfaces_as_config_error(self) -> None:
        """ChatCompletionsPlug without base_url raises LLMConfigError."""
        with pytest.raises(LLMConfigError):
            get_provider(self._make_config(), "chat_completions")


# ── load_llm_config ──────────────────────────────────────────────────────────


class TestLoadLlmConfig:
    def test_loads_valid_config(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                adapter = "chat_completions"
                model = "gpt-4o"
                timeout_seconds = 15.0

                [llm.extra]
                base_url = "https://api.openai.com/v1"
            """),
            encoding="utf-8",
        )

        config, adapter_name = load_llm_config("my-api-key", config_path=config_file)

        assert adapter_name == "chat_completions"
        assert config.api_key == "my-api-key"
        assert config.model == "gpt-4o"
        assert config.timeout_seconds == 15.0
        assert config.extra == {"base_url": "https://api.openai.com/v1"}

    def test_missing_file_raises_config_error(self, tmp_path: Path) -> None:
        with pytest.raises(LLMConfigError, match="not found"):
            load_llm_config("key", config_path=tmp_path / "nope.toml")

    def test_missing_adapter_key_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                model = "test"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="adapter"):
            load_llm_config("key", config_path=config_file)

    def test_missing_model_key_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                adapter = "gemini_native"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="model"):
            load_llm_config("key", config_path=config_file)

    def test_default_timeout_when_omitted(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                adapter = "gemini_native"
                model = "test-model"
            """),
            encoding="utf-8",
        )

        config, _ = load_llm_config("key", config_path=config_file)
        assert config.timeout_seconds == 30.0

    def test_empty_extra_when_section_omitted(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                adapter = "gemini_native"
                model = "test-model"
                timeout_seconds = 20.0
            """),
            encoding="utf-8",
        )

        config, _ = load_llm_config("key", config_path=config_file)
        assert config.extra == {}

    def test_loads_default_config_file(self) -> None:
        """The committed llm_config.toml loads without error."""
        config, adapter_name = load_llm_config("test-key")
        assert adapter_name == "gemini_native"
        assert config.model == "gemini-3.5-flash-lite"
        assert config.timeout_seconds == 30.0
