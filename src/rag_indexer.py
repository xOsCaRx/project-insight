import argparse
import hashlib
import os
from typing import Any

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src import config
from src.llm import obtener_embeddings

CARPETA_CORPUS = str(config.CARPETA_CORPUS)
CARPETA_DB = str(config.CARPETA_VECTORSTORE)
CHUNK_SIZE = int(config.CHUNK_SIZE)
CHUNK_OVERLAP = int(config.CHUNK_OVERLAP)


class VectorStoreVacio(Exception):
    """Indica que la base vectorial todavía no existe o no tiene chunks cargados."""


def cargar_documentos(carpeta: str = CARPETA_CORPUS) -> list[Document]:
    if not os.path.exists(carpeta):
        raise FileNotFoundError(f"No existe la carpeta de corpus: {carpeta}")

    documentos: list[Document] = []

    for entrada in sorted(os.listdir(carpeta)):
        ruta_entrada = os.path.join(carpeta, entrada)

        # Subcarpeta por proyecto--> docs/corpus/proyecto_crm/*.txt
        if os.path.isdir(ruta_entrada):
            proyecto_id = entrada
            for nombre in sorted(os.listdir(ruta_entrada)):
                if not nombre.endswith(".txt"):
                    continue
                ruta_txt = os.path.join(ruta_entrada, nombre)
                with open(ruta_txt, "r", encoding="utf-8") as f:
                    contenido = f.read()
                fuente = f"{proyecto_id}/{nombre}"
                documentos.append(
                    Document(
                        page_content=contenido,
                        metadata={"proyecto_id": proyecto_id, "fuente": fuente},
                    )
                )
                print(f"Cargado: {fuente} ({len(contenido)} caracteres)")

        # Soporte por si se dejan archivos .txt sueltos en una carpeta de prueba REVISAR** creo que me falta..
        elif entrada.endswith(".txt"):
            with open(ruta_entrada, "r", encoding="utf-8") as f:
                contenido = f.read()
            documentos.append(
                Document(
                    page_content=contenido,
                    metadata={"proyecto_id": "general", "fuente": entrada},
                )
            )
            print(f"Cargado: {entrada} ({len(contenido)} caracteres)")

    return documentos


def verificar_integridad(chunks: list[Document], corpus_original: list[str]) -> None:
    vacios = [i for i, c in enumerate(chunks) if not c.page_content.strip()]
    if vacios:
        raise ValueError(f"Se detectaron chunks vacíos en los índices: {vacios}")

    textos = [f"{c.metadata.get('fuente', '')}|{c.page_content}" for c in chunks]
    if len(textos) != len(set(textos)):
        print("Advertencia: Se detectaron chunks con contenido idéntico en el mismo archivo.")

    total_chars_chunks = sum(len(c.page_content) for c in chunks)
    total_chars_corpus = sum(len(d) for d in corpus_original)
    print(
        f"Integridad | Chunks: {len(chunks)} | "
        f"Caracteres (corpus/chunks): {total_chars_corpus} / {total_chars_chunks}"
    )


def generar_ids(chunk: Document) -> str:
    proyecto_id = chunk.metadata.get("proyecto_id", "general")
    fuente = chunk.metadata.get("fuente", "desconocida")
    texto = f"{proyecto_id}|{fuente}|{chunk.page_content}".encode("utf-8")
    huella = hashlib.sha256(texto).hexdigest()[:16]
    fuente_limpia = fuente.replace("/", "_")
    return f"{fuente_limpia}_{huella}"


def indexar_corpus(
    corpus: list,
    persist_directory: str = CARPETA_DB,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
    es_documento: bool = True,
    embeddings: Any = None,
) -> Chroma:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )

    if not es_documento:
        chunks = splitter.create_documents(corpus)
        textos_originales = corpus
    else:
        chunks = splitter.split_documents(corpus)
        textos_originales = [d.page_content for d in corpus]

    verificar_integridad(chunks, textos_originales)

    chunks_por_id = {generar_ids(chunk): chunk for chunk in chunks}

    funcion_embeddings = embeddings or obtener_embeddings()
    vector_store = Chroma(
        persist_directory=persist_directory,
        embedding_function=funcion_embeddings,
    )
    guardados = vector_store.get()
    ids_guardados = set(guardados["ids"])

    ids_nuevos = [id_ for id_ in chunks_por_id if id_ not in ids_guardados]
    sin_cambios = len(chunks_por_id) - len(ids_nuevos)
    print(f"Chunks nuevos: {len(ids_nuevos)} | Sin cambios: {sin_cambios}")

    if ids_nuevos:
        vector_store.add_documents(
            documents=[chunks_por_id[id_] for id_ in ids_nuevos],
            ids=ids_nuevos,
        )
    else:
        print("No hay chunks nuevos: no se gastaron tokens")

    print(f"Total chunks indexados en Chroma: {vector_store._collection.count()}")
    return vector_store


