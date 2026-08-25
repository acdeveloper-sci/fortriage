"""Pure aggregation of :class:`PipelineResult` into LLM-ready context dicts.

This module builds the pre-aggregated dicts fed to the LLM provider layer
(``fortriage.llm``) for AI Insights and the follow-up chat — it never
sends raw CSVs/DataFrames to the LLM, and it never imports ``streamlit`` or
any provider SDK. It is the single place where the known Forti4D limitation
(``Strategy`` computed before ``Reachability_Status`` is available in a
standard run — see module docstring of each correction helper below) is
corrected for every downstream consumer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import pandas as pd

from fortriage.pipeline import PipelineResult

# ── Strategy vs. Reachability_Status correction ─────────────────────────────
#
# `Strategy` (report_migration_strategy.csv / report_prioritization.csv) is
# computed by Forti4D's cross_analysis.py at pipeline step 6 — BEFORE
# symbols/equivalences (steps 10, 12) and reachability (step 13) run in a
# standard analysis. This means the E4 penalty and the UNREACHABLE ->
# ELIMINATE rule are never applied when Strategy itself is calculated, even
# though `Reachability_Status` (computed later, via consolidate.py) is
# correct. A row can show a correct `Reachability_Status == "UNREACHABLE"`
# alongside a stale `Strategy` that doesn't reflect it. Every function below
# that counts/summarizes Strategy corrects for this by cross-referencing
# each unit's own `Reachability_Status`.


def _count_direct_migration_candidates(prioritization: pd.DataFrame) -> int:
    """Count units flagged `DIRECT_MIGRATION`, excluding stale UNREACHABLE rows.

    :param prioritization: The `report_prioritization.csv` DataFrame (or an
        equivalent DataFrame with `Strategy`/`Reachability_Status` columns).
    :return: The count of rows where `Strategy == "DIRECT_MIGRATION"` AND
        `Reachability_Status != "UNREACHABLE"` — a unit whose raw `Strategy`
        says `DIRECT_MIGRATION` but whose `Reachability_Status` is
        `UNREACHABLE` is never counted here, regardless of its stale
        `Strategy` value.
    """
    mask = (prioritization["Strategy"] == "DIRECT_MIGRATION") & (
        prioritization["Reachability_Status"] != "UNREACHABLE"
    )
    return int(mask.sum())


def _corrected_strategy_distribution(prioritization: pd.DataFrame) -> dict[str, int]:
    """Return the Strategy value-counts, corrected against Reachability_Status.

    Every row with `Reachability_Status == "UNREACHABLE"` is counted under
    `"ELIMINATE"` regardless of its raw `Strategy` value — this is the same
    correction rule as :func:`_count_direct_migration_candidates`, applied
    to the full distribution rather than a single count. Feeds both KPI 5's
    underlying data and the Recommended Actions section.

    :param prioritization: The `report_prioritization.csv` DataFrame (or an
        equivalent DataFrame with `Strategy`/`Reachability_Status` columns).
    :return: A dict mapping each corrected strategy label to its count. Real
        `Strategy` values are Forti4D's own vocabulary (`ELIMINATE`,
        `ANALYZE_UTILITY`, `DIRECT_MIGRATION`, `REPLACE_LIB`,
        `REFACTOR_CORE`, `REWRITE_ISOLATED`, `STANDARD_MIGRATION`), not a
        generic REWRITE/WRAP/RETIRE/KEEP vocabulary — no translation/mapping
        is introduced here.
    """
    effective = prioritization["Strategy"].where(
        prioritization["Reachability_Status"] != "UNREACHABLE", other="ELIMINATE"
    )
    return effective.value_counts().to_dict()


# ── Core knots (CC x Fan_In) ─────────────────────────────────────────────────


def _find_core_knots(
    prioritization: pd.DataFrame,
    top_n: int = 5,
    min_cc: int = 11,
    min_fan_in: int = 5,
) -> list[dict]:
    """Return the top *top_n* "core knot" units, ranked by `CC * Fan_In`.

    A "core knot" is a unit with both high Cyclomatic Complexity and high
    Fan-In — internally complex and heavily depended-upon, making it the
    highest-priority refactoring target per Forti4D's `interpretation.md`.
    The `min_cc`/`min_fan_in` thresholds are this application's own
    operationalization (not a literal Forti4D value) — see
    :data:`fortriage.config.AI_INSIGHTS_CORE_KNOT_MIN_CC` /
    `_MIN_FAN_IN` / `_TOP_N`.

    :param prioritization: The `report_prioritization.csv` DataFrame (or an
        equivalent DataFrame with `CC`/`Fan_In`/`File`/`Unit` columns).
    :param top_n: Maximum number of items to return.
    :param min_cc: Minimum `CC` a unit must have to qualify.
    :param min_fan_in: Minimum `Fan_In` a unit must have to qualify.
    :return: At most `top_n` small dicts (`file`, `unit`, `cc`, `fan_in`,
        `product`), sorted by `CC * Fan_In` descending. Returns `[]` (never
        raises) when no row qualifies.
    """
    candidates = prioritization[
        (prioritization["CC"] >= min_cc) & (prioritization["Fan_In"] >= min_fan_in)
    ].copy()
    candidates["product"] = candidates["CC"] * candidates["Fan_In"]
    top = candidates.sort_values("product", ascending=False).head(top_n)
    return [
        {
            "file": r.File,
            "unit": r.Unit,
            "cc": int(r.CC),
            "fan_in": int(r.Fan_In),
            "product": int(r.product),
        }
        for r in top.itertuples()
    ]


# ── Common coupling / clone concentration summaries ─────────────────────────


def _summarize_common_coupling(
    common_coupling: pd.DataFrame, top_n: int = 3
) -> list[dict]:
    """Return the top *top_n* highest-risk common-coupling blocks.

    Ranked by `Risk` (HIGH first, then MEDIUM, then LOW, then any other
    value), tie-broken by `N_Units` descending. Defensive: an empty input
    DataFrame (matching the criterion already used in `unit_modal.py`)
    always yields `[]` rather than raising.

    :param common_coupling: The `common_coupling.csv` DataFrame.
    :param top_n: Maximum number of items to return.
    :return: At most `top_n` small dicts (`block`, `n_units`, `n_files`,
        `risk`), or `[]` when *common_coupling* is empty.
    """
    if common_coupling.empty:
        return []
    risk_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    ranked = common_coupling.assign(
        _rank=common_coupling["Risk"].map(risk_order).fillna(3)
    ).sort_values(["_rank", "N_Units"], ascending=[True, False])
    return [
        {
            "block": r.Block,
            "n_units": int(r.N_Units),
            "n_files": int(r.N_Files),
            "risk": r.Risk,
        }
        for r in ranked.head(top_n).itertuples()
    ]


def _summarize_clone_concentration(clones: pd.DataFrame) -> dict:
    """Return a small summary of clone concentration by status.

    Defensive: an empty input DataFrame (matching the criterion already
    used in `unit_modal.py`) always yields the documented empty-but-valid
    shape rather than raising.

    :param clones: The `report_clones.csv` DataFrame.
    :return: `{"total_pairs": 0, "by_status": {}}` when *clones* is empty,
        otherwise `{"total_pairs": len(clones), "by_status": {...}}` with
        `by_status` mapping each `Status` value to its count.
    """
    if clones.empty:
        return {"total_pairs": 0, "by_status": {}}
    return {
        "total_pairs": len(clones),
        "by_status": clones["Status"].value_counts().to_dict(),
    }


# ── Public context builders ─────────────────────────────────────────────────


def build_insights_context(result: PipelineResult) -> dict:
    """Aggregate *result* into the pre-summarized context sent to the LLM.

    Never includes raw DataFrames or CSV dumps — every value is a scalar,
    a bounded list of small dicts, or a dict of counts. The 5 KPIs are
    computed entirely in Python here, never by the LLM.

    :param result: The completed pipeline result for the current run.
    :return: A dict with `kpis`, `overview_data`, `risk_data`, and
        `strategy_distribution` keys, per the design's Data Models section.
    """
    prioritization = result.prioritization
    unit_count = len(prioritization)

    kpis = {
        "units_analyzed": unit_count,
        "legacy_pct_avg": (
            round(float(prioritization["Pct_Legacy"].mean()), 1) if unit_count else 0.0
        ),
        "dead_code_units": int(
            (prioritization["Reachability_Status"] == "UNREACHABLE").sum()
        ),
        "critical_risk_units": int((prioritization["Priority"] == "CRITICAL").sum()),
        "direct_migration_candidates": _count_direct_migration_candidates(
            prioritization
        ),
    }
    strategy_distribution = _corrected_strategy_distribution(prioritization)

    return {
        "kpis": kpis,
        "overview_data": {
            "unit_count": unit_count,
            "file_count": int(prioritization["File"].nunique()),
            "tier_distribution": prioritization["Priority"].value_counts().to_dict(),
            "legacy_pct_avg": kpis["legacy_pct_avg"],
        },
        "risk_data": {
            "core_knots": _find_core_knots(prioritization),
            "common_coupling_risk": _summarize_common_coupling(result.common_coupling),
            "unreachable_count": kpis["dead_code_units"],
            "clone_concentration": _summarize_clone_concentration(result.clones),
        },
        "strategy_distribution": strategy_distribution,
    }


# ── Structured LLM response parsing ──────────────────────────────────────────


@dataclass(frozen=True)
class InsightsSections:
    """Parsed shape of the LLM's structured AI Insights response.

    `overview` (2-3 short declarative sentences), `key_risks` (1+ bullet
    findings), `recommended_actions` (1-3 prioritized, numbered items) —
    exactly the three free-text sections rendered below the KPI row.
    """

    overview: list[str]
    key_risks: list[str]
    recommended_actions: list[str]


class InsightsParseError(Exception):
    """Raised when the model's JSON text does not match the expected schema
    shape. Never a raw `json.JSONDecodeError`/`KeyError` — callers only ever
    need to catch this one type for "the response was malformed"."""


def parse_insights_response(json_text: str) -> InsightsSections:
    """Parse and strictly validate the LLM's structured JSON response.

    :param json_text: The raw JSON text returned by the LLM provider's
        ``generate_insights()`` — guaranteed non-empty by that function,
        but not guaranteed to be schema-valid.
    :return: A well-formed `InsightsSections` with
        `1 <= len(recommended_actions) <= 3`.
    :raises InsightsParseError: if `json_text` is not valid JSON, is
        missing any of the three expected keys, or any key's value does
        not match the documented shape (non-empty list of non-empty
        strings, with `recommended_actions` additionally bounded to 1-3
        items). Never lets a raw `json.JSONDecodeError`/`KeyError`/
        `ValueError`/`TypeError` escape.
    """
    try:
        data = json.loads(json_text)
        overview, key_risks, recommended_actions = (
            data["overview"],
            data["key_risks"],
            data["recommended_actions"],
        )
        if not (
            isinstance(overview, list)
            and overview
            and all(isinstance(s, str) and s for s in overview)
        ):
            raise ValueError("overview must be a non-empty list of non-empty strings")
        if not (
            isinstance(key_risks, list)
            and key_risks
            and all(isinstance(s, str) and s for s in key_risks)
        ):
            raise ValueError("key_risks must be a non-empty list of non-empty strings")
        if not (
            isinstance(recommended_actions, list)
            and 1 <= len(recommended_actions) <= 3
            and all(isinstance(s, str) and s for s in recommended_actions)
        ):
            raise ValueError("recommended_actions must contain 1-3 non-empty strings")
    except (json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
        raise InsightsParseError(f"Malformed insights response: {exc}") from exc
    return InsightsSections(
        overview=overview, key_risks=key_risks, recommended_actions=recommended_actions
    )


def build_chat_context(
    result: PipelineResult, insights_sections: Any | None = None
) -> dict:
    """Build the chat's context as a strict superset of the insights context.

    Extends (never recomputes) `build_insights_context(result)` with data
    from the other three dashboard views (Drilldown, Executive Summary,
    Report Explorer) and, when available, the exact text already shown to
    the user in the AI Insights view — so the chat can never contradict
    what the user already sees on screen.

    :param result: The completed pipeline result for the current run.
    :param insights_sections: Any object with `overview`, `key_risks`, and
        `recommended_actions` list attributes (accepts both legacy
        `InsightsSections` and the new `InsightsResponse` Pydantic model).
        When provided, the returned context gains a `displayed_insights`
        key mirroring exactly what `views/ai_insights.py` renders.
    :return: A dict containing every key/value pair from
        `build_insights_context(result)` unchanged, plus
        `drilldown_summary`, `executive_summary_text`,
        `report_explorer_summary`, and (when `insights_sections` is not
        `None`) `displayed_insights`.
    """
    context = build_insights_context(result)  # extend, never recompute

    top_units = result.prioritization.sort_values("Score", ascending=False).head(15)
    consolidated_lookup = result.consolidated.set_index(["File", "Unit"])
    drilldown_summary = []
    for row in top_units.itertuples():
        key = (row.File, row.Unit)
        extra = (
            consolidated_lookup.loc[key] if key in consolidated_lookup.index else None
        )
        drilldown_summary.append(
            {
                "file": row.File,
                "unit": row.Unit,
                "score": float(row.Score),
                "cc": int(row.CC),
                "fan_in": int(row.Fan_In),
                "fan_out": int(extra.Fan_Out) if extra is not None else None,
                "loc": int(extra.LOC) if extra is not None else None,
                "implicit_none": extra.Implicit_None if extra is not None else None,
                "has_equiv": extra.Has_Equiv if extra is not None else None,
            }
        )

    context["drilldown_summary"] = drilldown_summary
    context["executive_summary_text"] = result.project_summary
    context["report_explorer_summary"] = {
        "migration_strategy_distribution": context["strategy_distribution"],
        "common_coupling": context["risk_data"]["common_coupling_risk"],
        "clones": context["risk_data"]["clone_concentration"],
    }
    if insights_sections is not None:
        context["displayed_insights"] = {
            "kpis": context["kpis"],
            "overview": insights_sections.overview,
            "key_risks": insights_sections.key_risks,
            "recommended_actions": insights_sections.recommended_actions,
        }
    return context
