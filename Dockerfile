# Dry Run - one container: website + API + speech-to-text.
#   docker build -t dryrun .
#   docker run -p 8000:8000 -e GEMINI_API_KEY=your_key -v dryrun-data:/var/lib/dryrun dryrun

# ---- 1. build the website
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. Python server
FROM python:3.12-slim
# Hosts such as Render pass their environment variables in as build args,
# so the model chosen there is the one baked into the image.
ARG WHISPER_MODEL=base.en
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    WHISPER_MODEL=${WHISPER_MODEL} \
    DRYRUN_DB=/var/lib/dryrun/app.db \
    PORT=8000
WORKDIR /app
COPY requirements-server.txt .
RUN pip install -r requirements-server.txt
COPY core ./core
COPY server ./server
COPY data/question_bank.json ./data/question_bank.json
COPY --from=web /web/dist ./web/dist

# Download the speech model and the browser's face/pose models at build time,
# so the first interview after a deploy isn't slow.
ARG PRELOAD_MODELS=1
RUN mkdir -p /app/models && if [ "$PRELOAD_MODELS" = "1" ]; then \
      python -c "from faster_whisper import WhisperModel; WhisperModel('${WHISPER_MODEL}', device='cpu', compute_type='int8')" \
   && python -c "from core import config, vision; vision.ensure_model(config.FACE_MODEL, config.FACE_MODEL_URL); vision.ensure_model(config.POSE_MODEL, config.POSE_MODEL_URL)"; \
    fi

RUN useradd -m app && mkdir -p /var/lib/dryrun /app/sessions && chown -R app /var/lib/dryrun /app/sessions /app/models \
 && if [ -d /root/.cache/huggingface ]; then mkdir -p /home/app/.cache && cp -r /root/.cache/huggingface /home/app/.cache/ && chown -R app /home/app/.cache; fi
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"
CMD ["sh", "-c", "uvicorn server.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
