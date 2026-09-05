"""LLM provider abstraction layer for ForTriage.

Re-exports the public API consumed by ``views/ai_insights.py`` and
``insights_context.py``. No adapter class is exported here — consumers
depend only on the Protocol and types.
"""

from fortriage.llm.factory import build_llm_config, get_provider, load_llm_profile
from fortriage.llm.protocol import LLMConfig, LLMConfigError, LLMError, LLMProvider
from fortriage.llm.schema import InsightsResponse

__all__ = [
    "InsightsResponse",
    "LLMConfig",
    "LLMConfigError",
    "LLMError",
    "LLMProvider",
    "build_llm_config",
    "get_provider",
    "load_llm_profile",
]
