# Design Document: AI Insights

## Overview

Esta feature agrega una vista **AI Insights** que, a partir del `PipelineResult`
ya calculado por Forti4D, produce un resumen ejecutivo generado por IA: 5
tarjetas KPI (calculadas en Python, determinísticas) seguidas de 3 secciones
de texto libre generadas por Gemini vía `response_schema` (Overview, Key
Risks, Recommended Actions). También habilita la entrada de navegación
"AI Insights" (hoy deshabilitada a propósito en `app.py`) y construye — sin
activarla en la UI — un chat conversacional de seguimiento.

Todo el código nuevo es Python, siguiendo el layout plano ya establecido en
`fortriage/` (sin subpaquetes nuevos, mismo patrón Port/Adapter simplificado
de `pipeline.py`).

## Architecture

Todo el código nuevo vive en el layout plano existente de `fortriage/`, sin
subpaquetes nuevos — mismo patrón Port/Adapter simplificado que `pipeline.py`
ya establece un nivel más arriba. `gemini_client.py` es el único punto de
entrada al SDK de Google AI Studio; todo lo demás (contexto, vista, prompts)
es agnóstico al proveedor.

```
fortriage/
├── config.py              ← extendido: PROMPTS_DIR, modelo, flags, umbrales
├── state.py                ← extendido: session_state keys de AI Insights
├── insights_context.py     ← NUEVO: build_insights_context, build_chat_context,
│                              InsightsSections, parse_insights_response
│                              (puro — sin Streamlit, sin SDK de Google)
├── prompts.py               ← NUEVO: load_prompt(name) -> str (carga en runtime)
├── gemini_client.py          ← NUEVO: único módulo que importa `google.genai`.
│                              generate_insights(), send_chat_message()
├── app.py                   ← modificado: habilita nav "AI Insights"
└── views/
    ├── overview.py            ← modificado: dispara run_insights_generation()
    └── ai_insights.py          ← NUEVO: render(), run_insights_generation()

prompts/                      ← NUEVO, fuera de fortriage/ — recursos externos,
├── system_domain_framing.md    editables sin tocar código Python.
├── grounding_excerpt.md
├── format_rules.md
├── few_shot_example.md
└── chat_guardrail.md
```

`prompts/` vive como recurso externo versionado en el repo, cargado en
runtime desde una ruta configurable (`FORTRIAGE_PROMPTS_DIR`, mismo patrón de
override por variable de entorno que `FORT_SRC`/`FORT_OUT` en `pipeline.py`).
En el despliegue actual (Streamlit Community Cloud, git-based) cambiar estos
archivos todavía implica un `git push` que dispara un redeploy automático —
no hay verdadera edición "en caliente" sin tocar el repo con esta
infraestructura. Lo que sí se cumple estrictamente es la parte no negociable:
ningún string de prompt vive como literal dentro de un archivo `.py`.

## Main Algorithm/Workflow

```mermaid
sequenceDiagram
    participant U as User
    participant OV as views/overview.py
    participant AI as views/ai_insights.py
    participant IC as insights_context.py
    participant GC as gemini_client.py
    participant ST as state.py

    U->>OV: click "Run analysis"
    OV->>OV: run_pipeline() -> PipelineResult
    OV->>ST: pipeline_result = result
    OV->>AI: run_insights_generation(result)
    AI->>IC: build_insights_context(result)
    IC-->>AI: context (dict, solo datos pre-agregados)
    AI->>GC: generate_insights(context, config)
    alt success
        GC-->>AI: raw JSON (str)
        AI->>IC: parse_insights_response(raw JSON)
        IC-->>AI: InsightsSections
        AI->>ST: ai_insights_result, ai_insights_kpis
        AI->>IC: build_chat_context(result, sections)
        IC-->>AI: chat_context (dict)
        AI->>ST: chat_context
    else failure (rate limit / timeout / malformed)
        GC-->>AI: LLMError / InsightsParseError
        AI->>ST: ai_insights_error = generic message
    end
    OV->>OV: rerun (nav ya habilitada)

    U->>AI: click nav "AI Insights"
    AI->>ST: read ai_insights_result / ai_insights_kpis / ai_insights_error
    AI->>AI: render KPI row + 3 text sections (or st.error + Retry)
```

## Components and Interfaces

