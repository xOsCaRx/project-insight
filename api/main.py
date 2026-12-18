import logging
from typing import Annotated

from fastapi import Depends, FastAPI

from api import errores
from api.esquemas import Consulta, Respuesta
from src import config
from src.agente_proyecto import ServicioAgenteProyecto, obtener_servicio_agente
from src.memoria_proyecto import (
    cargar_acuerdos,
    listar_conversaciones,
    listar_proyectos,
    obtener_mensajes_conversacion,
    validar_proyecto,
)
from src.rag_cadena import ServicioRAG, obtener_servicio_rag

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Project Insight - API",
    version="1.0.0",
    description="Project Insight API",
)

errores.registrar(app)

@app.get("/salud", tags=["sistema"], summary="Verifica que la API esté operativa")
def salud():
    return {
        "estado": "OK",
        "modelo_chat": config.MODELO_CHAT,
        "modelo_embedding": config.MODELO_EMBEDDINGS,
    }


@app.get("/proyectos", tags=["proyectos"], summary="Lista los proyectos disponibles")
def proyectos():
    return {"proyectos": listar_proyectos()}


@app.get(
    "/proyectos/{proyecto_id}/estado",
    tags=["proyectos"],
    summary="Obtiene acuerdos vigentes y conversaciones de un proyecto",
)
def estado_proyecto(proyecto_id: str):
    info = validar_proyecto(proyecto_id)
    return {
        "proyecto": info,
        "acuerdos": cargar_acuerdos(proyecto_id),
        "conversaciones": listar_conversaciones(proyecto_id),
    }


@app.get(
    "/proyectos/{proyecto_id}/conversaciones/{conversacion_id}",
    tags=["proyectos"],
    summary="Devuelve el historial de mensajes de una conversación del proyecto",
)
def detalle_conversacion(proyecto_id: str, conversacion_id: str):
    validar_proyecto(proyecto_id)
    return {
        "proyecto_id": proyecto_id,
        "conversacion_id": conversacion_id,
        "mensajes": obtener_mensajes_conversacion(proyecto_id, conversacion_id),
    }


def dep_agente() -> ServicioAgenteProyecto:
    return obtener_servicio_agente()


def dep_rag() -> ServicioRAG:
    return obtener_servicio_rag()


@app.post(
    "/consulta",
    tags=["consultas"],
    summary="Envía una pregunta o mensaje al agente del proyecto seleccionado",
    response_model=Respuesta,
)
def consulta(
    datos: Consulta,
    agente: Annotated[ServicioAgenteProyecto, Depends(dep_agente)],
):
    if datos.modo == "rag":
        rag = dep_rag()
        resultado = rag.consultar(datos.pregunta, proyecto_id=datos.proyecto_id, k=datos.k)
        resultado["acuerdos_actuales"] = cargar_acuerdos(datos.proyecto_id)
        return resultado

    return agente.consultar(
        pregunta=datos.pregunta,
        proyecto_id=datos.proyecto_id,
        conversacion_id=datos.conversacion_id,
        k=datos.k,
    )
