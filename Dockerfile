FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /service

COPY pyproject.toml README.md ./
COPY app ./app
COPY data ./data
COPY evals ./evals
COPY ui ./ui
COPY .streamlit ./.streamlit

# The demo embeds policies on CPU; install the official CPU build before the
# project dependency set so pip does not pull unused CUDA runtime packages.
RUN pip install --no-cache-dir "torch>=2.2" --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir .

EXPOSE 8000 8501

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