| Módulo | Responsabilidad | Depende de | Nunca importa |
|---|---|---|---|
| `insights_context.py` | Agrega `PipelineResult` en dicts pre-agregados (KPIs, riesgos, distribución de strategy corregida) para insights y chat. Puro. | `pipeline.PipelineResult`, `pandas` | `streamlit`, `google.genai` |
| `prompts.py` | Carga texto de prompt desde `prompts/*.md` en runtime. | `pathlib`, `config.PROMPTS_DIR` | `streamlit`, `google.genai` |
| `gemini_client.py` | Único adapter del proveedor. Llama al SDK de Google AI Studio con `response_schema` (insights) o sin él (chat). | `google.genai`, `prompts.load_prompt` | nada de `fortriage/views` |
| `views/ai_insights.py` | Orquesta: dispara la generación tras "Run analysis", renderiza KPIs + 3 secciones + (chat oculto), maneja retry. | `insights_context`, `gemini_client`, `state` | `google.genai` directamente |

## Data Models

### `InsightsSections` (forma parseada de la respuesta del LLM)

| Campo | Tipo | Regla |
|---|---|---|
| `overview` | `list[str]` | 2-3 oraciones declarativas cortas, no vacío |
| `key_risks` | `list[str]` | 1+ hallazgos, un ítem por viñeta |
| `recommended_actions` | `list[str]` | 1 a 3 ítems, numerados en la UI |

### `insights_context` dict (KPIs + 3 secciones de datos)

| Clave | Forma | Fuente |
|---|---|---|
| `kpis` | dict de 5 escalares | `report_prioritization.csv` |
| `overview_data` | dict de conteos/promedios | `report_prioritization.csv` |
| `risk_data` | dict con `core_knots` (lista acotada), `common_coupling_risk` (lista acotada), `unreachable_count` (int), `clone_concentration` (dict) | `report_prioritization.csv`, `common_coupling.csv`, `report_clones.csv` |
| `strategy_distribution` | dict `{strategy_corregida: conteo}` | `report_prioritization.csv`, corregido contra `Reachability_Status` |

### `chat_context` dict — superset de `insights_context`

Agrega `drilldown_summary` (lista acotada de las 15 unidades top por
`Score`, cruzadas contra `report_consolidated.csv`), `executive_summary_text`
(el `project_summary` completo), `report_explorer_summary` (resumen de las
3 vistas de Report Explorer) y, cuando ya existe, `displayed_insights` (el
texto exacto que el usuario ve en pantalla — KPIs + 3 secciones).

## Core Interfaces/Types

```python
# insights_context.py — puro, sin Streamlit ni SDK de Google

from __future__ import annotations

import json
from dataclasses import dataclass

import pandas as pd

from fortriage.pipeline import PipelineResult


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


def build_insights_context(result: PipelineResult) -> dict: ...
def build_chat_context(
    result: PipelineResult, insights_sections: InsightsSections | None = None
) -> dict: ...
def parse_insights_response(json_text: str) -> InsightsSections: ...
```

```python
# gemini_client.py — único módulo que importa `google.genai`

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LLMConfig:
    """Provider credentials/model selection. Built by the caller from
    `st.secrets` — this module never imports `streamlit` and never reads
    secrets directly."""

    api_key: str
    model: str
    timeout_seconds: float


class LLMError(Exception):
    """Raised for any Gemini API failure: auth, rate limit (free tier —
    1500 req/day), timeout, or transport error. Callers must show a
    generic, provider-agnostic message — never this exception's text."""


def generate_insights(context: dict, config: LLMConfig) -> str: ...
def send_chat_message(
    context: dict, history: list[dict], user_message: str, config: LLMConfig
) -> str: ...
```

```python
# prompts.py

def load_prompt(name: str) -> str: ...


class PromptNotFoundError(Exception):
    """Raised when `name` does not resolve to a real file under
    `config.PROMPTS_DIR`."""
```

## Key Functions with Formal Specifications

### `insights_context._count_direct_migration_candidates()`

```python
def _count_direct_migration_candidates(prioritization: pd.DataFrame) -> int:
    mask = (prioritization["Strategy"] == "DIRECT_MIGRATION") & (
        prioritization["Reachability_Status"] != "UNREACHABLE"
    )
    return int(mask.sum())
```

**Preconditions:** `prioritization` has `Strategy` and `Reachability_Status`
columns (the `report_prioritization.csv` shape — both already populated
correctly per-unit, per the known Forti4D limitation described below).

**Postconditions:** returns a count that never includes a unit whose
`Reachability_Status == "UNREACHABLE"`, even if its (stale) `Strategy`
column says `DIRECT_MIGRATION`. This is KPI 5's exact correction rule.

