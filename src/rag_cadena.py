import argparse
import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import Runnable, RunnableLambda, RunnablePassthrough

from src import config
from src.llm import obtener_modelo_chat
from src.memoria_proyecto import validar_proyecto
from src.metricas import guardar_jsonl, medir, resumir_uso
from src.prevencion_prompt_inyection import (
    IntentoDeInyeccionError,
    filtrar_documentos,
    validar_pregunta,
)
from src.prompts import PROMPT_RAG, SIN_INFORMACION, VERSION_PROMPT_RAG
from src.rag_indexer import cargar_vectorstore
from src.utilidades import extraer_texto, formatear_contexto, fuentes_unicas


class ServicioRAG:
    def __init__(
        self,
        vector_store: Any,
        modelo: Any,
        k: int = config.K_POR_DEFECTO,
        tipo_busqueda: str = config.TIPO_BUSQUEDA,
        registrar: bool = True,
    ) -> None:
        self.vector_store = vector_store
        self.modelo = modelo
        self.k = k
        self.tipo_busqueda = tipo_busqueda
        self.registrar = registrar

    def consultar(self, pregunta: str, proyecto_id: str, k: int | None = None) -> dict:
        tiempos: dict[str, float] = {}
        k_efectivo = k or self.k
        validar_proyecto(proyecto_id)

        # Seguridad
        with medir(tiempos, "seguridad"):
            validar_pregunta(pregunta)

        # Búsqueda vectorial filtrada por proyecto_id
        with medir(tiempos, "busqueda"):
            retriever = self.vector_store.as_retriever(
                search_type=self.tipo_busqueda,
                search_kwargs={"k": k_efectivo, "filter": {"proyecto_id": proyecto_id}},
            )
            documentos = retriever.invoke(pregunta)

        # Filtrado de chunks y armado del prompt
        with medir(tiempos, "armado_prompt"):
            documentos, descartados = filtrar_documentos(documentos)
            contexto, citas = formatear_contexto(documentos)
            mensajes = PROMPT_RAG.invoke({"contexto": contexto, "pregunta": pregunta})

        # Llamada al LLM solo si hubo documentos seguros
        mensaje_ia = None
        with medir(tiempos, "generacion"):
            if documentos:
                mensaje_ia = self.modelo.invoke(mensajes)

        respuesta = extraer_texto(mensaje_ia.content) if mensaje_ia else SIN_INFORMACION
        tokens, costo = resumir_uso(getattr(mensaje_ia, "usage_metadata", None))

        resultado = {
            "proyecto_id": proyecto_id,
            "conversacion_id": "rag_directo",
            "respuesta": respuesta,
            "fuentes": fuentes_unicas(citas),
            "citas": citas,
            "herramientas_usadas": ["retriever_rag"],
            "metricas": {
                "tiempo_ms": {etapa: round(seg * 1000, 2) for etapa, seg in tiempos.items()},
                "tiempo_total_ms": round(sum(tiempos.values()) * 1000, 2),
                "tokens": tokens,
                "costo_estimado_usd": costo,
                "k": k_efectivo,
                "chunks_descartados": len(descartados),
                "version_prompt": VERSION_PROMPT_RAG,
            },
        }

        if self.registrar:
            self._guardar_registro(pregunta, resultado)
        return resultado

    @staticmethod
    def _guardar_registro(pregunta: str, resultado: dict) -> None:
        registro = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "modo": "rag",
            "proyecto_id": resultado["proyecto_id"],
            "conversacion_id": resultado["conversacion_id"],
            "pregunta": pregunta,
            "respuesta": resultado["respuesta"],
            "fuentes": resultado["fuentes"],
            **resultado["metricas"],
        }
        try:
            guardar_jsonl(registro, "consultas.jsonl")
        except OSError as error:
            print(f"No se pudo guardar el registro RAG: {error}")


@lru_cache(maxsize=1)
def obtener_servicio_rag() -> ServicioRAG:
    return ServicioRAG(vector_store=cargar_vectorstore(), modelo=obtener_modelo_chat())


def construir_cadena_lcel(retriever: Runnable, modelo: Any) -> Runnable:
    """Construye la cadena RAG encadenando pasos con el operador | (LCEL)."""
    solo_contexto = RunnableLambda(lambda docs: formatear_contexto(docs)[0])
    return (
        {"contexto": retriever | solo_contexto, "pregunta": RunnablePassthrough()}
        | PROMPT_RAG
        | modelo
        | StrOutputParser()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Consulta directa al RAG de un proyecto")
    parser.add_argument("pregunta", help="Pregunta entre comillas")
    parser.add_argument("--proyecto", default="proyecto_crm", help="ID del proyecto a consultar")
    parser.add_argument("--lcel", action="store_true", help="Ejecuta usando la cadena LCEL")

    args = parser.parse_args()
    servicio = obtener_servicio_rag()

    if args.lcel:
        validar_pregunta(args.pregunta)
        retriever = servicio.vector_store.as_retriever(
            search_kwargs={"k": config.K_POR_DEFECTO, "filter": {"proyecto_id": args.proyecto}}
        )
        cadena = construir_cadena_lcel(retriever, servicio.modelo)
        print(cadena.invoke(args.pregunta))
    else:
        try:
            res = servicio.consultar(args.pregunta, proyecto_id=args.proyecto)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except IntentoDeInyeccionError as error:
            print(f"[BLOQUEADO] {error}")
