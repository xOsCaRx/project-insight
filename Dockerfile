FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY api/ ./api/
COPY docs/ ./docs/
COPY data/ ./data/

RUN mkdir -p /app/chroma_db /app/logs /app/data/acuerdos /app/data/conversaciones \
    && useradd --create-home --uid 10001 app \
    && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=35s --retries=6 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/salud')"

CMD ["sh", "-c", "python -m src.rag_indexer --auto && uvicorn api.main:app --host 0.0.0.0 --port 8000"]
