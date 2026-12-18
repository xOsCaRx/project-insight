"""
memoria_proyecto.py — Gestión aislada por proyecto de acuerdos aprobados y conversaciones.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage

from src import config


class ProyectoNoEncontradoError(ValueError):
    """Se lanza cuando se consulta un proyecto_id que no existe."""


PROYECTOS_CATALOGO: dict[str, dict[str, str]] = {
    "proyecto_crm": {
        "id": "proyecto_crm",
        "nombre": "Migración CRM Comercial (RetailSur)",
        "descripcion": "Migración de 45.000 clientes y flujo de pedidos a CRM Cloud integrado con SAP (2 meses de operación).",
    },
    "proyecto_app_movil": {
        "id": "proyecto_app_movil",
        "nombre": "App Móvil de Autogestión (FinanPlus)",
        "descripcion": "App iOS/Android en React Native con pasarela 3DS y autenticación biométrica (2 meses de operación).",
    },
    "proyecto_data_bi": {
        "id": "proyecto_data_bi",
        "nombre": "Plataforma de Analítica Gerencial (LogiAndes)",
        "descripcion": "Data Warehouse cloud y 6 tableros ejecutivos de operaciones y finanzas (2 meses de operación).",
    },
}


def listar_proyectos() -> list[dict[str, str]]:
    return list(PROYECTOS_CATALOGO.values())


def validar_proyecto(proyecto_id: str) -> dict[str, str]:
    if proyecto_id not in PROYECTOS_CATALOGO:
        disponibles = ", ".join(PROYECTOS_CATALOGO.keys())
        raise ProyectoNoEncontradoError(
            f"El proyecto '{proyecto_id}' no existe. Proyectos disponibles: {disponibles}"
        )
    return PROYECTOS_CATALOGO[proyecto_id]


def _ruta_acuerdos(proyecto_id: str) -> Path:
    validar_proyecto(proyecto_id)
    config.CARPETA_ACUERDOS.mkdir(parents=True, exist_ok=True)
    return config.CARPETA_ACUERDOS / f"{proyecto_id}.json"


def _ruta_conversaciones(proyecto_id: str) -> Path:
    validar_proyecto(proyecto_id)
    config.CARPETA_CONVERSACIONES.mkdir(parents=True, exist_ok=True)
    return config.CARPETA_CONVERSACIONES / f"{proyecto_id}.json"


def cargar_acuerdos(proyecto_id: str) -> list[dict]:
    ruta = _ruta_acuerdos(proyecto_id)
    if not ruta.exists():
        return []
    with open(ruta, "r", encoding="utf-8") as archivo:
        return json.load(archivo)


def registrar_acuerdo(proyecto_id: str, categoria: str, descripcion: str) -> dict:
    acuerdos = cargar_acuerdos(proyecto_id)
    nuevo_numero = len(acuerdos) + 1
    nuevo = {
        "id": f"AC-{nuevo_numero:02d}",
        "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "categoria": categoria.strip().lower(),
        "descripcion": descripcion.strip(),
    }
    acuerdos.append(nuevo)
    ruta = _ruta_acuerdos(proyecto_id)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(acuerdos, archivo, ensure_ascii=False, indent=2)
    return nuevo


def formatear_acuerdos_texto(proyecto_id: str) -> str:
    acuerdos = cargar_acuerdos(proyecto_id)
    if not acuerdos:
        return "No hay acuerdos ni cambios adicionales registrados para este proyecto."
    lineas = []
    for ac in acuerdos:
        lineas.append(
            f"- [{ac['id']}] ({ac['fecha']} | {ac['categoria'].upper()}): {ac['descripcion']}"
        )
    return "\n".join(lineas)


def cargar_conversaciones_proyecto(proyecto_id: str) -> dict:
    ruta = _ruta_conversaciones(proyecto_id)
    if not ruta.exists():
        return {}
    with open(ruta, "r", encoding="utf-8") as archivo:
        return json.load(archivo)


def listar_conversaciones(proyecto_id: str) -> list[dict]:
    conversaciones = cargar_conversaciones_proyecto(proyecto_id)
    salida = []
    for conv_id, datos in conversaciones.items():
        salida.append(
            {
                "conversacion_id": conv_id,
                "titulo": datos.get("titulo", conv_id),
                "actualizado": datos.get("actualizado", ""),
                "cantidad_mensajes": len(datos.get("mensajes", [])),
            }
        )
    return salida


def obtener_mensajes_conversacion(proyecto_id: str, conversacion_id: str) -> list[dict]:
    conversaciones = cargar_conversaciones_proyecto(proyecto_id)
    datos = conversaciones.get(conversacion_id, {})
    return datos.get("mensajes", [])


def obtener_historial_langchain(proyecto_id: str, conversacion_id: str) -> list:
    mensajes_raw = obtener_mensajes_conversacion(proyecto_id, conversacion_id)
    historial = []
    for msg in mensajes_raw:
        if msg.get("rol") == "human":
            historial.append(HumanMessage(content=msg.get("contenido", "")))
        elif msg.get("rol") == "ai":
            historial.append(AIMessage(content=msg.get("contenido", "")))
    return historial


def guardar_turno_conversacion(
    proyecto_id: str,
    conversacion_id: str,
    pregunta: str,
    respuesta: str,
) -> None:
    conversaciones = cargar_conversaciones_proyecto(proyecto_id)
    ahora = datetime.now(timezone.utc).isoformat()

    if conversacion_id not in conversaciones:
        titulo_corto = pregunta.strip()[:45]
        if len(pregunta.strip()) > 45:
            titulo_corto += "..."
        conversaciones[conversacion_id] = {
            "titulo": titulo_corto or conversacion_id,
            "actualizado": ahora,
            "mensajes": [],
        }

    conversaciones[conversacion_id]["actualizado"] = ahora
    conversaciones[conversacion_id]["mensajes"].append(
        {"rol": "human", "contenido": pregunta, "fecha": ahora}
    )
    conversaciones[conversacion_id]["mensajes"].append(
        {"rol": "ai", "contenido": respuesta, "fecha": ahora}
    )

    ruta = _ruta_conversaciones(proyecto_id)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(conversaciones, archivo, ensure_ascii=False, indent=2)


def resumir_otras_conversaciones(
    proyecto_id: str,
    conversacion_id_actual: str,
    max_mensajes_por_conv: int = 6,
) -> str:
    """
    Recupera lo conversado en otras conversaciones del mismo proyecto.
    Nunca lee archivos de otros proyectos para asegurar aislamiento total.
    """
    conversaciones = cargar_conversaciones_proyecto(proyecto_id)
    bloques = []

    for conv_id, datos in conversaciones.items():
        if conv_id == conversacion_id_actual:
            continue
        mensajes = datos.get("mensajes", [])
        if not mensajes:
            continue

        recientes = mensajes[-max_mensajes_por_conv:]
        lineas = [f"Conversación '{conv_id}' ({datos.get('titulo', conv_id)}):"]
        for m in recientes:
            quien = "Líder" if m.get("rol") == "human" else "Asistente"
            texto = " ".join(str(m.get("contenido", "")).split())[:220]
            lineas.append(f"  - {quien}: {texto}")
        bloques.append("\n".join(lineas))

    if not bloques:
        return "Sin otras conversaciones previas en este proyecto."
    return "\n\n".join(bloques)
