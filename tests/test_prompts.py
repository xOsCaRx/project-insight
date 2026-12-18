from unittest.mock import Mock

from src.prompts import PROMPT_AGENTE, PROMPT_RAG
from src.utilidades import extraer_texto


def test_separacion_system_y_human_en_prompt_rag():
    mensajes = PROMPT_RAG.format_messages(
        contexto="[1] (proyecto_crm/02_estado.txt) Desviación de 2 semanas en SAP.",
        pregunta="¿Qué desviación tiene el proyecto?",
    )

    assert len(mensajes) == 2
    assert mensajes[0].type == "system"
    assert mensajes[1].type == "human"
    assert "<contexto>" in mensajes[1].content
    assert "Desviación de 2 semanas" in mensajes[1].content
    # El mensaje system es fijo y no recibe texto del usuario
    assert "Desviación de 2 semanas" not in mensajes[0].content


def test_prompt_agente_separa_roles_y_procesa_respuesta_como_texto():
    mensajes = PROMPT_AGENTE.format_messages(
        contexto_proyecto="Proyecto activo: CRM",
        entrada="Contraté a un desarrollador más",
        chat_history=[],
        agent_scratchpad=[],
    )

    assert mensajes[0].type == "system"
    assert mensajes[1].type == "human"
    assert "<contexto_proyecto>" in mensajes[1].content

    modelo_simulado = Mock()
    modelo_simulado.invoke.return_value = Mock(
        content=[{"type": "text", "text": "El proyecto presenta 2 semanas de atraso [1]."}]
    )

    respuesta_llm = modelo_simulado.invoke(mensajes)
    texto_limpio = extraer_texto(respuesta_llm.content)

    assert isinstance(texto_limpio, str)
    assert texto_limpio == "El proyecto presenta 2 semanas de atraso [1]."