**Loop invariants:** N/A (vectorized boolean mask, no explicit loop).

### `insights_context._corrected_strategy_distribution()`

```python
def _corrected_strategy_distribution(prioritization: pd.DataFrame) -> dict[str, int]:
    effective = prioritization["Strategy"].where(
        prioritization["Reachability_Status"] != "UNREACHABLE", other="ELIMINATE"
    )
    return effective.value_counts().to_dict()
```

**Preconditions:** same as above.

**Postconditions:** every row with `Reachability_Status == "UNREACHABLE"` is
counted under `"ELIMINATE"` regardless of its raw `Strategy` value. All
other rows keep their raw `Strategy` value. Feeds both KPI 5's underlying
data and the Recommended Actions distribution — computed once, reused by
both.

> **Nota de fundamentación:** el brief original menciona
> "REWRITE/WRAP/RETIRE/KEEP" como vocabulario de Strategy. Los valores
> reales que produce `cross_analysis.py` son
> `ELIMINATE, ANALYZE_UTILITY, DIRECT_MIGRATION, REPLACE_LIB,
> REFACTOR_CORE, REWRITE_ISOLATED, STANDARD_MIGRATION`
> (`.docs/forti4d-reference/.../cross_analysis.md`). Se usan los valores
> reales de la columna — no la nomenclatura genérica del brief — para no
> introducir una traducción/mapeo que Forti4D no define. Se documenta aquí
> explícitamente como decisión.

### `insights_context._find_core_knots()`

```python
def _find_core_knots(
    prioritization: pd.DataFrame, top_n: int = 5, min_cc: int = 11, min_fan_in: int = 5
) -> list[dict]:
    candidates = prioritization[
        (prioritization["CC"] >= min_cc) & (prioritization["Fan_In"] >= min_fan_in)
    ].copy()
    candidates["product"] = candidates["CC"] * candidates["Fan_In"]
    top = candidates.sort_values("product", ascending=False).head(top_n)
    return [
        {"file": r.File, "unit": r.Unit, "cc": int(r.CC), "fan_in": int(r.Fan_In),
         "product": int(r.product)}
        for r in top.itertuples()
    ]
```

**Preconditions:** `prioritization` has `CC`, `Fan_In`, `File`, `Unit`.

**Postconditions:** returns at most `top_n` items, sorted by `CC * Fan_In`
descending; returns `[]` (never raises) when no row qualifies.

> **Nota de fundamentación:** `interpretation.md` define "core knot" como
> CC alto + Fan-In alto y sugiere ordenar por `CC × Fan_In`, pero no fija un
> umbral conjunto único. `min_cc=11` (no `LOW`, según la escala de
> `complexity.md`) y `min_fan_in=5` (no "low coupling", según la tabla de
> Fan-In de `interpretation.md`) son la operacionalización elegida aquí —
> documentada como decisión propia, no como valor literal de Forti4D.
> Configurable vía `config.AI_INSIGHTS_CORE_KNOT_MIN_CC` /
> `_MIN_FAN_IN` / `_TOP_N`.

### `insights_context._summarize_common_coupling()` / `_summarize_clone_concentration()`

```python
def _summarize_common_coupling(common_coupling: pd.DataFrame, top_n: int = 3) -> list[dict]:
    if common_coupling.empty:
        return []
    risk_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    ranked = common_coupling.assign(
        _rank=common_coupling["Risk"].map(risk_order).fillna(3)
    ).sort_values(["_rank", "N_Units"], ascending=[True, False])
    return [
        {"block": r.Block, "n_units": int(r.N_Units), "n_files": int(r.N_Files), "risk": r.Risk}
        for r in ranked.head(top_n).itertuples()
    ]


def _summarize_clone_concentration(clones: pd.DataFrame) -> dict:
    if clones.empty:
        return {"total_pairs": 0, "by_status": {}}
    return {
        "total_pairs": len(clones),
        "by_status": clones["Status"].value_counts().to_dict(),
    }
```

**Preconditions:** none beyond the documented `common_coupling.csv` /
`report_clones.csv` column shapes.

**Postconditions:** an empty input DataFrame (`.empty`, per the same
defensive criterion already required in `unit_modal.py`'s graceful-lookup
pattern) always yields the documented empty-but-valid shape (`[]` or
`{"total_pairs": 0, "by_status": {}}`) — never raises, never omits the key
from the returned context.

