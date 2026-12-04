FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

RUN adduser --disabled-password --gecos "" appuser

COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt

ENV HF_HOME=/code/.cache/huggingface \
    STANZA_RESOURCES_DIR=/code/stanza_resources \
    DATA_DIR=/code/data
# Bake in both demo parsers.
RUN python -c "import stanza; stanza.download('es', processors='tokenize,mwt,pos,lemma,depparse', verbose=False); stanza.download('en', processors='tokenize,mwt,pos,lemma,depparse', verbose=False)" \
 && mkdir -p $HF_HOME $DATA_DIR && chown -R appuser:appuser /code
USER appuser
ENV HF_HUB_DISABLE_XET=1

COPY --chown=appuser:appuser ./app ./app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
