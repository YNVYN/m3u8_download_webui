# syntax=docker/dockerfile:1
#
# 镜像分两种构建目标：
#   full（默认）—— 内置 ffmpeg + N_m3u8DL-RE，开箱即用
#   slim        —— 不内置 ffmpeg 与引擎，用户把二进制放进挂载的 ./bin（容器内 /data/bin）
#
# 构建 slim：
#   docker build --target slim -t m3u8-studio:slim .
#   或 docker compose -f docker-compose.slim.yml up -d --build
#
# 说明：官方 linux-x64 的 N_m3u8DL-RE 是自包含单文件程序（NativeAOT），
# 只依赖 libc / libgssapi-krb5，不需要额外的 .NET 运行时，所以镜像里不装 dotnet。

# ---------- 1. 构建前端 ----------
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 2. 公共运行环境 ----------
FROM python:3.12-slim-bookworm AS base

ARG RE_VERSION=v0.6.0-beta
ARG RE_ASSET=N_m3u8DL-RE_v0.6.0-beta_linux-x64_20260629.tar.gz

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai \
    M3U8_DATA_DIR=/data \
    M3U8_DOWNLOAD_DIR=/downloads \
    M3U8_BIN_DIR=/data/bin \
    M3U8_FRONTEND_DIST=/app/frontend/dist \
    M3U8_EXTENSION_DIR=/app/extension

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tzdata libgssapi-krb5-2 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app ./backend/app
COPY extension ./extension
COPY --from=web /web/dist ./frontend/dist

RUN mkdir -p /data /downloads
VOLUME ["/data", "/downloads"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/api/health >/dev/null || exit 1

WORKDIR /app/backend
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]

# ---------- 3a. slim：自己提供二进制 ----------
FROM base AS slim
LABEL org.opencontainers.image.title="m3u8-studio:slim"

# ---------- 3b. full：内置 ffmpeg 与引擎（默认目标，必须放在最后） ----------
FROM base AS full

ARG RE_VERSION=v0.6.0-beta
ARG RE_ASSET=N_m3u8DL-RE_v0.6.0-beta_linux-x64_20260629.tar.gz

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fL --retry 3 --retry-delay 3 -o /tmp/re.tar.gz \
      "https://github.com/nilaoda/N_m3u8DL-RE/releases/download/${RE_VERSION}/${RE_ASSET}" \
 && tar -xzf /tmp/re.tar.gz -C /usr/local/bin \
 && chmod +x /usr/local/bin/N_m3u8DL-RE \
 && rm -f /tmp/re.tar.gz \
 && /usr/local/bin/N_m3u8DL-RE --version \
 && ffmpeg -version | head -n1
