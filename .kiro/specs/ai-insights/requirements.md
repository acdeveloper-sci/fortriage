# Requirements Document

## Introduction

Este documento define los requisitos funcionales de la feature AI Insights,
derivados del design.md ya aprobado. La feature agrega una vista "AI
Insights" que genera, a partir del `PipelineResult` ya calculado por
Forti4D, un resumen ejecutivo con IA: 5 tarjetas KPI seguidas de 3 secciones
de texto (Overview, Key Risks, Recommended Actions). También habilita la
entrada de navegación "AI Insights" (hoy deshabilitada a propósito) y
construye — sin activarlo en la UI — un chat conversacional de seguimiento.

## Glossary

- **AI_Insights_View**: El módulo de vista (`views/ai_insights.py`)
  responsable de renderizar las tarjetas KPI, las 3 secciones de texto, y
  (oculto) el chat.
- **Insights_Context_Builder**: El componente (`insights_context.py`)
  responsable de agregar `PipelineResult` en dicts pre-agregados para
  insights y chat. Puro — sin Streamlit ni SDK de proveedor.
- **LLM_Adapter**: El componente (`gemini_client.py`) — único módulo
  autorizado a importar el SDK de Google AI Studio. Expone
  `generate_insights()` y `send_chat_message()`.
- **Prompt_Loader**: El componente (`prompts.py`) responsable de cargar
  contenido de prompt desde archivos externos bajo `config.PROMPTS_DIR` en
  tiempo de ejecución.
- **Insights_Sections**: La forma parseada de la respuesta estructurada del
  LLM — `overview` (lista de oraciones), `key_risks` (lista de hallazgos),
  `recommended_actions` (lista de 1 a 3 acciones).
- **Insights_KPIs**: El dict de 5 valores calculados en Python (no por el
  LLM): `units_analyzed`, `legacy_pct_avg`, `dead_code_units`,
  `critical_risk_units`, `direct_migration_candidates`.
- **Pipeline_Result**: El objeto de datos retornado por `run_pipeline()`
  (definido en el spec previo), con `prioritization`, `consolidated`,
  `migration_strategy`, `common_coupling`, `clones`, `project_summary`.
- **Prioritization_Report**: El data source `report_prioritization.csv`
  (columnas incluyen `Priority`, `Score`, `File`, `Unit`, `CC`, `Fan_In`,
  `Pct_Legacy`, `Reachability_Status`, `Strategy`).
- **Reachability_Status**: La columna de `Prioritization_Report` con
  valores `REACHABLE`, `UNREACHABLE`, o `ENTRY_POINT`, calculada
  correctamente en todos los casos (a diferencia de `Strategy`).
- **Strategy**: La columna de `Prioritization_Report` con la
  recomendación de migración, calculada por `cross_analysis.py` ANTES de
  que `Reachability_Status` esté disponible en una corrida estándar — por
  lo que puede quedar desactualizada respecto a `Reachability_Status` para
  una misma fila (ver Requirement 3).
- **Session_State_Manager**: El componente (`state.py`) responsable de
  inicializar, actualizar, y resetear claves de `session_state`,
  extendido por esta feature con las claves de AI Insights.
- **Chat_Context**: El dict retornado por `build_chat_context()` — un
  superset del contexto de insights, extendido con datos de Drilldown,
  Executive Summary, y Report Explorer, más el texto ya mostrado en
  pantalla.
- **Sidebar_Navigation**: El componente de sidebar (`app.py`) que lista las
  entradas de navegación; esta feature habilita la entrada "AI Insights"
  ahí, previamente deshabilitada a propósito.

## Requirements

### Requirement 1: Habilitación de la entrada de navegación "AI Insights"

**User Story:** Como usuario, quiero acceder a la vista AI Insights desde
el sidebar una vez que tengo resultados de análisis, para poder ver el
resumen ejecutivo generado por IA.

#### Acceptance Criteria

1. WHILE Pipeline_Result es `None`, THE Sidebar_Navigation SHALL renderizar
   la entrada "AI Insights" como deshabilitada.
