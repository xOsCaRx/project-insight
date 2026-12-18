"""
metricas.py — Medición de latencia por etapa, conteo de tokens y costo estimado.
"""

import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from langchain_core.callbacks import BaseCallbackHandler

from src import config


@contextmanager
def medir(tiempos: dict, etapa: str) -> Iterator[None]:
    inicio = time.perf_counter()
    try:
        yield
    finally:
        tiempos[etapa] = time.perf_counter() - inicio


def aprox_tokens(texto: str) -> int:
    if not texto:
        return 0
    return max(1, len(texto) // 4)


def calcular_costo(
    tokens_entrada: int,
    tokens_salida: int,
    tarifa_entrada_x1M: float = config.TARIFA_ENTRADA_X1M,
    tarifa_salida_x1M: float = config.TARIFA_SALIDA_X1M,
) -> float:
    costo_entrada = (tokens_entrada / 1_000_000) * tarifa_entrada_x1M
    costo_salida = (tokens_salida / 1_000_000) * tarifa_salida_x1M
    return round(costo_entrada + costo_salida, 6)


def resumir_uso(usage_metadata: dict | None) -> tuple[dict | None, float | None]:
    if not usage_metadata:
        return None, None
    tokens = {
        "entrada": int(usage_metadata.get("input_tokens", 0)),
        "salida": int(usage_metadata.get("output_tokens", 0)),
        "total": int(usage_metadata.get("total_tokens", 0)),
    }
    costo = calcular_costo(tokens["entrada"], tokens["salida"])
    return tokens, costo


class ContadorTokensCallback(BaseCallbackHandler):
    """Acumula los tokens consumidos en una o varias llamadas del agente al LLM."""

    def __init__(self) -> None:
        self.entrada = 0
        self.salida = 0
        self.total = 0

    def on_llm_end(self, response, **kwargs) -> None:
        generaciones = getattr(response, "generations", [])
        for lista_gen in generaciones:
            for gen in lista_gen:
                mensaje = getattr(gen, "message", None)
                uso = getattr(mensaje, "usage_metadata", None)
                if isinstance(uso, dict):
                    self.entrada += int(uso.get("input_tokens", 0))
                    self.salida += int(uso.get("output_tokens", 0))
                    self.total += int(uso.get("total_tokens", 0))

    def construir_metadata(self, texto_entrada: str = "", texto_salida: str = "") -> dict:
        if self.entrada > 0 or self.salida > 0 or self.total > 0:
            total = self.total if self.total > 0 else (self.entrada + self.salida)
            return {
                "input_tokens": self.entrada,
                "output_tokens": self.salida,
                "total_tokens": total,
            }
        est_entrada = aprox_tokens(texto_entrada)
        est_salida = aprox_tokens(texto_salida)
        return {
            "input_tokens": est_entrada,
            "output_tokens": est_salida,
            "total_tokens": est_entrada + est_salida,
        }


def guardar_jsonl(registro: dict, nombre_archivo: str = "consultas.jsonl") -> Path:
    config.CARPETA_LOGS.mkdir(parents=True, exist_ok=True)
    ruta = config.CARPETA_LOGS / nombre_archivo
    with open(ruta, "a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")
    return ruta
