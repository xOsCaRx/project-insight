import argparse
import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Literal

from langchain_classic.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from src import config
from src.llm import obtener_modelo_chat
from src.memoria_proyecto import (
    cargar_acuerdos,
    formatear_acuerdos_texto,
    guardar_turno_conversacion,
    obtener_historial_langchain,
    registrar_acuerdo,
    resumir_otras_conversaciones,
    validar_proyecto,
)
from src.metricas import ContadorTokensCallback, guardar_jsonl, medir, resumir_uso
from src.prevencion_prompt_inyection import (
    IntentoDeInyeccionError,
    filtrar_documentos,
    validar_pregunta,
)
from src.prompts import PROMPT_AGENTE, VERSION_PROMPT_AGENTE
from src.rag_indexer import cargar_vectorstore
from src.utilidades import extraer_texto, formatear_contexto, fuentes_unicas


class ArgumentosRegistroAcuerdo(BaseModel):
    """Esquema de validación para guardar un nuevo acuerdo oficial del proyecto."""

    categoria: Literal["equipo", "presupuesto", "alcance", "plazo"] = Field(
        description="Categoría del cambio aprobado: 'equipo', 'presupuesto', 'alcance' o 'plazo'."
    )
    descripcion: str = Field(
        min_length=5,
        description="Resumen claro del cambio o acuerdo confirmado por el líder del proyecto.",
    )


def crear_herramientas_proyecto(
    proyecto_id: str,
    vector_store: Any,
    k: int,
    estado_consulta: dict,
) -> list:
    """
    Crea las herramientas atadas al proyecto_id actual.
    Así garantizamos que el agente nunca pueda leer ni escribir datos de otro proyecto.
    """

    @tool
    def consultar_documentos_proyecto(consulta: str) -> str:
        """
        Busca información en los documentos TXT del proyecto activo (alcance, cronograma,
        equipo inicial, presupuesto base, reporte de estado al mes 2, desviaciones,
        alertas tempranas, riesgos y mitigaciones).
        """
        retriever = vector_store.as_retriever(
            search_type=config.TIPO_BUSQUEDA,
            search_kwargs={"k": k, "filter": {"proyecto_id": proyecto_id}},
        )
        docs = retriever.invoke(consulta)
        docs_seguros, descartados = filtrar_documentos(docs)
        estado_consulta["chunks_descartados"] += len(descartados)

        if not docs_seguros:
            return "No se encontraron fragmentos relevantes en los documentos TXT de este proyecto."

        contexto, citas = formatear_contexto(docs_seguros)
        numeros_previos = len(estado_consulta["citas"])
        for idx, c in enumerate(citas, start=numeros_previos + 1):
            estado_consulta["citas"].append(
                {"numero": idx, "fuente": c["fuente"], "fragmento": c["fragmento"]}
            )

        return f"<contexto>\n{contexto}\n</contexto>"

    @tool
    def consultar_acuerdos_proyecto() -> str:
        """
        Consulta la bitácora de acuerdos y cambios aprobados del proyecto activo
        (modificaciones de equipo, presupuesto, alcance o plazos).
        Usar siempre junto con los documentos para conocer el estado vigente real.
        """
        texto_acuerdos = formatear_acuerdos_texto(proyecto_id)
        return f"<contexto>\nAcuerdos aprobados vigentes:\n{texto_acuerdos}\n</contexto>"

    @tool(args_schema=ArgumentosRegistroAcuerdo)
    def registrar_acuerdo_proyecto(categoria: str, descripcion: str) -> str:
        """
        Registra un nuevo acuerdo o cambio oficial en el proyecto activo.
        IMPORTANTE: Ejecutar SOLO después de haber preguntado al usuario y que este
        haya confirmado explícitamente en el chat que desea guardarlo como acuerdo oficial.
        """
        nuevo = registrar_acuerdo(proyecto_id, categoria=categoria, descripcion=descripcion)
        return (
            f"Acuerdo registrado correctamente en {proyecto_id}: "
            f"[{nuevo['id']}] ({nuevo['categoria']}) {nuevo['descripcion']}"
        )

    return [
        consultar_documentos_proyecto,
        consultar_acuerdos_proyecto,
        registrar_acuerdo_proyecto,
    ]


