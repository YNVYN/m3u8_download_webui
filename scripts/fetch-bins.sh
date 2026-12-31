#!/usr/bin/env bash
# 把 Linux 版 N_m3u8DL-RE 与静态 ffmpeg 下载到 ./bin，供 slim 镜像挂载使用。
# 用法：bash scripts/fetch-bins.sh
set -euo pipefail

RE_VERSION="${RE_VERSION:-v0.6.0-beta}"

case "$(uname -m)" in
  x86_64 | amd64) ARCH=x64 ;;
  aarch64 | arm64) ARCH=arm64 ;;
  *) echo "不支持的架构：$(uname -m)" >&2; exit 1 ;;
esac

RE_ASSET="N_m3u8DL-RE_${RE_VERSION}_linux-${ARCH}_20260629.tar.gz"

cd "$(dirname "$0")/.."
mkdir -p bin

echo "==> 查找 N_m3u8DL-RE ${RE_VERSION} (${ARCH}) 下载地址"
RE_URL=""
# 先按 release 最新资产名匹配（日期后缀会随版本变化，不能写死）
RE_URL="$(curl -fsSL "https://api.github.com/repos/nilaoda/N_m3u8DL-RE/releases/latest" 2>/dev/null \
  | grep -o "https://[^\"]*linux-${ARCH}[^\"]*\.tar\.gz" | head -n1 || true)"
if [ -z "$RE_URL" ]; then
  RE_URL="https://github.com/nilaoda/N_m3u8DL-RE/releases/download/${RE_VERSION}/${RE_ASSET}"
fi
echo "    $RE_URL"
curl -fL --retry 3 -o /tmp/nre.tar.gz "$RE_URL"
tar -xzf /tmp/nre.tar.gz -C bin
rm -f /tmp/nre.tar.gz
chmod +x bin/N_m3u8DL-RE

if [ ! -x bin/ffmpeg ]; then
  echo "==> 下载静态 ffmpeg (${ARCH})"
  # johnvansickle 的静态构建较小；访问不了的话手动把 ffmpeg 放进 ./bin 即可
  if curl -fL --retry 2 --max-time 300 -o /tmp/ff.tar.xz \
      "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-${ARCH}-static.tar.xz"; then
    tar -xJf /tmp/ff.tar.xz -C /tmp
    cp /tmp/ffmpeg-*-static/ffmpeg bin/ffmpeg
    chmod +x bin/ffmpeg
    rm -rf /tmp/ff.tar.xz /tmp/ffmpeg-*-static
  else
    echo "!! ffmpeg 下载失败，请手动把 ffmpeg 放到 ./bin/ffmpeg（chmod +x）" >&2
  fi
fi

echo
ls -lh bin
echo "完成。现在可以：docker compose -f docker-compose.slim.yml up -d --build"