### `insights_context.build_insights_context()`

```python
def build_insights_context(result: PipelineResult) -> dict:
    prioritization = result.prioritization
    unit_count = len(prioritization)

    kpis = {
        "units_analyzed": unit_count,
        "legacy_pct_avg": round(float(prioritization["Pct_Legacy"].mean()), 1)
        if unit_count else 0.0,
        "dead_code_units": int((prioritization["Reachability_Status"] == "UNREACHABLE").sum()),
        "critical_risk_units": int((prioritization["Priority"] == "CRITICAL").sum()),
        "direct_migration_candidates": _count_direct_migration_candidates(prioritization),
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
```

**Preconditions:** `result` is a valid `PipelineResult` (see `pipeline.py`).

**Postconditions:** the returned dict contains only scalars, lists of
small dicts, and dicts of counts — never a `pandas.DataFrame`, never a raw
CSV string, and never more than `AI_INSIGHTS_CORE_KNOT_TOP_N` +
`AI_INSIGHTS_COMMON_COUPLING_TOP_N` + a handful of counters worth of rows.
This is the hard "never send raw CSVs to the LLM" property, satisfied by
construction (every value is either a computed scalar or a bounded,
pre-summarized list/dict).

**Loop invariants:** N/A — every helper above is either vectorized or
bounded by `top_n`.

### `insights_context.build_chat_context()`

```python
def build_chat_context(
    result: PipelineResult, insights_sections: InsightsSections | None = None
) -> dict:
    context = build_insights_context(result)  # extend, never recompute

    top_units = result.prioritization.sort_values("Score", ascending=False).head(15)
    consolidated_lookup = result.consolidated.set_index(["File", "Unit"])
    drilldown_summary = []
    for row in top_units.itertuples():
        key = (row.File, row.Unit)
        extra = consolidated_lookup.loc[key] if key in consolidated_lookup.index else None
        drilldown_summary.append({
            "file": row.File, "unit": row.Unit, "score": float(row.Score),
            "cc": int(row.CC), "fan_in": int(row.Fan_In),
            "fan_out": int(extra.Fan_Out) if extra is not None else None,
            "loc": int(extra.LOC) if extra is not None else None,
            "implicit_none": extra.Implicit_None if extra is not None else None,
            "has_equiv": extra.Has_Equiv if extra is not None else None,
        })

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
```

**Preconditions:** same as `build_insights_context`. `insights_sections`
is `None` only transiently, if this is ever called before the structured
generation step completes (not the normal flow — see Correctness
Properties).

**Postconditions:** the returned dict is a strict superset of
`build_insights_context(result)` — every key/value pair present there is
present here unchanged (never recomputed independently, per the explicit
"extiéndelo, no lo recalcules" requirement). When `insights_sections` is
provided, `context["displayed_insights"]` mirrors exactly what
`views/ai_insights.py` renders on screen, so the chat can never contradict
the summary the user already sees in the same view.

> **Nota de firma:** el brief da la firma ilustrativa
> `build_chat_context(result: PipelineResult) -> dict`. Se agrega el
> parámetro opcional `insights_sections` (con default `None`) porque el
> requisito explícito — "debe incluir el texto ya generado del resumen" —
> es imposible de cumplir sin él, dado que `PipelineResult` no conoce nada
> sobre el resultado del LLM. Se documenta aquí como decisión explícita.

### `insights_context.parse_insights_response()`

```python
def parse_insights_response(json_text: str) -> InsightsSections:
    try:
        data = json.loads(json_text)
        overview, key_risks, recommended_actions = (
            data["overview"], data["key_risks"], data["recommended_actions"]
        )
        if not (isinstance(overview, list) and overview
                and all(isinstance(s, str) and s for s in overview)):
            raise ValueError("overview must be a non-empty list of non-empty strings")
        if not (isinstance(key_risks, list) and key_risks
                and all(isinstance(s, str) and s for s in key_risks)):
            raise ValueError("key_risks must be a non-empty list of non-empty strings")
        if not (isinstance(recommended_actions, list) and 1 <= len(recommended_actions) <= 3
                and all(isinstance(s, str) and s for s in recommended_actions)):
            raise ValueError("recommended_actions must contain 1-3 non-empty strings")
    except (json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
        raise InsightsParseError(f"Malformed insights response: {exc}") from exc
    return InsightsSections(
        overview=overview, key_risks=key_risks, recommended_actions=recommended_actions
    )
```

