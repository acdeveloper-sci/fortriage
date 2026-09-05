"""Factory for constructing LLM provider adapters from configuration.

Reads ``.streamlit/llm_config.toml`` for named profiles (adapter, model,
timeout, extra, provider_label, api_key_secret_name), selects the active
profile, and returns a fully constructed ``LLMProvider`` instance.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from fortriage.llm.protocol import LLMConfig, LLMConfigError, LLMProvider

_LLM_CONFIG_PATH: Path = (
    Path(__file__).resolve().parent.parent.parent / ".streamlit" / "llm_config.toml"
)
"""Default path to the LLM configuration TOML file (lives in .streamlit/
alongside secrets.toml, at the project root)."""

_ADAPTERS: dict[str, str] = {
    "gemini_native": "fortriage.llm.gemini_native.GeminiNativeAdapter",
    "chat_completions": "fortriage.llm.chat_completions.ChatCompletionsPlug",
    "responses_api": "fortriage.llm.responses_api.ResponsesAPIPlug",
}
"""Registry mapping adapter names (from config) to their fully qualified
class paths. Lazy-imported to avoid loading all SDKs at startup."""


def _import_adapter_class(dotted_path: str) -> type:
    """Import and return the adapter class from its dotted module path.

    :param dotted_path: e.g. ``"fortriage.llm.gemini_native.GeminiNativeAdapter"``
    :return: The class object.
    :raises LLMConfigError: if the import fails.
    """
    module_path, class_name = dotted_path.rsplit(".", 1)
    try:
        module = importlib.import_module(module_path)
        return getattr(module, class_name)
    except (ImportError, AttributeError) as exc:
        raise LLMConfigError(
            f"Failed to import adapter class '{dotted_path}': {exc}"
        ) from exc


def get_provider(config: LLMConfig, adapter_name: str) -> LLMProvider:
    """Construct the adapter identified by *adapter_name*.

    :param config: Provider credentials/model/timeout/extra — already
        validated by ``LLMConfig.__post_init__`` (api_key non-empty).
    :param adapter_name: One of the keys in ``_ADAPTERS``.
    :return: A fully constructed ``LLMProvider`` instance.
    :raises LLMConfigError: if *adapter_name* is unknown, or if the
        adapter's ``__init__`` rejects the config.
    """
    dotted_path = _ADAPTERS.get(adapter_name)
    if dotted_path is None:
        raise LLMConfigError(
            f"Unknown adapter '{adapter_name}'. Available: {sorted(_ADAPTERS.keys())}"
        )
    adapter_class = _import_adapter_class(dotted_path)
    return adapter_class(config)


def load_llm_profile(config_path: Path | None = None) -> dict[str, Any]:
    """Load the active LLM profile from TOML config.

    Reads ``active_profile``, resolves the corresponding profile dict,
    and validates that all required keys are present.

    :param config_path: Override path to ``llm_config.toml`` (for testing).
    :return: The profile dict with keys: ``adapter``, ``model``,
        ``timeout_seconds``, ``provider_label``, ``api_key_secret_name``,
        and optionally ``extra`` (dict of adapter-specific params).
    :raises LLMConfigError: if the file is missing, malformed, or the
        profile is incomplete.
    """
    path = config_path or _LLM_CONFIG_PATH

    if not path.exists():
        raise LLMConfigError(f"LLM config file not found: {path}")

    try:
        import tomllib

        with open(path, "rb") as f:
            data = tomllib.load(f)
    except Exception as exc:
        raise LLMConfigError(f"Failed to parse LLM config: {exc}") from exc

    llm_section: dict[str, Any] = data.get("llm", {})

    active_profile_name = llm_section.get("active_profile")
    if not active_profile_name:
        raise LLMConfigError("'active_profile' key missing in [llm] section of config.")

    profiles = llm_section.get("profiles", {})
    profile = profiles.get(active_profile_name)
    if profile is None:
        raise LLMConfigError(
            f"Profile '{active_profile_name}' not found in [llm.profiles]. "
            f"Available: {sorted(profiles.keys())}"
        )

    # Validate required keys
    for required_key in ("adapter", "model", "api_key_secret_name"):
        if not profile.get(required_key):
            raise LLMConfigError(
                f"Profile '{active_profile_name}' is missing required key "
                f"'{required_key}'."
            )

    # Normalize: ensure extra is a dict, provider_label has a default
    profile.setdefault("extra", {})
    profile.setdefault("timeout_seconds", 30.0)
    profile.setdefault("provider_label", active_profile_name)

    return profile


def build_llm_config(
    profile: dict[str, Any], api_key: str
) -> tuple[LLMConfig, str, str]:
    """Combine a loaded profile with an API key into a ready-to-use config.

    :param profile: The dict returned by :func:`load_llm_profile`.
    :param api_key: The secret API key (resolved from ``st.secrets`` by
        the caller using ``profile["api_key_secret_name"]``).
    :return: A tuple of ``(LLMConfig, adapter_name, provider_label)``.
    :raises LLMConfigError: if ``LLMConfig`` construction fails (e.g.
        empty api_key).
    """
    config = LLMConfig(
        api_key=api_key,
        model=profile["model"],
        timeout_seconds=float(profile["timeout_seconds"]),
        extra={
            **profile.get("extra", {}),
            "structured_output_supported": profile.get(
                "structured_output_supported", True
            ),
        },
    )

    return config, profile["adapter"], profile["provider_label"]
