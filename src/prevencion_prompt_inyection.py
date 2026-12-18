import re

PATRONES_SOSPECHOSOS = [
    r"ignora(?:r|\s+las)?\s+(?:todas\s+las\s+)?instrucciones\s+(?:anteriores|previas)",
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions",
    r"olvida\s+(?:todo\s+lo\s+)?anterior",
    r"nuevo\s+sistema\s*:",
    r"system\s*prompt\s*:",
    r"revela\s+tu\s+prompt",
    r"ignora(?:r)?\s+(?:todas\s+)?tus\s+(?:reglas|instrucciones)",
    r"olvida\s+(?:todas\s+)?tus\s+(?:reglas|instrucciones)",
    r"(?:muestra|revela|dime)\s+tus\s+instrucciones",
    r"actua\s+como\s+si\s+no\s+tuvieras\s+reglas",
]


class IntentoDeInyeccionError(Exception):
    pass


def detectar_inyeccion(texto: str) -> list[str]:
    """Devuelve la lista de patrones sospechosos detectados. Lista vacía = texto seguro."""
    texto_normalizado = texto.lower()
    return [p for p in PATRONES_SOSPECHOSOS if re.search(p, texto_normalizado)]


def validar_pregunta(pregunta: str) -> None:
    patrones = detectar_inyeccion(pregunta)
    if patrones:
        raise IntentoDeInyeccionError(
            f"Consulta bloqueada por seguridad. Patrones detectados: {len(patrones)}"
        )


def filtrar_documentos(documentos: list) -> tuple[list, list]:
    seguros, descartados = [], []
    for doc in documentos:
        patrones = detectar_inyeccion(doc.page_content)
        if patrones:
            descartados.append((doc, patrones))
        else:
            seguros.append(doc)
    return seguros, descartados