**Preconditions:** `json_text` is whatever `gemini_client.generate_insights()`
returned (guaranteed by that function to be non-empty, but not guaranteed
to be schema-valid — `response_schema` constrains generation, it does not
formally prove the SDK never returns edge-case malformed text).

**Postconditions:** returns a well-formed `InsightsSections` with
`1 <= len(recommended_actions) <= 3`, or raises `InsightsParseError` — never
a partially-populated object, never a raw stdlib exception.

> **Nota de fundamentación:** el brief original pedía "2-3 acciones
> priorizadas" para Recommended Actions. Se relaja el mínimo a 1 (rango
> `[1, 3]` en vez de `[2, 3]`) porque un corpus con pocos riesgos
> significativos puede legítimamente justificar una sola acción
> recomendada. Forzar un mínimo de 2 presionaría al LLM a inventar una
> segunda acción de relleno solo para satisfacer el schema — exactamente
> el tipo de contenido de relleno que Property 9 ("Sin relleno en fallo")
> ya prohíbe en el resto de este design, aunque ahí aplique al camino de
> error y no al de éxito. Se documenta aquí como decisión explícita,
> igual criterio que el vocabulario real de `Strategy` y el umbral de
> core knot.

### `gemini_client.generate_insights()`

```python
def generate_insights(context: dict, config: LLMConfig) -> str:
    client = genai.Client(api_key=config.api_key)
    system_instruction = "\n\n".join([
        load_prompt("system_domain_framing.md"),
        load_prompt("grounding_excerpt.md"),
        load_prompt("format_rules.md"),
        load_prompt("few_shot_example.md"),
    ])
    try:
        response = client.models.generate_content(
            model=config.model,
            contents=json.dumps(context),
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_json_schema=_INSIGHTS_RESPONSE_SCHEMA,
                http_options=types.HttpOptions(timeout=config.timeout_seconds * 1000),
            ),
        )
    except Exception as exc:
        raise LLMError("Failed to generate AI Insights.") from exc
    if not response.text:
        raise LLMError("Empty response from the insights model.")
    return response.text
```

**Preconditions:** `context` comes only from `build_insights_context()`
(never a raw DataFrame/CSV). `config.api_key` may be empty (unconfigured
secret) — this is not validated here; an empty key surfaces as an auth
failure from the SDK, caught by the same `except Exception` and re-raised
as a generic `LLMError`.

**Postconditions:** returns non-empty JSON text conforming to
`_INSIGHTS_RESPONSE_SCHEMA`, or raises `LLMError` — every SDK-level
failure (auth, the free tier's 1500 req/day rate limit, timeout, transport
error) is caught by the single broad `except Exception` and normalized to
one exception type carrying no provider-identifying text.

### `gemini_client.send_chat_message()`

```python
def send_chat_message(
    context: dict, history: list[dict], user_message: str, config: LLMConfig
) -> str:
    client = genai.Client(api_key=config.api_key)
    guardrail = load_prompt("chat_guardrail.md")
    contents = [
        types.Content(role=turn["role"], parts=[types.Part.from_text(text=turn["text"])])
        for turn in history
    ]
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(
            text=f"Context (JSON): {json.dumps(context)}\n\nQuestion: {user_message}"
        )])
    )
    try:
        response = client.models.generate_content(
            model=config.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=guardrail,
                http_options=types.HttpOptions(timeout=config.timeout_seconds * 1000),
            ),
        )
    except Exception as exc:
        raise LLMError("Failed to generate a chat reply.") from exc
    return response.text or ""
```

**Preconditions:** `context` comes from `build_chat_context()`. `history`
holds only prior turns already appended to `state.chat_history` (never
includes the current `user_message`, which is appended separately).

**Postconditions:** returns the model's free-text reply, or raises
`LLMError`. No `response_schema`/`response_json_schema` is set here — see
Correctness Properties for why the chat path is intentionally unconstrained
at the API level.

### `views/ai_insights.run_insights_generation()`

```python
def run_insights_generation(result: PipelineResult) -> None:
    st.session_state.ai_insights_error = None
    context = insights_context.build_insights_context(result)
    llm_config = _load_llm_config()
    try:
        raw_json = gemini_client.generate_insights(context, llm_config)
        sections = insights_context.parse_insights_response(raw_json)
    except (gemini_client.LLMError, insights_context.InsightsParseError):
        st.session_state.ai_insights_result = None
        st.session_state.ai_insights_kpis = None
        st.session_state.ai_insights_error = (
            "AI Insights could not be generated for this run. Please try again."
        )
        return
    st.session_state.ai_insights_result = sections
    st.session_state.ai_insights_kpis = context["kpis"]
    st.session_state.chat_context = insights_context.build_chat_context(result, sections)
```

