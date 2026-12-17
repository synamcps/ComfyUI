# CPU-only ComfyUI image for iCerberus Docker agents (cloud API / LLM Gateway).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        libgl1 \
        libglib2.0-0 \
        ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir \
        torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY . /app
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
    && mkdir -p /data/input /data/output /data/user /tmp/comfy/temp \
    && useradd --create-home --uid 1000 comfy \
    && chown -R comfy:comfy /app /data /tmp/comfy

USER comfy
EXPOSE 8080
ENTRYPOINT ["/entrypoint.sh"]
