from src import config, memoria_proyecto


def test_aislamiento_estricto_entre_proyectos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CARPETA_DATOS", tmp_path)
    monkeypatch.setattr(config, "CARPETA_ACUERDOS", tmp_path / "acuerdos")
    monkeypatch.setattr(config, "CARPETA_CONVERSACIONES", tmp_path / "conversaciones")

    memoria_proyecto.guardar_turno_conversacion(
        proyecto_id="proyecto_crm",
        conversacion_id="conv_1",
        pregunta="Contratamos un QA adicional para SAP",
        respuesta="Entendido, ¿deseas registrarlo como acuerdo oficial?",
    )
    memoria_proyecto.registrar_acuerdo(
        proyecto_id="proyecto_crm",
        categoria="equipo",
        descripcion="Se suma 1 desarrollador backend de refuerzo.",
    )

    # En otra conversación del mismo proyecto sí debe existir contexto de conversaciones previas y acuerdos
    resumen_mismo = memoria_proyecto.resumir_otras_conversaciones("proyecto_crm", "conv_2")
    assert "QA adicional para SAP" in resumen_mismo

    # En otro proyecto distinto nunca debe filtrarse ni la conversación ni el acuerdo
    resumen_otro = memoria_proyecto.resumir_otras_conversaciones("proyecto_data_bi", "conv_1")
    assert "QA adicional" not in resumen_otro
    assert memoria_proyecto.cargar_acuerdos("proyecto_data_bi") == []
