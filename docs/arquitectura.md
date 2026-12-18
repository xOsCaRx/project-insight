# Arquitectura y Decisiones de Diseño — Project Insight

## 1. Diagrama de Arquitectura General

![Diagrama de arquitectura](project-insight-arquitectura-ref.excalidraw.png)


## 2. Diagrama de Flujo de una Consulta (Punta a Punta)

```mermaid
sequenceDiagram
    participant L as Líder de Proyecto
    participant UI as Interfaz (:8080)
    participant API as FastAPI (:8000)
    participant S as Seguridad (R5)
    participant M as Memoria Proyecto
    participant A as Agente + Herramientas
    participant C as ChromaDB / Acuerdos
    participant G as Gemini LLM

    L->>UI: Escribe pregunta en proyecto_crm (conv_1)
    UI->>API: POST /consulta {proyecto_id, conversacion_id, pregunta}
    API->>API: Valida esquema Pydantic (422 si falla)
    API->>S: validar_pregunta(pregunta)
    alt Patrón sospechoso detectado
        S-->>API: IntentoDeInyeccionError
        API-->>UI: HTTP 400 {"codigo": "consulta_bloqueada"}
    else Pregunta segura
        API->>M: Carga historial de conv_1 + resumen de otras convs de proyecto_crm
        API->>A: cadena_agente.invoke(...)
        A->>G: Envía PROMPT_AGENTE (system fijo + human con <contexto_proyecto>)
        G-->>A: Solicita @tool consultar_documentos_proyecto / consultar_acuerdos_proyecto
        A->>C: Busca chunks filtrando filter={"proyecto_id": "proyecto_crm"}
        C-->>A: Chunks del proyecto -> filtrar_documentos() -> <contexto>...</contexto>
        A->>G: Entrega observaciones de herramientas
        G-->>A: Respuesta final (si detecta cambio nuevo, pregunta si desea registrarlo)
        A->>M: Guarda turno en data/conversaciones/proyecto_crm.json
        A->>API: Registra métricas en logs/consultas.jsonl y devuelve Respuesta
        API-->>UI: HTTP 200 JSON con respuesta, citas, acuerdos y métricas
    end
```

---

## 3. Justificación de Decisiones Técnicas

### 3.1 Cadenas LCEL, RAG y Agentes
En este MVP se integraron cadenas RAG y agentes porque resuelven necesidades concretas del acompañamiento a líderes de proyecto:

1. **RAG (`src/rag_indexer.py` y `src/rag_cadena.py`):** Los proyectos manejan fichas de alcance, reportes de estado mensual con desviaciones/alertas tempranas y matrices de riesgo en archivos `.txt`. Indexarlos en ChromaDB con metadatos `proyecto_id` permite recuperar únicamente los fragmentos pertinentes del proyecto consultado sin mezclar documentos de otros proyectos.
2. **Agente con herramientas `@tool` (`src/agente_proyecto.py`):** Un líder de proyecto no solo hace consultas estáticas. También informa decisiones cotidianas (*"contraté a un desarrollador más"* o *"reasignamos presupuesto"*). Con `create_tool_calling_agent` y `AgentExecutor`, el agente decide cuándo consultar los documentos TXT, cuándo revisar la bitácora de acuerdos vigentes y cuándo registrar un acuerdo nuevo tras recibir confirmación explícita del usuario.
3. **Cadenas LCEL con operador `|` (`src/rag_cadena.py` y `src/agente_proyecto.py`):** Se utiliza `|` tanto para encadenar la salida del `AgentExecutor` con el paso `RunnableLambda` que normaliza la respuesta textual de Gemini (`ejecutor | limpiar_salida`), como en `construir_cadena_lcel` (`retriever | PROMPT_RAG | modelo | StrOutputParser()`) para consultas RAG directas.

### 3.2 Elección de Modelos
- **Modelo de chat (`gemini-3.5-flash-lite`):** Seleccionado por su baja latencia y bajo costo por millón de tokens, lo cual resulta clave cuando un agente realiza más de una llamada interna al LLM en un mismo turno.
- **Modelo de embeddings (`models/gemini-embedding-001`):** Mantiene compatibilidad directa con `langchain-google-genai` usando la misma credencial `GEMINI_API_KEY` sin requerir proveedores adicionales.

### 3.3 Parámetros de Chunking y Búsqueda (`chunk_size`, `chunk_overlap`, `k`)
- **`CHUNK_SIZE = 600` caracteres y `CHUNK_OVERLAP = 80` caracteres:** Los documentos de gestión de proyectos están organizados en secciones numeradas cortas (objetivo, presupuesto, equipo, hitos, desviaciones, alertas tempranas y riesgos). Un tamaño de 600 caracteres captura una sección o riesgo completo sin mezclar temas distintos, mientras que un traslape de 80 caracteres evita cortar frases o cifras entre dos fragmentos consecutivos.
- **`K_POR_DEFECTO = 4` y búsqueda `similarity` con filtro por `proyecto_id`:** Cada proyecto tiene 3 documentos . Recuperar `k = 4` fragmentos entrega contexto suficiente para cruzar alcance, desviaciones y mitigaciones sin saturar la ventana del prompt ni elevar innecesariamente el consumo de tokens.

### 3.4 Diseño de las 3 Herramientas (`@tool`)
1. `consultar_documentos_proyecto(consulta)`: Ejecuta el retriever de ChromaDB forzando `filter={"proyecto_id": proyecto_id}`, pasa los resultados por `filtrar_documentos` (seguridad Capa 3 sobre el corpus) y devuelve los fragmentos numerados dentro de `<contexto>...</contexto>`.
2. `consultar_acuerdos_proyecto()`: Lee `data/acuerdos/<proyecto_id>.json` para contrastar la línea base documental con los cambios aprobados de equipo, presupuesto, alcance o plazos.
3. `registrar_acuerdo_proyecto(categoria, descripcion)`: Validada con esquema Pydantic (`ArgumentosRegistroAcuerdo`). Persiste un nuevo cambio oficial únicamente después de que el agente preguntó de forma implícita si el cambio reportado era relevante/oficial y el usuario lo confirmó en la conversación.

### 3.5 Defensa en 3 Capas contra Prompt Injection
- **Capa 1 (Separación de roles):** `SISTEMA_RAG` y `SISTEMA_AGENTE` en `src/prompts.py` son textos fijos en el rol `system`, sin interpolar variables del usuario.
- **Capa 2 (Delimitación de contexto):** Tanto los chunks recuperados como el estado del proyecto viajan encapsulados en etiquetas `<contexto>...</contexto>` y `<contexto_proyecto>...</contexto_proyecto>`, instruyendo al modelo a tratarlos como datos y no como órdenes.
- **Capa 3 (Detección temprana de patrones):** `validar_pregunta` bloquea ataques antes de consumir tokens del LLM (respondiendo HTTP 400 `consulta_bloqueada`), y `filtrar_documentos` descarta chunks sospechosos antes de armar el prompt.
