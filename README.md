<div align="center">

# M3U8 Studio

**N_m3u8DL-RE 的 Web 界面：Docker 一键部署，浏览器管理下载队列，配套扩展一键捕获**

[![CI](https://github.com/YNVYN/m3u8_download_webui/actions/workflows/ci.yml/badge.svg)](https://github.com/YNVYN/m3u8_download_webui/actions/workflows/ci.yml)
[![Docker](https://github.com/YNVYN/m3u8_download_webui/actions/workflows/docker.yml/badge.svg)](https://github.com/YNVYN/m3u8_download_webui/actions/workflows/docker.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

</div>

---

## 界面预览

| 深色 · 新建下载 | 明亮 · 新建下载 |
| --- | --- |
| ![](docs/screenshots/new-download.png) | ![](docs/screenshots/new-download-light.png) |

| 深色 · 任务队列 | 明亮 · 任务队列 |
| --- | --- |
| ![](docs/screenshots/tasks.png) | ![](docs/screenshots/tasks-light.png) |

| 浏览器扩展 · 清晰度与时长一目了然 | 捕获中心 · 从浏览器一键送入 |
| --- | --- |
| ![](docs/screenshots/extension-popup.png) | ![](docs/screenshots/captures.png) |

| 手机端 · 新建下载 | 手机端 · 任务队列 |
| --- | --- |
| ![](docs/screenshots/mobile-download.png) | ![](docs/screenshots/mobile-tasks.png) |

---

## 功能特性

| 能力 | 说明 |
| --- | --- |
| 现代化 Web UI | Vue 3 + Vite 自绘界面：解析卡片、任务队列、实时日志、在线播放、资源库 |
| 明亮 / 深色双主题 | 左下角一键切换，也可跟随系统；主色青绿 → 天蓝 |
| 手机端适配 | ≤760px 自动切换为顶部栏 + 底部导航，单列布局，适配安全区 |
| 清晰度 / 时长解析 | 解析 HLS 与 DASH：分辨率、码率、帧率、编码、HDR、音轨语言、分片数、时长、体积估算 |
| 代理支持 | HTTP / HTTPS / SOCKS5（含账号密码），全局默认 + 单任务覆盖，内置连通性测试 |
| SOCKS5 兼容层 | 引擎只接受 HTTP 代理，服务端内置 HTTP→SOCKS5 桥接，socks5 可直接使用 |
| 队列与续传 | 并发数可调，暂停 / 续传 / 取消 / 删除，日志实时推送（SSE） |
| 实时进度 | 百分比、已下载 / 总大小、速度、剩余时间；引擎不报速度时按体积变化自算（6 秒滑动窗口） |
| 自动混流 | 下载完成自动调用 ffmpeg 封装为 MP4 / MKV，也可只下音频或字幕 |
| 文件名可控 | 网页端与扩展里都能先改文件名再下载；同名文件自动加 `(2)(3)`，不会互相覆盖 |
| 浏览器扩展 | MV3，嗅探 m3u8 / mpd，显示清晰度、时长与体积，支持推送或直接下发任务 |
| 轻量镜像 | 不含 .NET 运行时；引擎与 ffmpeg 可从 `./bin` 挂载替换，另有 `slim` 构建目标 |
| 访问令牌 | 可选，公网部署时给 API 增加一层保护 |

---

## 快速开始

### 方式一：使用预构建镜像

GitHub Actions 会自动构建并推送多架构（amd64 / arm64）镜像到 GitHub Container Registry：

```bash
docker run -d \
  --name m3u8-studio \
  -p 8080:8080 \
  -v "$(pwd)/downloads:/downloads" \
  -v "$(pwd)/data:/data" \
  -v "$(pwd)/bin:/data/bin" \
  -e TZ=Asia/Shanghai \
  --restart unless-stopped \
  ghcr.io/ynvyn/m3u8_download_webui:latest
```

### 方式二：docker compose（推荐）

```bash
git clone https://github.com/YNVYN/m3u8_download_webui.git
cd m3u8_download_webui
docker compose up -d --build
```

打开 `http://localhost:8080` 即可。

- 首次构建会下载 ffmpeg 与 N_m3u8DL-RE，约 2–4 分钟；之后启动是秒级。
- 镜像不含 .NET 运行时——官方 linux-x64 的 N_m3u8DL-RE 是 NativeAOT 自包含程序，只依赖 libc 与 libgssapi。
- 左下角状态卡旁的按钮可快速切换明亮 / 深色，也可以在「设置 → 外观」里选择跟随系统。

### 目录与端口

| 容器路径 | 作用 | 建议映射 |
| --- | --- | --- |
| `/downloads` | 成品视频 | 大容量磁盘，如 `/volume1/video` |
| `/data` | 配置、任务记录、分片缓存、日志 | 本地 SSD |
| `/data/bin` | 可选：自备的 `N_m3u8DL-RE` / `ffmpeg`，优先于镜像内置 | `./bin` |
| `8080` | Web 端口 | 按需修改 `ports` |

### 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `M3U8_TOKEN` | 空 | 设置后所有 API 需要令牌（扩展里也要填同一个值） |
| `TZ` | `Asia/Shanghai` | 时区，影响日志与文件名 |
| `M3U8_ENGINE_BIN` | 自动查找 | 手动指定引擎路径，优先级最高 |
| `M3U8_FFMPEG_BIN` | 自动查找 | 手动指定 ffmpeg 路径 |

---

## 镜像体积 / 自备二进制

为了控制镜像体积，做了两件事：

1. **不装 .NET 运行时**：官方 Linux 引擎是 NativeAOT 编译的单文件程序（约 18MB），
   不需要 `dotnet` 运行时。
2. **二进制可挂载**：引擎与 ffmpeg 按以下顺序查找，前面的优先：

```
M3U8_ENGINE_BIN / M3U8_FFMPEG_BIN 环境变量
  → /data/bin/N_m3u8DL-RE、/data/bin/ffmpeg   （compose 里映射 ./bin）
  → 镜像内置 / PATH
```

`docker-compose.yml` 已包含 `./bin:/data/bin`，把文件放进去即生效，**无需重新构建**；
在「设置 → 引擎信息 → 二进制来源」可以看到当前用的是哪一个。

### slim 版本

slim 镜像不含 ffmpeg 与引擎，只保留 Python 运行时与应用：

```bash
# 1. 准备两个 Linux 二进制（x64 或 arm64，需与宿主机架构一致）
bash scripts/fetch-bins.sh          # 自动下载到 ./bin
# 下载不便时手动放入 ./bin 并 chmod +x：N_m3u8DL-RE、ffmpeg

# 2. 用 slim 配置启动
docker compose -f docker-compose.slim.yml up -d --build
```

| 版本 | 包含 | 适用场景 |
| --- | --- | --- |
| `full`（默认） | Python + ffmpeg + N_m3u8DL-RE | 开箱即用 |
| `slim` | Python + 应用 | 已有二进制 / 想自己控版本 / 追求最小体积 |

> 两种版本都支持用 `./bin` 覆盖内置二进制；不需要覆盖时，可以删掉 compose 里的 `./bin:/data/bin` 一行。

---

## 代理配置

在「设置 → 网络代理」填写一条 URL 即可：

```
http://127.0.0.1:7890
http://user:pass@10.0.0.2:8080
socks5://127.0.0.1:1080
socks5://user:pass@192.168.1.5:1080
```

- **解析清单** 走 `httpx`，原生支持 socks5；
- **引擎下载** 走 `--custom-proxy`。由于引擎不直接支持 SOCKS5，服务端会自动启动一个本地 HTTP 代理桥
  （`127.0.0.1:<随机端口>`）转发到上游 SOCKS5，任务日志中可见 `--custom-proxy http://127.0.0.1:xxxxx`；
- 单个任务可在「新建下载 → 下载设置 → 代理」里覆盖，选择「直连」可绕过全局代理。

> ⚠️ 容器里的 `127.0.0.1` 指容器自身。代理跑在宿主机上时请使用 `host.docker.internal:7890`
> （compose 中已备好 `extra_hosts` 注释）或宿主机局域网 IP，并在代理软件中允许「局域网连接」。

---

## 浏览器扩展

### 安装

1. 打开网页版「捕获中心」，点击 **下载扩展**（服务端会自动打包成 zip）；
   也可以直接使用仓库里的 `extension/` 目录。
2. Chrome / Edge 打开 `chrome://extensions`，开启「开发者模式」→「加载已解压的扩展程序」，
   选择解压后的目录（或仓库的 `extension/`）。

### 首次配置

点击扩展图标，弹窗顶部会直接出现「连接你的下载服务」输入框，填入服务地址与访问令牌（如已设置），
点击「保存并连接」。连接成功后右上角显示绿点与地址，配置会记住。

### 使用

1. 在网页上播放视频，点击扩展图标 → 自动列出本页捕获的流，含清晰度 / 时长 / 体积；
2. 需要改名时直接编辑卡片里的「文件名」输入框；
3. 选择清晰度（1080P / 720P…），点击 **一键下载** → 直接进入服务端队列；
4. 想稍后再挑参数就点 **推送** → 到网页版「捕获中心」继续操作；
5. 请求头（Referer / Origin / Cookie）会自动带上，防盗链站点也能下载。

> 扩展会把 Referer、Origin 与该域名的 Cookie 一并发送到自建服务端，仅存于浏览器内存
> （`storage.session`）与你自己的服务端，不会发往第三方。

### 清晰度与时长从哪来

- HLS 主清单的 `#EXT-X-STREAM-INF` 提供 `RESOLUTION` / `BANDWIDTH` / `FRAME-RATE` / `CODECS`；
- 媒体清单里 `#EXTINF` 的累加值即播放时长；
- `码率 × 时长 ÷ 8` 得到预计体积。

扩展会主动抓取并解析这些字段（不是简单罗列 URL），因此能在下载前看到每一档的实际参数。

---

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务与引擎状态 |
| POST | `/api/analyze` | 解析清单，返回清晰度 / 时长 |
| GET / POST | `/api/tasks` | 任务列表 / 新建任务 |
| POST | `/api/tasks/{id}/action` | `pause` / `resume` / `cancel` |
| GET | `/api/tasks/{id}/log` | 引擎日志 |
| GET | `/api/events` | SSE 实时事件流 |
| GET | `/api/library` | 浏览成品目录 |
| GET | `/api/media?path=` | 播放 / 下载（支持 Range） |
| POST | `/api/captures` | 扩展推送捕获 |
| GET / PUT | `/api/config` | 读写设置 |

交互式文档：`http://localhost:8080/docs`

---

## 常见问题

**解析失败 / 403**
站点有防盗链或需要登录态。在「新建下载 → 高级选项」中补充 `Referer`、`Cookie`，
或直接使用扩展推送（会自动携带这些请求头）。

**下载速度慢**
调大「分片线程数」（默认 16），或检查代理是否绕路。

**直播能下吗**
能。识别为直播后会按录制方式处理；需要限时可在高级选项补充参数 `--live-record-limit 01:00:00`。

**任务卡在「已暂停」**
容器重启会把运行中的任务置为暂停，点击「续传」即可从已下载的分片继续，不会重新下载。

**改了下载目录**
修改 `docker-compose.yml` 的 `volumes` 后重新 `docker compose up -d`，页面中的路径会同步变化。

**镜像太大**
默认镜像已去掉 .NET 运行时。想进一步缩小可使用 slim：自备 `N_m3u8DL-RE` 与 `ffmpeg` 放入 `./bin`，
再执行 `docker compose -f docker-compose.slim.yml up -d --build`。

**想换引擎版本 / 使用 arm64 二进制**
把对应架构的 `N_m3u8DL-RE` 放入 `./bin` 覆盖后重启容器即可，无需重建镜像。
记得 `chmod +x`，否则任务会提示「权限不足」。

---

## 本地开发

```bash
# 1) 后端（需要本机已安装 N_m3u8DL-RE 与 ffmpeg）
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell：.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 指定引擎与 ffmpeg 路径后启动（也可以直接放进 PATH）
export M3U8_ENGINE_BIN=/path/to/N_m3u8DL-RE
export M3U8_FFMPEG_BIN=/path/to/ffmpeg
uvicorn app.main:app --reload --port 8000

# 2) 前端（另开一个终端）
cd frontend
npm install
npm run dev                          # http://localhost:5173，自动代理到 8000
```

扩展调试：`chrome://extensions` → 加载已解压 → 修改后点击刷新；
弹窗样式可用 `extension/preview.html` 在普通浏览器中预览（内置 chrome API 桩）。

目录结构：

```
backend/app/        FastAPI 后端（解析、任务引擎、代理桥、API）
frontend/src/       Vue 3 前端（views / components / theme / store）
extension/          MV3 浏览器扩展（popup / options / background / lib）
scripts/            辅助脚本（下载二进制到 ./bin）
docs/screenshots/   README 截图
```

---

## 免责声明

本项目仅提供下载管理与媒体解析工具，不包含任何内容源。请遵守目标网站的服务条款与当地法律法规，
仅下载你有权保存的内容。

## 开源协议

[GNU General Public License v3.0](LICENSE)
