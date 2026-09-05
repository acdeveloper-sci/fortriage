"""Tests for LLM factory: load_llm_profile, build_llm_config, get_provider.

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
    build_llm_config,
    get_provider,
    load_llm_profile,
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
        config = self._make_config(base_url="https://api.example.com/v1")
        provider = get_provider(config, "chat_completions")
        assert isinstance(provider, LLMProvider)

    def test_adapter_config_validation_surfaces_as_config_error(self) -> None:
        with pytest.raises(LLMConfigError):
            get_provider(self._make_config(), "chat_completions")


# ── load_llm_profile ─────────────────────────────────────────────────────────


class TestLoadLlmProfile:
    def test_loads_valid_profile(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "test_provider"

                [llm.profiles.test_provider]
                adapter = "chat_completions"
                model = "gpt-4o"
                timeout_seconds = 15.0
                provider_label = "OpenAI"
                api_key_secret_name = "OPENAI_API_KEY"

                [llm.profiles.test_provider.extra]
                base_url = "https://api.openai.com/v1"
            """),
            encoding="utf-8",
        )

        profile = load_llm_profile(config_path=config_file)

        assert profile["adapter"] == "chat_completions"
        assert profile["model"] == "gpt-4o"
        assert profile["timeout_seconds"] == 15.0
        assert profile["provider_label"] == "OpenAI"
        assert profile["api_key_secret_name"] == "OPENAI_API_KEY"
        assert profile["extra"] == {"base_url": "https://api.openai.com/v1"}

    def test_missing_file_raises_config_error(self, tmp_path: Path) -> None:
        with pytest.raises(LLMConfigError, match="not found"):
            load_llm_profile(config_path=tmp_path / "nope.toml")

    def test_missing_active_profile_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]

                [llm.profiles.test]
                adapter = "gemini_native"
                model = "test"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="active_profile"):
            load_llm_profile(config_path=config_file)

    def test_nonexistent_profile_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "ghost"

                [llm.profiles.real]
                adapter = "gemini_native"
                model = "test"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="ghost"):
            load_llm_profile(config_path=config_file)

    def test_missing_adapter_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "incomplete"

                [llm.profiles.incomplete]
                model = "test"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="adapter"):
            load_llm_profile(config_path=config_file)

    def test_missing_model_raises_config_error(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "incomplete"

                [llm.profiles.incomplete]
                adapter = "gemini_native"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="model"):
            load_llm_profile(config_path=config_file)

    def test_missing_api_key_secret_name_raises_config_error(
        self, tmp_path: Path
    ) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "incomplete"

                [llm.profiles.incomplete]
                adapter = "gemini_native"
                model = "test"
            """),
            encoding="utf-8",
        )

        with pytest.raises(LLMConfigError, match="api_key_secret_name"):
            load_llm_profile(config_path=config_file)

    def test_default_timeout_when_omitted(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "minimal"

                [llm.profiles.minimal]
                adapter = "gemini_native"
                model = "test-model"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        profile = load_llm_profile(config_path=config_file)
        assert profile["timeout_seconds"] == 30.0

    def test_default_provider_label_from_profile_name(self, tmp_path: Path) -> None:
        config_file = tmp_path / "llm_config.toml"
        config_file.write_text(
            textwrap.dedent("""\
                [llm]
                active_profile = "my_provider"

                [llm.profiles.my_provider]
                adapter = "gemini_native"
                model = "test-model"
                api_key_secret_name = "KEY"
            """),
            encoding="utf-8",
        )

        profile = load_llm_profile(config_path=config_file)
        assert profile["provider_label"] == "my_provider"

    def test_loads_default_config_file(self) -> None:
        """The committed .streamlit/llm_config.toml loads without error."""
        profile = load_llm_profile()
        assert profile["adapter"] == "gemini_native"
        assert profile["model"] == "gemini-3.5-flash-lite"
        assert profile["api_key_secret_name"] == "GEMINI_API_KEY"
        assert profile["provider_label"] == "Google AI Studio"


# ── build_llm_config ─────────────────────────────────────────────────────────


class TestBuildLlmConfig:
    def test_combines_profile_and_key(self) -> None:
        profile = {
            "adapter": "chat_completions",
            "model": "gpt-4o",
            "timeout_seconds": 20.0,
            "provider_label": "OpenAI",
            "api_key_secret_name": "OPENAI_KEY",
            "extra": {"base_url": "https://api.openai.com/v1"},
        }

        config, adapter_name, provider_label = build_llm_config(profile, "my-key")

        assert config.api_key == "my-key"
        assert config.model == "gpt-4o"
        assert config.timeout_seconds == 20.0
        assert config.extra["base_url"] == "https://api.openai.com/v1"
        assert config.extra["structured_output_supported"] is True
        assert adapter_name == "chat_completions"
        assert provider_label == "OpenAI"

    def test_empty_api_key_raises_config_error(self) -> None:
        profile = {
            "adapter": "gemini_native",
            "model": "test",
            "timeout_seconds": 10.0,
            "provider_label": "Test",
            "api_key_secret_name": "KEY",
            "extra": {},
        }

        with pytest.raises(LLMConfigError):
            build_llm_config(profile, "")
