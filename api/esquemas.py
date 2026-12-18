from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Consulta(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    proyecto_id: str = Field(
        default="proyecto_crm",
        min_length=3,
        max_length=60,
        description="Identificador del proyecto a consultar.",
        examples=["proyecto_crm"],
    )
    conversacion_id: str = Field(
        default="general",
        min_length=1,
        max_length=60,
        description="Identificador de la conversación dentro del proyecto.",
        examples=["seguimiento_mes2"],
    )
    pregunta: str = Field(
        min_length=2,
        max_length=600,
        description="Pregunta o mensaje en lenguaje natural.",
        examples=["¿Cuáles son las desviaciones y alertas actuales del proyecto?"],
    )
    k: int | None = Field(
        default=None,
        ge=1,
        le=8,
        description="Cantidad de chunks a recuperar en la búsqueda RAG.",
    )
    modo: Literal["agente", "rag"] = Field(
        default="agente",
        description="Modo 'agente' (con herramientas, memoria y acuerdos) o 'rag' directo.",
    )


class Cita(BaseModel):
    numero: int = Field(description="Número de referencia citado, por ejemplo [1]")
    fuente: str = Field(description="Documento TXT del corpus de donde salió el fragmento")
    fragmento: str = Field(description="Extracto del chunk recuperado")


class Acuerdo(BaseModel):
    id: str
    fecha: str
    categoria: str
    descripcion: str


class Metricas(BaseModel):
    tiempo_ms: dict[str, float] | None = Field(default=None, description="Latencia por etapa")
    tiempo_total_ms: float
    tokens: dict[str, int] | None = Field(default=None, description="Tokens de entrada, salida y total")
    costo_estimado_usd: float | None = None
    k: int | None = None
    chunks_descartados: int | None = Field(default=None)
    version_prompt: str


class Respuesta(BaseModel):
    proyecto_id: str
    conversacion_id: str
    respuesta: str
    fuentes: list[str] = []
    citas: list[Cita] = []
    herramientas_usadas: list[str] = []
    acuerdos_actuales: list[Acuerdo] = []
    metricas: Metricas | None = None