**Preconditions:** `result` is the just-completed run's `PipelineResult`.
Called either (a) once by `views/overview.py::_run_analysis()`, inside its
existing `try` block, right after `state.pipeline_result` is set, or (b) by
this module's own "Retry" button.

**Postconditions:** exactly one of `state.ai_insights_result` /
`state.ai_insights_error` is non-`None` when this function returns — never
both, never neither (see Correctness Properties). Never raises — every
failure path from `insights_context`/`gemini_client` is caught here so a
broken AI Insights step can never fail the pipeline run that just
succeeded.

## Example Usage

```python
# views/overview.py::_run_analysis(), inside the existing try block,
# right after the pipeline result is stored — reuses the same
# try/finally that already clears `analysis_in_progress`.
st.session_state.pipeline_result = result
st.session_state.last_run_completed_at = datetime.now()
st.session_state.run_id = _generate_run_id()
with st.spinner("Generating AI Insights..."):
    ai_insights.run_insights_generation(result)
# `finally: st.session_state.analysis_in_progress = False` (unchanged)
```

```python
# views/ai_insights.py::render()
def render() -> None:
    if st.session_state.pipeline_result is None:
        st.info("Run an analysis from the Overview tab to see AI Insights.")
        return

    st.title("AI Insights")
    st.caption("AI-generated executive summary of this run's results.")

    if st.session_state.ai_insights_error:
        st.error(st.session_state.ai_insights_error)
        if st.button("Retry", key="ai_insights_retry"):
            run_insights_generation(st.session_state.pipeline_result)
            st.rerun()
        return

    if st.session_state.ai_insights_result is None:
        st.info("AI Insights has not been generated yet.")
        return

    _render_kpi_row(st.session_state.ai_insights_kpis)
    _render_sections(st.session_state.ai_insights_result)
    if config.AI_INSIGHTS_CHAT_ENABLED:
        _render_chat()
```

```python
# app.py — nav enablement (was permanently disabled=True)
if st.button(
    "AI Insights",
    disabled=pipeline_result_is_none,
    key="nav_ai_insights",
    use_container_width=True,
):
    st.session_state.current_view = "ai_insights"

_VIEW_DISPATCH["ai_insights"] = ai_insights.render
```

## Error Handling

| Escenario | Condición | Respuesta | Recuperación |
|---|---|---|---|
| Rate limit del free tier (1500 req/día) | `generate_content` lanza excepción del SDK | `LLMError` genérico → `st.error("AI Insights could not be generated for this run. Please try again.")`, sin mencionar el proveedor | Botón "Retry" reintenta `run_insights_generation()` |
| Timeout de red | `http_options.timeout` excedido | mismo `LLMError` genérico | mismo botón "Retry" |
| Respuesta malformada (JSON inválido o forma inesperada) | `parse_insights_response` no puede validar la forma | `InsightsParseError` capturado por `run_insights_generation`, mismo mensaje genérico | mismo botón "Retry" |
| `common_coupling.csv` / `report_clones.csv` vacíos | `.empty` en `_summarize_common_coupling`/`_summarize_clone_concentration` | no es error — se retorna la forma vacía documentada (`[]` / `{"total_pairs": 0, ...}`) | N/A, es el camino feliz |
| Chat: falla de API | `send_chat_message` lanza `LLMError` | fuera de alcance de UI en este spec (`AI_INSIGHTS_CHAT_ENABLED = False`); cuando se habilite, mismo patrón: mensaje genérico en el hilo del chat | reintento manual del usuario re-enviando el mensaje |
| Archivo de prompt faltante | `load_prompt()` no encuentra el archivo bajo `PROMPTS_DIR` | `PromptNotFoundError` — error de configuración, no de runtime del usuario; no se enmascara, se deja propagar (falla rápido en desarrollo/deploy, no algo que el usuario final deba "reintentar") | corregir `FORTRIAGE_PROMPTS_DIR` o el archivo faltante en el repo |

Ningún camino de error rellena las tarjetas KPI ni las 3 secciones con
contenido por defecto — `render()` retorna temprano en presencia de
`state.ai_insights_error` (ver Property 9).

## Testing Strategy

