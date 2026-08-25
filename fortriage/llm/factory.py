"""Factory for constructing LLM provider adapters from configuration.

Reads ``.streamlit/llm_config.toml`` for adapter selection and non-secret
parameters, combines with ``api_key`` from ``st.secrets``, and returns a
fully constructed ``LLMProvider`` instance.
"""

from __future__ import annotations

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
        import importlib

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
        adapter's ``__init__`` rejects the config (e.g. missing
        ``extra["base_url"]``).
    """
    dotted_path = _ADAPTERS.get(adapter_name)
    if dotted_path is None:
        raise LLMConfigError(
            f"Unknown adapter '{adapter_name}'. Available: {sorted(_ADAPTERS.keys())}"
        )
    adapter_class = _import_adapter_class(dotted_path)
    return adapter_class(config)


def load_llm_config(
    api_key: str, config_path: Path | None = None
) -> tuple[LLMConfig, str]:
    """Load LLM configuration from TOML and combine with the API key.

    :param api_key: The secret API key (from ``st.secrets`` or env var).
    :param config_path: Override path to ``llm_config.toml`` (for testing).
        Defaults to the committed file at ``.streamlit/llm_config.toml``.
    :return: A tuple of ``(LLMConfig, adapter_name)`` ready to pass to
        ``get_provider()``.
    :raises LLMConfigError: if the config file is missing, malformed, or
        lacks required keys.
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

    adapter_name = llm_section.get("adapter")
    if not adapter_name:
        raise LLMConfigError("'adapter' key missing in [llm] section of config.")

    model = llm_section.get("model")
    if not model:
        raise LLMConfigError("'model' key missing in [llm] section of config.")

    timeout_seconds = llm_section.get("timeout_seconds", 30.0)
    extra = llm_section.get("extra", {})

    config = LLMConfig(
        api_key=api_key,
        model=model,
        timeout_seconds=float(timeout_seconds),
        extra=extra,
    )

    return config, adapter_name
