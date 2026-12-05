# Target-system dependencies only; host builds, credentials and data are ignored.
FROM node:24.12.0-bookworm-slim AS student-build
WORKDIR /build/student/qianduan
COPY .npmrc /build/.npmrc
COPY student/qianduan/package.json student/qianduan/pnpm-lock.yaml student/qianduan/pnpm-workspace.yaml ./
RUN npm install --global pnpm@11.19.0 --no-audit --no-fund \
    && pnpm install --frozen-lockfile
COPY tools/esbuild_pipe.cjs /build/tools/esbuild_pipe.cjs
COPY student/qianduan ./
RUN pnpm run build --manifest

FROM node:24.12.0-bookworm-slim AS node

FROM python:3.12-slim-bookworm AS runtime
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && apt-get update && apt-get install -y --no-install-recommends \
       ffmpeg libreoffice-writer libreoffice-math poppler-utils fonts-noto-cjk fonts-liberation ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PATH=/app/.venv/bin:$PATH FFMPEG_BIN=/usr/bin/ffmpeg \
    JINKE_WORD_PYTHON=/app/.venv/bin/python JINKE_VIDEO_PYTHON=/app/.venv/bin/python \
    JINKE_WORD_RENDERER=libreoffice JINKE_WORD_BROWSER_CHANNEL=chromium \
    JINKE_DSH_CONFIG_HOME=/config/dsh JINKE_BL_CONFIG_HOME=/config/bailian \
    HOME=/home/bayes

COPY package.json package-lock.json .npmrc ./
RUN npm ci --no-audit --no-fund
COPY backend/requirements-lock.txt backend/requirements-xiaozhen.txt backend/pyproject.toml ./backend/
RUN python -m venv /app/.venv \
    && /app/.venv/bin/python -m pip install --no-cache-dir -r backend/requirements-lock.txt -r backend/requirements-xiaozhen.txt \
    && /app/.venv/bin/python -m playwright install --with-deps chromium
COPY backend ./backend
RUN python -m pip install --no-cache-dir --no-deps ./backend
COPY tools ./tools
COPY docs ./docs
COPY web ./web
COPY xiaozhen ./xiaozhen
COPY student/qianduan ./student/qianduan
COPY --from=student-build /build/student/qianduan/dist ./student/qianduan/dist
RUN python -B tools/prepare_pyodide.py \
    && python -B -c "import sys,json; sys.path.insert(0,'tools'); import start_platform as s; f=s.FRONTEND; inputs=[f/'yuanma']+[p for p in f.iterdir() if p.is_file() and p.name!=s.PREBUILT_STAMP]; stamp={'sources':s.fingerprint(f,inputs),'dependencies':s.fingerprint(f,[f/n for n in ('package.json','pnpm-lock.yaml','pnpm-workspace.yaml')]),'publication':s.PUBLICATION_VERSION,'output':s.fingerprint(f,[f/'dist'])}; s.validate_student_build(f/'dist'); (f/s.PREBUILT_STAMP).write_text(json.dumps(stamp),encoding='utf-8')" \
    && groupadd --gid 10001 bayes && useradd --uid 10001 --gid bayes --create-home bayes \
    && mkdir -p /app/backend/data /config/dsh /config/bailian \
    && chown -R bayes:bayes /app/backend/data /config /home/bayes \
    && chmod -R a+rX /opt/playwright
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=4)" || exit 1
CMD ["python", "-B", "tools/serve_platform.py", "--host", "0.0.0.0", "--port", "8000"]
