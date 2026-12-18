import os
from pathlib import Path

from dotenv import load_dotenv


class ConfiguracionError(RuntimeError):
    """Se lanza cuando falta alguna configuración obligatoria."""


RAIZ_PROYECTO: Path = Path(__file__).resolve().parent.parent

load_dotenv(RAIZ_PROYECTO / ".env")

# Carpetas principales
CARPETA_CORPUS: Path = Path(os.getenv("CARPETA_CORPUS", RAIZ_PROYECTO / "docs" / "corpus"))
CARPETA_VECTORSTORE: Path = Path(os.getenv("CARPETA_VECTORSTORE", RAIZ_PROYECTO / "chroma_db"))
CARPETA_LOGS: Path = Path(os.getenv("CARPETA_LOGS", RAIZ_PROYECTO / "logs"))
CARPETA_DATOS: Path = Path(os.getenv("CARPETA_DATOS", RAIZ_PROYECTO / "data"))
CARPETA_ACUERDOS: Path = CARPETA_DATOS / "acuerdos"
CARPETA_CONVERSACIONES: Path = CARPETA_DATOS / "conversaciones"

# Modelos
MODELO_CHAT: str = os.getenv("MODELO_CHAT", "gemini-3.6-flash")
MODELO_EMBEDDINGS: str = os.getenv("MODELO_EMBEDDINGS", "models/gemini-embeddings-001")

# Parámetros RAG
CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "600"))
CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "80"))
K_POR_DEFECTO: int = int(os.getenv("K_POR_DEFECTO", "4"))
TIPO_BUSQUEDA: str = os.getenv("TIPO_BUSQUEDA", "similarity")

# Tarifas referenciales por cada millón de tokens (USD)
TARIFA_ENTRADA_X1M: float = float(os.getenv("TARIFA_ENTRADA_X1M", "0.30"))
TARIFA_SALIDA_X1M: float = float(os.getenv("TARIFA_SALIDA_X1M", "2.50"))


def verificar_api_key() -> None:
    llave = os.getenv("GEMINI_API_KEY")
    if not llave or llave == "tu_api_key_aqui":
        raise ConfiguracionError(
            "No se encontró GEMINI_API_KEY configurada en el entorno o archivo .env."
        )