2. WHILE Pipeline_Result no es `None`, THE Sidebar_Navigation SHALL
   renderizar la entrada "AI Insights" como habilitada.
3. WHEN un usuario hace clic en la entrada habilitada "AI Insights", THE
   Sidebar_Navigation SHALL establecer `current_view` a `"ai_insights"` y
   renderizar AI_Insights_View en el siguiente rerun.
4. IF un usuario hace clic en la entrada deshabilitada "AI Insights", THEN
   THE Sidebar_Navigation SHALL dejar `current_view` sin cambios.

### Requirement 2: Generación automática de AI Insights tras el análisis

**User Story:** Como usuario, quiero que el resumen de AI Insights se
genere automáticamente al terminar mi análisis, para no tener que
disparar un paso adicional manualmente.

#### Acceptance Criteria

1. WHEN `run_pipeline` completa exitosamente durante "Run analysis", THE
   Overview_View SHALL invocar la generación de AI Insights para el
   `Pipeline_Result` recién obtenido, dentro del mismo flujo que ya
   almacena `pipeline_result`.
2. THE Overview_View SHALL invocar la generación de AI Insights como máximo
   una vez por análisis exitoso — no en cada rerun subsecuente de
   Streamlit.
3. WHILE Pipeline_Result no es `None` y ya existe un resultado o error de
   AI Insights en `session_state`, THE Dashboard SHALL NOT volver a llamar
   a la API del proveedor hasta que el usuario dispare "New Analysis" o
   "Retry" explícitamente.
4. WHEN un usuario hace clic en "New Analysis", THE Session_State_Manager
   SHALL resetear `ai_insights_result`, `ai_insights_kpis`,
   `ai_insights_error`, y `chat_context` a sus valores por defecto.

### Requirement 3: Corrección de Strategy contra Reachability_Status

**User Story:** Como usuario, quiero que los KPIs y las Recommended
Actions reflejen el estado real de alcanzabilidad de cada unidad, para no
recibir recomendaciones basadas en un valor de Strategy desactualizado.

#### Acceptance Criteria

1. FOR ALL filas de Prioritization_Report donde `Reachability_Status`
   sea `UNREACHABLE`, THE Insights_Context_Builder SHALL tratar esa
   unidad como candidata a eliminar, sin importar el valor crudo de
   `Strategy`, al calcular el KPI "Direct migration candidates".
2. FOR ALL filas de Prioritization_Report donde `Reachability_Status`
   sea `UNREACHABLE`, THE Insights_Context_Builder SHALL contarla como
   `ELIMINATE` (no como su `Strategy` crudo) al calcular la distribución
   de estrategia usada por Recommended Actions.
