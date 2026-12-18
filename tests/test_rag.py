from src.rag_indexer import buscar_prueba, cargar_documentos, indexar_corpus


class EmbeddingsSimulados:
    """Genera vectores numéricos simples en local sin llamar a la API de Gemini."""

    PALABRAS = [
        "sap",
        "crm",
        "desviacion",
        "presupuesto",
        "paylatam",
        "biometria",
        "movil",
        "gps",
        "tableros",
        "cloud",
        "riesgo",
        "alerta",
    ]

    def _vectorizar(self, texto: str) -> list[float]:
        t = texto.lower()
        #  0.1 para evitar vectores nulos
        return [0.1 + float(t.count(p)) for p in self.PALABRAS]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vectorizar(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vectorizar(text)


def test_indexacion_sin_duplicados_y_aislamiento_por_proyecto(tmp_path):
    #  corpus temporal con 2 proyectos distintos 
    proy_a = tmp_path / "corpus" / "proyecto_crm"
    proy_b = tmp_path / "corpus" / "proyecto_app_movil"
    proy_a.mkdir(parents=True)
    proy_b.mkdir(parents=True)

    (proy_a / "ficha.txt").write_text(
        "Proyecto CRM con presupuesto de 80000 USD e integración con SAP.",
        encoding="utf-8",
    )
    (proy_a / "estado.txt").write_text(
        "Alerta temprana por desviacion de dos semanas en conector SAP del CRM.",
        encoding="utf-8",
    )
    (proy_b / "ficha.txt").write_text(
        "Proyecto movil con pasarela PayLatam y requisito de biometria.",
        encoding="utf-8",
    )

    carpeta_chroma = str(tmp_path / "chroma_test")
    emb = EmbeddingsSimulados()

    docs = cargar_documentos(str(tmp_path / "corpus"))
    assert len(docs) == 3

    # Primera indexación
    vs1 = indexar_corpus(
        corpus=docs,
        persist_directory=carpeta_chroma,
        chunk_size=300,
        chunk_overlap=30,
        es_documento=True,
        embeddings=emb,
    )
    conteo_inicial = vs1._collection.count()
    assert conteo_inicial >= 3

    # Segunda indexación sobre la misma base, no debe duplicar ningún chunk
    vs2 = indexar_corpus(
        corpus=docs,
        persist_directory=carpeta_chroma,
        chunk_size=300,
        chunk_overlap=30,
        es_documento=True,
        embeddings=emb,
    )
    assert vs2._collection.count() == conteo_inicial

    # Búsqueda filtrada por proyecto_crm,nunca debe traer documentos de proyecto_app_movil
    recuperados_crm = buscar_prueba(
        vs2,
        consulta="integración SAP y desviacion",
        proyecto_id="proyecto_crm",
        k=3,
    )
    assert len(recuperados_crm) >= 1
    assert all(d.metadata["proyecto_id"] == "proyecto_crm" for d in recuperados_crm)