def cargar_vectorstore(persist_directory: str = CARPETA_DB, embeddings: Any = None) -> Chroma:
    if not os.path.exists(persist_directory):
        raise VectorStoreVacio(
            "No existe la base vectorial. Ejecuta primero: python3 -m src.rag_indexer"
        )

    funcion_embeddings = embeddings or obtener_embeddings()
    vector_store = Chroma(
        persist_directory=persist_directory,
        embedding_function=funcion_embeddings,
    )

    if vector_store._collection.count() == 0:
        raise VectorStoreVacio(
            "La base vectorial está vacía. Ejecuta primero: python3 -m src.rag_indexer"
        )

    return vector_store


def inspeccionar_chunks(vector_store: Chroma) -> None:
    datos = vector_store.get()
    total = len(datos["ids"])
    print(f"-- INVENTARIO DE CHUNKS EN CHROMA (Total: {total}) --")

    for i, (chunk_id, texto, meta) in enumerate(
        zip(datos["ids"], datos["documents"], datos["metadatas"]), start=1
    ):
        resumen = texto.replace("\n", " ")[:110]
        print(f"[{i}] ID: {chunk_id}")
        print(f"    Metadata: {meta}")
        print(f"    Contenido: {resumen}...\n")


def buscar_prueba(
    vector_store: Chroma,
    consulta: str,
    proyecto_id: str | None = None,
    k: int = config.K_POR_DEFECTO,
) -> list[Document]:
    kwargs: dict[str, Any] = {"k": k}
    if proyecto_id:
        kwargs["filter"] = {"proyecto_id": proyecto_id}

    retriever = vector_store.as_retriever(search_type=config.TIPO_BUSQUEDA, search_kwargs=kwargs)
    resultados = retriever.invoke(consulta)

    filtro_txt = f" (proyecto={proyecto_id})" if proyecto_id else " (todos los proyectos)"
    print(f"-- BÚSQUEDA DE PRUEBA: '{consulta}'{filtro_txt} | Recuperados: {len(resultados)} --")
    for idx, doc in enumerate(resultados, start=1):
        extracto = doc.page_content.replace("\n", " ")[:180]
        print(f"[{idx}] Fuente: {doc.metadata.get('fuente')} | Proyecto: {doc.metadata.get('proyecto_id')}")
        print(f"    Fragmento: {extracto}...\n")
    return resultados


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Indexa y consulta el corpus de proyectos en Chroma")
    parser.add_argument("--inspeccionar", action="store_true", help="Lista todos los chunks guardados")
    parser.add_argument("--buscar", type=str, default=None, help="Ejecuta una búsqueda de prueba mostrando los chunks")
    parser.add_argument("--proyecto", type=str, default=None, help="Filtra la búsqueda de prueba por proyecto_id")
    parser.add_argument("--k", type=int, default=config.K_POR_DEFECTO, help="Cantidad de chunks a recuperar")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Indexa solo si la base está vacía y existe API key configurda",
    )

    opciones = parser.parse_args()

    if opciones.auto:
        llave_actual = os.getenv("GEMINI_API_KEY")
        if not llave_actual or llave_actual == "tu_api_key_aqui":
            print("No hay API key configurada todavía. ")
        else:
            try:
                cargar_vectorstore(CARPETA_DB)
                print("Base vectorial ya inicializada. No se requiere reindexar al arranque.")
            except VectorStoreVacio:
                print("Base vectorial vacía. Indexando corpus inicial de los 3 proyectos...")
                docs = cargar_documentos(CARPETA_CORPUS)
                indexar_corpus(corpus=docs, persist_directory=CARPETA_DB, es_documento=True)
    elif opciones.inspeccionar:
        vs = cargar_vectorstore(CARPETA_DB)
        inspeccionar_chunks(vs)
    elif opciones.buscar:
        vs = cargar_vectorstore(CARPETA_DB)
        buscar_prueba(vs, opciones.buscar, proyecto_id=opciones.proyecto, k=opciones.k)
    else:
        docs = cargar_documentos(CARPETA_CORPUS)
        indexar_corpus(
            corpus=docs,
            persist_directory=CARPETA_DB,
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            es_documento=True,
        )