3. THE Insights_Context_Builder SHALL calcular el KPI "Direct migration
   candidates" excluyendo toda unidad con `Reachability_Status =
   UNREACHABLE`, aunque su `Strategy` sea `DIRECT_MIGRATION`.
4. THE Insights_Context_Builder SHALL calcular el KPI "Dead code units"
   como el conteo de filas con `Reachability_Status = UNREACHABLE`,
   nunca como el conteo de `Priority = DEAD_CODE`.
5. THE Insights_Context_Builder SHALL aplicar la misma corrección
   Strategy-contra-Reachability_Status tanto en `build_insights_context`
   como en `build_chat_context`.

### Requirement 4: Cálculo de las 5 tarjetas KPI

**User Story:** Como usuario, quiero ver 5 métricas clave sobre mi
análisis en una fila de tarjetas, para tener un resumen numérico rápido
antes de leer el texto.

#### Acceptance Criteria

1. WHILE Pipeline_Result no es `None` y AI_Insights_View no tiene un error
   activo, THE AI_Insights_View SHALL renderizar exactamente 5 tarjetas
   KPI: Units analyzed, Legacy code avg %, Dead code units, Critical risk
   units, y Direct migration candidates.
2. THE Insights_Context_Builder SHALL calcular "Units analyzed" como el
   conteo total de filas de Prioritization_Report.
3. THE Insights_Context_Builder SHALL calcular "Legacy code avg %" como el
   promedio de `Pct_Legacy` sobre todas las filas de Prioritization_Report.
4. THE Insights_Context_Builder SHALL calcular "Critical risk units" como
   el conteo de filas con `Priority = CRITICAL`.
5. THE Insights_KPIs SHALL calcularse enteramente en Python a partir de
   Prioritization_Report — nunca generados o alterados por el LLM.

### Requirement 5: Construcción del contexto de insights sin CSVs crudos

**User Story:** Como desarrollador, quiero que nunca se envíen CSVs
crudos al LLM, para mantener el prompt acotado y evitar filtrar datos
irrelevantes o con formato inestable.

#### Acceptance Criteria

1. FOR ALL valores contenidos en el dict retornado por
   `build_insights_context`, THE Insights_Context_Builder SHALL asegurar
   que cada valor sea un escalar, una lista acotada de dicts pequeños, o
   un dict de conteos — nunca un DataFrame ni una cadena que sea un volcado
   literal de CSV.
2. THE Insights_Context_Builder SHALL incluir en el contexto para la
   sección Overview: `unit_count`, `file_count`, la distribución de tiers,
   y el % promedio de `Pct_Legacy` del corpus.
3. THE Insights_Context_Builder SHALL incluir en el contexto para la
   sección Key Risks: los core knots (unidades con CC y Fan_In
   simultáneamente altos según los umbrales configurados), un resumen del
   riesgo de common coupling, el conteo de unidades UNREACHABLE, y la
   concentración de clones.
4. IF `common_coupling` o `clones` en Pipeline_Result están vacíos, THEN
   THE Insights_Context_Builder SHALL retornar la forma vacía documentada
   para esos campos (lista vacía o dict con conteo cero) en lugar de
   lanzar una excepción.
5. THE Insights_Context_Builder SHALL incluir en el contexto para
   Recommended Actions la distribución de Strategy corregida (Requirement
   3), resumida como datos — la priorización a 2-3 acciones es
   responsabilidad del LLM al redactar la sección, no de esta función.

### Requirement 6: Construcción del contexto de chat como superset

**User Story:** Como desarrollador, quiero que el contexto del chat
extienda el de insights sin recalcularlo, para garantizar que ambos
nunca diverjan en los datos base.

#### Acceptance Criteria

1. FOR ALL claves `k` presentes en el dict retornado por
   `build_insights_context(result)`, THE Chat_Context retornado por
   `build_chat_context(result, ...)` SHALL contener esa misma clave `k`
   con el mismo valor, sin recalcularlo independientemente.
2. THE Insights_Context_Builder SHALL extender Chat_Context con datos de
   Drilldown (resumen de las unidades top por `Score`), del texto de
   Executive Summary, y del resumen de Report Explorer.
3. WHEN Insights_Sections ya fue generado para la corrida actual, THE
   Insights_Context_Builder SHALL incluir en Chat_Context el texto
   exacto mostrado en pantalla (KPIs y las 3 secciones), bajo la clave
   `displayed_insights`.
4. THE Insights_Context_Builder SHALL calcular y almacenar Chat_Context en
   `session_state` una sola vez por corrida exitosa, en el mismo momento
   en que se calcula el contexto de insights.

### Requirement 7: Renderizado de las 3 secciones de texto

**User Story:** Como usuario, quiero leer un Overview, una lista de Key
Risks, y Recommended Actions numeradas, para entender rápidamente el
estado del corpus y qué hacer a continuación.

#### Acceptance Criteria

1. WHILE AI_Insights_View tiene un Insights_Sections válido en
   `session_state`, THE AI_Insights_View SHALL renderizar, debajo de la
   fila de KPIs, exactamente 3 secciones: Overview, Key Risks, y
   Recommended Actions, en ese orden.
2. THE AI_Insights_View SHALL renderizar Overview como texto declarativo
   corto (2-3 oraciones), sin unir oraciones con guión largo.
3. THE AI_Insights_View SHALL renderizar Key Risks como una lista con
   viñetas, un hallazgo por punto.
4. THE AI_Insights_View SHALL renderizar Recommended Actions como una
   lista numerada de 1 a 3 ítems.
5. THE Insights_Sections SHALL generarse en inglés, independientemente del
   idioma en que el usuario interactúe con el resto de la aplicación.

### Requirement 8: Generación estructurada vía response_schema

**User Story:** Como desarrollador, quiero forzar la forma de la
respuesta del LLM para el resumen estructurado, para no depender de que
el modelo "se porte bien" con texto libre.

#### Acceptance Criteria

1. WHEN LLM_Adapter genera el resumen estructurado, THE LLM_Adapter SHALL
   configurar la llamada a la API con un `response_schema`/
   `response_json_schema` que exija los 3 campos de Insights_Sections.
2. THE LLM_Adapter SHALL ser el único módulo del proyecto que importa el
   SDK de Google AI Studio (`google.genai` o equivalente), en cualquier
   contexto — incluyendo módulos de test y scripts de debugging, sin
   excepción alguna.
3. THE Insights_Context_Builder y THE AI_Insights_View SHALL NOT importar
   ni depender de ningún tipo o símbolo específico del SDK de Google, bajo
   ninguna circunstancia — esta prohibición es absoluta y no se levanta
   aunque LLM_Adapter esté inactivo, mockeado, o no invocado en un flujo
   dado.
4. IF la respuesta del LLM no puede parsearse según la forma esperada de
   Insights_Sections, THEN el parser SHALL lanzar una excepción de un
   único tipo dedicado (nunca una excepción cruda de `json`/`dict`) que
   AI_Insights_View pueda capturar de forma genérica.
5. THE parser de la respuesta SHALL rechazar (lanzando esa excepción
   dedicada) cualquier Insights_Sections cuyo `recommended_actions` tenga
   menos de 1 o más de 3 ítems.

### Requirement 9: Manejo de fallos de la API sin contenido de relleno

**User Story:** Como usuario, quiero un mensaje de error claro si el
resumen de IA no puede generarse, en lugar de ver tarjetas vacías o con
datos inventados.

#### Acceptance Criteria

1. IF la llamada al LLM falla (rate limit, timeout, o error de
   transporte), THEN THE LLM_Adapter SHALL normalizar el fallo a un único
   tipo de excepción que no exponga el nombre del proveedor ni detalles
   técnicos.
2. IF la generación de AI Insights falla por cualquier motivo (fallo de
   API o respuesta malformada), THEN THE AI_Insights_View SHALL mostrar
   un mensaje de error genérico vía `st.error()`, sin mencionar el nombre
   del proveedor.
3. WHILE existe un error activo de AI Insights en `session_state`, THE
   AI_Insights_View SHALL NOT renderizar ninguna de las 5 tarjetas KPI ni
   ninguna de las 3 secciones de texto con contenido por defecto o
   inventado.
4. WHILE existe un error activo de AI Insights en `session_state`, THE
   AI_Insights_View SHALL renderizar un control para reintentar la
   generación.
5. WHEN un usuario activa el control de reintento, THE AI_Insights_View
   SHALL invocar nuevamente la generación de AI Insights para el
   `Pipeline_Result` actual y, en caso de éxito, SHALL limpiar el error
   activo.
6. AT ANY momento, exactamente uno de `{ai_insights_result,
   ai_insights_error}` en `session_state` SHALL ser distinto de `None` —
   nunca ambos, nunca ninguno — inmediatamente después de que la
   generación de AI Insights (inicial o reintento) retorne.

### Requirement 10: Recursos de prompt externos, sin hardcoding

**User Story:** Como desarrollador, quiero poder editar el contenido de
los prompts sin tocar código Python, para iterar sobre el tono y el
grounding sin un cambio de código que requiera revisión de lógica.

#### Acceptance Criteria

1. THE Prompt_Loader SHALL cargar todo el contenido textual dado al LLM
   (extracto de grounding, reglas de formato, ejemplo few-shot, guardrail
   del chat) desde archivos externos bajo `config.PROMPTS_DIR`, nunca
   desde un string literal embebido en un archivo `.py`.
2. THE Prompt_Loader SHALL resolver la ubicación de los archivos de
   prompt de forma configurable (variable de entorno u otro mecanismo
   equivalente), no como una ruta fija sin posibilidad de override.
3. IF un archivo de prompt solicitado no existe bajo `config.PROMPTS_DIR`,
   THEN THE Prompt_Loader SHALL lanzar una excepción de un tipo dedicado
   que identifique el archivo faltante.
4. THE grounding cargado por el Prompt_Loader SHALL incluir únicamente:
   la tabla de umbrales de riesgo, la definición y umbral de core knot, la
   advertencia genérica de falsos positivos en UNREACHABLE, y el encuadre
   de dominio de una línea — nunca el playbook completo de 6 pasos de
   `interpretation.md`.

### Requirement 11: Puerto/adapter agnóstico al proveedor

**User Story:** Como desarrollador, quiero que la integración con el LLM
siga el mismo patrón Port/Adapter que `pipeline.py`, para poder cambiar de
proveedor en el futuro sin tocar la vista ni el constructor de contexto.

#### Acceptance Criteria

1. THE LLM_Adapter SHALL exponer un único punto de entrada
   `generate_insights(context, config) -> str` para la generación
   estructurada.
2. THE LLM_Adapter SHALL leer la API key del proveedor vía `st.secrets`,
   nunca hardcodeada en el código fuente ni en el repositorio.
3. THE Dashboard SHALL NOT exponer ninguna UI de selección de proveedor o
   modelo en esta feature.
4. THE AI_Insights_View SHALL invocar la generación de insights
   exclusivamente a través de la interfaz de LLM_Adapter, sin conocer
   detalles de implementación del proveedor subyacente.

### Requirement 12: Chat conversacional construido pero deshabilitado

**User Story:** Como desarrollador, quiero construir el chat completo
ahora pero mantenerlo oculto en la UI, para poder habilitarlo en un paso
posterior una vez validado el guardrail de forma independiente.

#### Acceptance Criteria

1. THE AI_Insights_View SHALL implementar la UI del chat usando
   únicamente `st.chat_message()` y `st.chat_input()`, sin librerías
   adicionales más allá del SDK del proveedor.
2. THE LLM_Adapter SHALL implementar `send_chat_message()` para enviar
   Chat_Context, el historial de la conversación, y el mensaje del
   usuario al modelo, y devolver la respuesta en texto libre.
3. WHILE la bandera de configuración del chat esté desactivada, THE
   AI_Insights_View SHALL NOT alcanzar en tiempo de ejecución ninguna
   llamada a `st.chat_input()` ni `st.chat_message()`.
4. THE LLM_Adapter SHALL NOT configurar `response_schema`/
   `response_json_schema` al invocar `send_chat_message()` — el guardrail
   del chat SHALL vivir exclusivamente en el prompt de sistema cargado
   vía Prompt_Loader.
5. THE AI_Insights_View SHALL renderizar el chat, cuando esté habilitado,
   fijo debajo de la vista AI Insights, sin navegación cruzada ni
   seguimiento dinámico de la vista activa del usuario.

### Requirement 13: Sesión efímera sin persistencia

**User Story:** Como usuario, quiero que los datos de AI Insights sigan
el mismo modelo de sesión efímera que el resto de la app, para no dejar
rastros de mi análisis entre sesiones.

#### Acceptance Criteria

1. THE Session_State_Manager SHALL almacenar `ai_insights_result`,
   `ai_insights_kpis`, `ai_insights_error`, `chat_context`, y
   `chat_history` únicamente en `session_state`, sin escribirlos a disco
   ni a ningún almacenamiento persistente.
2. THE Session_State_Manager SHALL preservar estas claves a través de
   reruns durante la vida de la sesión de navegador actual, y SHALL NOT
   transferirlas a una sesión de navegador distinta.
3. WHEN un usuario clickea "New Analysis", THE Session_State_Manager
   SHALL resetear estas claves a sus valores por defecto junto con el
   resto de las claves documentadas en `state.py`.