### Unit testing

- `insights_context.py`: cada función privada (`_count_direct_migration_candidates`,
  `_corrected_strategy_distribution`, `_find_core_knots`,
  `_summarize_common_coupling`, `_summarize_clone_concentration`) probada
  con DataFrames pequeños construidos a mano — incluyendo el caso vacío
  para las dos funciones de resumen defensivas.
- `parse_insights_response`: casos válidos, JSON inválido, claves
  faltantes, `recommended_actions` con 0 o 4+ ítems (debe lanzar
  `InsightsParseError` en ambos).
- `gemini_client.py`: `generate_content`/SDK mockeado — nunca llamadas
  reales a la API en tests. Verificar que toda excepción del mock se
  normaliza a `LLMError`.
- `prompts.load_prompt`: archivo existente vs. faltante (`PromptNotFoundError`).

### Property-based testing

**Library**: `hypothesis` (ya en `dependency-groups.dev` de `pyproject.toml`).

- Property 2 y 3 (corrección Strategy/Reachability, KPI dead code fiel a
  Reachability): generar DataFrames de `report_prioritization.csv`
  sintéticos con `Strategy`/`Reachability_Status` combinados
  arbitrariamente vía `hypothesis.strategies` y verificar las invariantes
  algebraicas descritas abajo, no solo ejemplos fijos.
- Property 4 (extensión, no recomputo): generar `PipelineResult`
  sintéticos y verificar `build_chat_context(result)` ⊇
  `build_insights_context(result)` por igualdad de cada clave compartida.
- Property 5 (nunca CSVs crudos): verificar recursivamente que ningún valor
  del dict retornado es una instancia de `pd.DataFrame` ni una `str` que
  contenga un separador `,` en cada línea con más de N líneas (heurística
  anti-CSV-crudo).

### Integration testing

- Mock de `gemini_client.generate_insights`/`send_chat_message` a nivel de
  módulo (sin red real) para probar el flujo completo
  `views/overview.py::_run_analysis` → `run_insights_generation` →
  `state.ai_insights_result`/`state.chat_context`, igual al patrón de
  mocking ya usado para `run_pipeline` en `tests/test_overview.py`.

## Correctness Properties

### Property 1: Atomicidad del resultado
∀ invocación de `run_insights_generation`: exactamente uno de
`{state.ai_insights_result, state.ai_insights_error}` es no-`None` al
retornar — nunca ambos, nunca ninguno. La UI nunca muestra tarjetas KPI
parciales junto a un error.

**Validates: Requirements 9.6**

### Property 2: Corrección Strategy vs. Reachability
∀ fila donde `Reachability_Status == "UNREACHABLE"`: tanto
`direct_migration_candidates` como `strategy_distribution` tratan esa
unidad como `"ELIMINATE"`, independientemente del valor crudo de
`Strategy`.

**Validates: Requirements 3.1, 3.2, 3.3, 3.5**

### Property 3: KPI "Dead code units" es fiel a Reachability, no a Priority
`kpis["dead_code_units"] == (prioritization["Reachability_Status"] ==
"UNREACHABLE").sum()` exactamente — nunca derivado de
`Priority == "DEAD_CODE"`, aunque coincidan en la práctica.

**Validates: Requirements 3.4, 4.2**

### Property 4: Extensión, no recomputo
∀ clave `k` en `build_insights_context(result)`:
`build_chat_context(result, s)[k] == build_insights_context(result)[k]` —
el contexto del chat siempre contiene, sin alterar, todo lo que ya
contiene el contexto de insights.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4**

### Property 5: Nunca CSVs crudos
∀ valor `v` en el dict retornado por `build_insights_context` o
`build_chat_context`: `v` es un escalar, una lista acotada de dicts
pequeños, o un dict de conteos — nunca un `pandas.DataFrame` ni una cadena
que sea el volcado literal de un CSV.

**Validates: Requirements 5.1, 5.4**

### Property 6: Aislamiento del proveedor
Ningún módulo salvo `gemini_client.py` importa `google` o `google.genai`.
`insights_context.py` y `views/ai_insights.py` no dependen de ningún
tipo/símbolo específico de Google.

**Validates: Requirements 8.2, 8.3, 11.1, 11.4**

### Property 7: Dos mecanismos de control distintos
`generate_insights()` siempre fija `response_mime_type`/
`response_json_schema` (forma forzada); `send_chat_message()` nunca lo
hace — su única defensa es el prompt de `chat_guardrail.md`. Ningún código
intenta aplicar `response_schema` al chat.

