FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

RUN adduser --disabled-password --gecos "" appuser
# CJK glyphs for chart labels (CJK uploads); matplotlib falls back per glyph.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# GPU build: docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir torch --index-url $TORCH_INDEX \
 && pip install --no-cache-dir -r requirements.txt
# Colab CLI in its own venv; 0.7.4 keeps its token in a file (0.8 needs a desktop keyring).
RUN python -m venv /opt/colab && /opt/colab/bin/pip install --no-cache-dir google-colab-cli==0.7.4

ENV HF_HOME=/code/.cache/huggingface \
    STANZA_RESOURCES_DIR=/code/stanza_resources \
    DATA_DIR=/code/data
# Bake in the demo parsers, the upload language guesser, and the column-name embedder.
RUN python -c "import stanza; stanza.download('es', processors='tokenize,mwt,pos,lemma,depparse', verbose=False); stanza.download('en', processors='tokenize,mwt,pos,lemma,depparse', verbose=False); stanza.download('fr', processors='tokenize,mwt,pos,lemma,depparse', verbose=False); stanza.download('multilingual', processors='langid', verbose=False)" \
 && python -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', allow_patterns=['*.json', 'model.safetensors', 'sentencepiece.bpe.model', 'tokenizer*'])" \
 && mkdir -p $HF_HOME $DATA_DIR && chown -R appuser:appuser /code
USER appuser
ENV HF_HUB_DISABLE_XET=1

COPY --chown=appuser:appuser ./app ./app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