class ServicioAgenteProyecto:
    def __init__(
        self,
        vector_store: Any,
        modelo: Any,
        k: int = config.K_POR_DEFECTO,
        registrar: bool = True,
    ) -> None:
        self.vector_store = vector_store
        self.modelo = modelo
        self.k = k
        self.registrar = registrar

    def consultar(
        self,
        pregunta: str,
        proyecto_id: str,
        conversacion_id: str = "general",
        k: int | None = None,
    ) -> dict:
        tiempos: dict[str, float] = {}
        k_efectivo = k or self.k
        info_proyecto = validar_proyecto(proyecto_id)

        # Validación de seguridad contra prompt injection
        with medir(tiempos, "seguridad"):
            validar_pregunta(pregunta)

        # Carga de memoria del proyecto (conversación actual + otras del mismo proyecto)
        with medir(tiempos, "memoria"):
            historial_actual = obtener_historial_langchain(proyecto_id, conversacion_id)
            resumen_otras = resumir_otras_conversaciones(proyecto_id, conversacion_id)
            acuerdos_texto = formatear_acuerdos_texto(proyecto_id)
            contexto_proyecto = (
                f"Proyecto activo: {info_proyecto['nombre']} (ID: {proyecto_id})\n"
                f"Conversación actual: {conversacion_id}\n\n"
                f"Resumen de acuerdos aprobados hasta ahora:\n{acuerdos_texto}\n\n"
                f"Contexto de otras conversaciones del mismo proyecto:\n{resumen_otras}"
            )

        # Construción y ejcución del agente con herramientas y cadena LCEL de limpieza
        estado_consulta: dict[str, Any] = {"citas": [], "chunks_descartados": 0}
        contador_tokens = ContadorTokensCallback()

        with medir(tiempos, "agente_y_herramientas"):
            herramientas = crear_herramientas_proyecto(
                proyecto_id=proyecto_id,
                vector_store=self.vector_store,
                k=k_efectivo,
                estado_consulta=estado_consulta,
            )
            agente = create_tool_calling_agent(self.modelo, herramientas, PROMPT_AGENTE)
            ejecutor = AgentExecutor(
                agent=agente,
                tools=herramientas,
                verbose=False,
                return_intermediate_steps=True,
            )
            limpiar_salida = RunnableLambda(
                lambda d: {**d, "output": extraer_texto(d.get("output"))}
            )
            cadena_agente = ejecutor | limpiar_salida

            resultado_agente = cadena_agente.invoke(
                {
                    "entrada": pregunta,
                    "contexto_proyecto": contexto_proyecto,
                    "chat_history": historial_actual,
                },
                config={"callbacks": [contador_tokens]},
            )

        respuesta_final = resultado_agente.get("output", "")
        pasos = resultado_agente.get("intermediate_steps", [])
        herramientas_usadas = [accion.tool for accion, _ in pasos]

        # Guardar el turno en el historial del proyecto
        with medir(tiempos, "persistencia_memoria"):
            guardar_turno_conversacion(
                proyecto_id=proyecto_id,
                conversacion_id=conversacion_id,
                pregunta=pregunta,
                respuesta=respuesta_final,
            )

        uso_meta = contador_tokens.construir_metadata(
            texto_entrada=f"{contexto_proyecto}\n{pregunta}",
            texto_salida=respuesta_final,
        )
        tokens, costo = resumir_uso(uso_meta)
        citas = estado_consulta["citas"]

        salida = {
            "proyecto_id": proyecto_id,
            "conversacion_id": conversacion_id,
            "respuesta": respuesta_final,
            "fuentes": fuentes_unicas(citas),
            "citas": citas,
            "herramientas_usadas": herramientas_usadas,
            "acuerdos_actuales": cargar_acuerdos(proyecto_id),
            "metricas": {
                "tiempo_ms": {etapa: round(seg * 1000, 2) for etapa, seg in tiempos.items()},
                "tiempo_total_ms": round(sum(tiempos.values()) * 1000, 2),
                "tokens": tokens,
                "costo_estimado_usd": costo,
                "k": k_efectivo,
                "chunks_descartados": estado_consulta["chunks_descartados"],
                "version_prompt": VERSION_PROMPT_AGENTE,
            },
        }

        if self.registrar:
            self._guardar_registro(pregunta, salida)

        return salida

    @staticmethod
    def _guardar_registro(pregunta: str, salida: dict) -> None:
        registro = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "modo": "agente",
            "proyecto_id": salida["proyecto_id"],
            "conversacion_id": salida["conversacion_id"],
            "pregunta": pregunta,
            "herramientas_usadas": salida["herramientas_usadas"],
            "fuentes": salida["fuentes"],
            "respuesta": salida["respuesta"],
            **salida["metricas"],
        }
        try:
            guardar_jsonl(registro, "consultas.jsonl")
        except OSError as error:
            print(f"No se pudo escribir en logs/consultas.jsonl: {error}")


@lru_cache(maxsize=1)
def obtener_servicio_agente() -> ServicioAgenteProyecto:
    return ServicioAgenteProyecto(
        vector_store=cargar_vectorstore(),
        modelo=obtener_modelo_chat(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prueba por consola de Project Insight")
    parser.add_argument("pregunta", help="Mensaje o consulta para el agente")
    parser.add_argument("--proyecto", default="proyecto_crm", help="ID del proyecto")
    parser.add_argument("--conversacion", default="consola_1", help="ID de la conversación")

    args = parser.parse_args()
    servicio = obtener_servicio_agente()
    try:
        respuesta = servicio.consultar(
            pregunta=args.pregunta,
            proyecto_id=args.proyecto,
            conversacion_id=args.conversacion,
        )
        print(json.dumps(respuesta, ensure_ascii=False, indent=2))
    except IntentoDeInyeccionError as error:
        print(f"[BLOQUEADO] {error}")
