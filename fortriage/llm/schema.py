"""Pydantic model for the structured AI Insights response.

``InsightsResponse`` is the **single source of truth** for:
- Schema generation: ``InsightsResponse.model_json_schema()``
- Response validation: ``InsightsResponse.model_validate_json(raw_text)``
- Type used throughout the application (replaces the former
  ``InsightsSections`` dataclass).

Each adapter uses ``model_json_schema()`` as the starting point for the
JSON schema sent to its provider, then prunes/adapts it to the provider's
documented subset.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class InsightsResponse(BaseModel):
    """Parsed shape of the LLM's structured AI Insights response.

    ``overview`` (2-3 short declarative sentences), ``key_risks`` (1+
    bullet findings), ``recommended_actions`` (1-3 prioritized items).
    """

    overview: list[str] = Field(..., min_length=1)
    key_risks: list[str] = Field(..., min_length=1)
    recommended_actions: list[str] = Field(..., min_length=1, max_length=3)