**Validates: Requirements 8.1, 12.4**

### Property 8: Chat inactivo por construcción
Si `config.AI_INSIGHTS_CHAT_ENABLED is False`, ninguna llamada a
`st.chat_input`/`st.chat_message` se alcanza en tiempo de ejecución — el
bloque completo queda detrás de ese único `if`.

**Validates: Requirements 12.3**

### Property 9: Sin relleno en fallo
Si `state.ai_insights_error` está seteado, `render()` retorna antes de
intentar leer `ai_insights_kpis`/`ai_insights_result` — nunca se muestra
una tarjeta KPI con valor inventado o en blanco.

**Validates: Requirements 9.2, 9.3, 9.4, 9.5**

### Property 10: `recommended_actions` acotado
`parse_insights_response` nunca retorna una instancia con
`len(recommended_actions)` fuera de `[1, 3]` — o retorna eso, o lanza
`InsightsParseError`, nunca un tercer estado.

**Validates: Requirements 7.4, 8.4, 8.5**

### Property 11: Prompts nunca hardcodeados
`grep -r "response_mime_type\|Fortran legacy\|COMMON/EQUIVALENCE" fortriage/*.py`
(fuera de `gemini_client.py`'s propio uso de `load_prompt`) no debe
encontrar texto de prompt embebido como literal — todo pasa por
`prompts.load_prompt()`.

**Validates: Requirements 10.1, 10.4**

## Extensiones a `config.py`

```python
PROMPTS_DIR: Path = Path(
    os.environ.get(
        "FORTRIAGE_PROMPTS_DIR",
        str(Path(__file__).resolve().parent.parent / "prompts"),
    )
)
"""Root directory for externally-authored LLM prompt resources. Overridable
via env var, mirroring the FORT_SRC/FORT_OUT pattern in pipeline.py."""

AI_INSIGHTS_MODEL: str = "gemini-3.5-flash-lite"
"""Gemini model ID for structured insights generation and chat. Gemini 2.0
Flash/Flash-Lite were shut down June 1, 2026 — gemini-3.5-flash-lite is the
current GA (production-ready), free-tier Flash-Lite model as of this
design's writing (verified against ai.google.dev/gemini-api/docs/models and
/pricing). Revisit if Google deprecates this model in turn."""
AI_INSIGHTS_TIMEOUT_SECONDS: float = 30.0
AI_INSIGHTS_CHAT_ENABLED: bool = False
"""Hard-off switch for the chat sub-feature. The chat port/adapter is fully
implemented; only this flag (and the render() guard reading it) keeps it
out of the UI for this spec."""

AI_INSIGHTS_CORE_KNOT_TOP_N: int = 5
AI_INSIGHTS_CORE_KNOT_MIN_CC: int = 11
AI_INSIGHTS_CORE_KNOT_MIN_FAN_IN: int = 5
AI_INSIGHTS_COMMON_COUPLING_TOP_N: int = 3
AI_INSIGHTS_CHAT_TOP_UNITS: int = 15
```

## Extensiones a `state.py`

```python
"ai_insights_result": None,   # InsightsSections | None
"ai_insights_kpis": None,     # dict | None — mirrors context["kpis"]
"ai_insights_error": None,    # str | None — generic, user-facing only
"chat_context": None,         # dict | None
"chat_history": [],           # list[dict] — [{"role": "user"|"model", "text": str}]
```

Todas se resetean junto con el resto de las claves vía
`reset_session_state()` — sin cambios en el mecanismo existente.

## Dependencias nuevas

- `google-genai` — único SDK de proveedor permitido; pinneado a una versión
  exacta (ej. `google-genai==1.28.0`) al ejecutar `uv add`, siguiendo la
  convención del proyecto de nunca usar rangos abiertos.
- No se agrega `pydantic` como dependencia directa — `response_json_schema`
  se pasa como `dict` plano (soportado nativamente por el SDK), y el parseo
  de la respuesta usa `dataclasses` + validación manual (`parse_insights_response`),
  evitando una dependencia nueva que el proyecto no necesitaba hasta ahora.
- La API key (`GEMINI_API_KEY`) se lee vía `st.secrets` en
  `views/ai_insights.py::_load_llm_config()` — nunca hardcodeada, nunca en
  el repo. El valor real lo gestiona el usuario en el panel
  Settings → Secrets de Streamlit Community Cloud.
