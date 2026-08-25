"""Tests for LLM core types: LLMConfig, LLMProvider Protocol, InsightsResponse.

Validates: FR-1, FR-2.1, FR-3, FR-5
"""

from __future__ import annotations

import json

import pytest

from fortriage.llm import (
    InsightsResponse,
    LLMConfig,
    LLMConfigError,
    LLMError,
    LLMProvider,
)


# ── LLMConfig ────────────────────────────────────────────────────────────────


class TestLLMConfig:
    """FR-2.1: LLMConfig is a frozen dataclass with the documented fields."""

    def test_construction_with_defaults(self) -> None:
        config = LLMConfig(api_key="k", model="m", timeout_seconds=10.0)
        assert config.api_key == "k"
        assert config.model == "m"
        assert config.timeout_seconds == 10.0
        assert config.extra == {}

    def test_construction_with_extra(self) -> None:
        config = LLMConfig(
            api_key="k",
            model="m",
            timeout_seconds=5.0,
            extra={"base_url": "http://example.com"},
        )
        assert config.extra["base_url"] == "http://example.com"

    def test_frozen(self) -> None:
        config = LLMConfig(api_key="k", model="m", timeout_seconds=10.0)
        with pytest.raises(Exception):
            config.api_key = "new"  # type: ignore[misc]

    def test_empty_api_key_raises_config_error(self) -> None:
        with pytest.raises(LLMConfigError):
            LLMConfig(api_key="", model="m", timeout_seconds=10.0)

    def test_whitespace_only_api_key_raises_config_error(self) -> None:
        with pytest.raises(LLMConfigError):
            LLMConfig(api_key="   ", model="m", timeout_seconds=10.0)


# ── Exception hierarchy ──────────────────────────────────────────────────────


class TestExceptions:
    """FR-3: LLMConfigError and LLMError are distinct exception types."""

    def test_llm_config_error_is_exception(self) -> None:
        assert issubclass(LLMConfigError, Exception)

    def test_llm_error_is_exception(self) -> None:
        assert issubclass(LLMError, Exception)

    def test_config_error_not_subclass_of_llm_error(self) -> None:
        assert not issubclass(LLMConfigError, LLMError)

    def test_llm_error_not_subclass_of_config_error(self) -> None:
        assert not issubclass(LLMError, LLMConfigError)


# ── LLMProvider Protocol ─────────────────────────────────────────────────────


class TestLLMProviderProtocol:
    """FR-1: LLMProvider is a runtime_checkable Protocol with 2 methods."""

    def test_conforming_class_is_instance(self) -> None:
        class _FakeProvider:
            def generate_insights(self, context: dict, config: LLMConfig) -> str:
                return "{}"

            def send_chat_message(
                self,
                context: dict,
                history: list[dict],
                user_message: str,
                config: LLMConfig,
            ) -> str:
                return ""

        assert isinstance(_FakeProvider(), LLMProvider)

    def test_non_conforming_class_is_not_instance(self) -> None:
        class _Incomplete:
            def generate_insights(self, context: dict, config: LLMConfig) -> str:
                return "{}"

            # missing send_chat_message

        assert not isinstance(_Incomplete(), LLMProvider)


# ── InsightsResponse ─────────────────────────────────────────────────────────


class TestInsightsResponse:
    """FR-5: InsightsResponse is Pydantic model with documented constraints."""

    def test_valid_response_parses(self) -> None:
        raw = json.dumps(
            {
                "overview": ["Line 1", "Line 2"],
                "key_risks": ["Risk A"],
                "recommended_actions": ["Action 1", "Action 2"],
            }
        )
        result = InsightsResponse.model_validate_json(raw)
        assert result.overview == ["Line 1", "Line 2"]
        assert result.key_risks == ["Risk A"]
        assert result.recommended_actions == ["Action 1", "Action 2"]

    def test_round_trip_schema_to_validation(self) -> None:
        """model_json_schema() produces a schema; conforming JSON validates."""
        schema = InsightsResponse.model_json_schema()
        assert "properties" in schema
        assert "overview" in schema["properties"]
        assert "key_risks" in schema["properties"]
        assert "recommended_actions" in schema["properties"]

        # Generate conforming sample and validate
        sample = {
            "overview": ["Summary sentence."],
            "key_risks": ["High complexity in module X."],
            "recommended_actions": ["Refactor module X."],
        }
        result = InsightsResponse.model_validate_json(json.dumps(sample))
        assert len(result.recommended_actions) == 1

    def test_empty_overview_rejected(self) -> None:
        raw = json.dumps(
            {
                "overview": [],
                "key_risks": ["Risk"],
                "recommended_actions": ["Action"],
            }
        )
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_empty_key_risks_rejected(self) -> None:
        raw = json.dumps(
            {
                "overview": ["Ok"],
                "key_risks": [],
                "recommended_actions": ["Action"],
            }
        )
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_too_many_recommended_actions_rejected(self) -> None:
        raw = json.dumps(
            {
                "overview": ["Ok"],
                "key_risks": ["Risk"],
                "recommended_actions": ["A", "B", "C", "D"],
            }
        )
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_empty_recommended_actions_rejected(self) -> None:
        raw = json.dumps(
            {
                "overview": ["Ok"],
                "key_risks": ["Risk"],
                "recommended_actions": [],
            }
        )
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_missing_key_rejected(self) -> None:
        raw = json.dumps({"overview": ["Ok"], "key_risks": ["Risk"]})
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_non_string_items_rejected(self) -> None:
        raw = json.dumps(
            {
                "overview": [123],
                "key_risks": ["Risk"],
                "recommended_actions": ["Action"],
            }
        )
        with pytest.raises(Exception):
            InsightsResponse.model_validate_json(raw)

    def test_max_recommended_actions_boundary(self) -> None:
        """Exactly 3 recommended_actions is valid (boundary)."""
        raw = json.dumps(
            {
                "overview": ["Ok"],
                "key_risks": ["Risk"],
                "recommended_actions": ["A", "B", "C"],
            }
        )
        result = InsightsResponse.model_validate_json(raw)
        assert len(result.recommended_actions) == 3
