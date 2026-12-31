/**
 * M3U8 Studio Catcher — background service worker
 *
 * 职责：
 * 1. 监听网络请求，识别 .m3u8 / .mpd / .ism 清单（自动忽略分片，避免刷屏）
 * 2. 立刻抓取清单，解析清晰度 / 码率 / 帧率 / 时长 / 预估体积
 * 3. 按标签页存到 chrome.storage.session（内存态，关浏览器即清空）
 * 4. 可选：自动推送到自建的 M3U8 Studio 服务
 */
import {
  codecLabel,
  containsMaster,
  detectKind,
  formatBitrate,
  formatBytes,
  formatDuration,
  isSegment,
  parseDash,
  parseHlsMaster,
  parseHlsMedia,
  resolutionLabel,
} from './lib/parse.js';

const DEFAULT_SETTINGS = {
  serverUrl: '',
  token: '',
  autoSend: false,
  minHeight: 0,
  notifications: true,
};

const streamsByTab = new Map(); // tabId -> entry[]
const probed = new Set(); // url|tabId 去重
const pendingHeaders = new Map(); // requestId -> headers

async function getSettings() {
  const stored = await chrome.storage.local.get('settings');
  return { ...DEFAULT_SETTINGS, ...(stored.settings || {}) };
}

function trimPageUrl(url) {
  try {
    const u = new URL(url);
    return u.origin + u.pathname;
  } catch {
    return url || '';
  }
}

async function loadStreams(tabId) {
  if (streamsByTab.has(tabId)) return streamsByTab.get(tabId);
  const key = `streams:${tabId}`;
  const data = await chrome.storage.session.get(key);
  const list = data[key] || [];
  streamsByTab.set(tabId, list);
  return list;
}

async function saveStreams(tabId, list) {
  streamsByTab.set(tabId, list);
  await chrome.storage.session.set({ [`streams:${tabId}`]: list.slice(0, 60) });
  updateBadge(tabId, list);
  chrome.runtime.sendMessage({ type: 'streams-updated', tabId }).catch(() => {});
}

function updateBadge(tabId, list) {
  const ready = (list || []).filter((s) => s.status === 'ready').length;
  chrome.action.setBadgeText({ tabId, text: ready ? String(ready) : '' }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ tabId, color: '#0d9488' }).catch(() => {});
}

async function fetchText(url, headers = {}, timeout = 15000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const resp = await fetch(url, {
      credentials: 'include',
      headers: {
        Accept: '*/*',
        ...(headers.Referer ? { Referer: headers.Referer } : {}),
        ...(headers.Origin ? { Origin: headers.Origin } : {}),
      },
      signal: controller.signal,
      cache: 'no-store',
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return await resp.text();
  } finally {
    clearTimeout(timer);
  }
}

async function probeHls(url, headers) {
  const text = await fetchText(url, headers);
  if (containsMaster(text)) {
    const master = parseHlsMaster(text, url);
    let duration = null;
    let live = false;
    const ordered = [...master.variants].sort((a, b) => (b.bandwidth || 0) - (a.bandwidth || 0)).slice(0, 3);
    for (const v of ordered) {
      try {
        const mediaText = await fetchText(v.uri, headers, 12000);
        const info = parseHlsMedia(mediaText);
        v.duration = info.duration;
        v.segments = info.segments;
        v.live = info.live;
        if (info.duration) duration = Math.max(duration || 0, info.duration);
        live = live || info.live;
      } catch {
        /* 单个清晰度失败不影响整体 */
      }
    }
    for (const v of master.variants) {
      if (v.bandwidth && (v.duration || duration)) {
        v.sizeEstimate = Math.round((v.bandwidth / 8) * (v.duration || duration));
      }
    }
    return {
      variants: master.variants,
      audios: master.audios,
      subtitles: master.subtitles,
      duration,
      live,
    };
  }
  const info = parseHlsMedia(text);
  return {
    variants: [
      {
        kind: 'video',
        resolution: '',
        width: null,
        height: null,
        bandwidth: null,
        frameRate: null,
        codecs: '',
        uri: url,
        duration: info.duration,
        segments: info.segments,
        live: info.live,
        sizeEstimate: null,
      },
    ],
    audios: [],
    subtitles: [],
    duration: info.duration,
    live: info.live,
  };
}

async function probeDash(url, headers) {
  const text = await fetchText(url, headers);
  return parseDash(text, url);
}

async function probeEntry(entry) {
  try {
    let data;
    if (entry.kind === 'hls') data = await probeHls(entry.url, entry.headers);
    else if (entry.kind === 'dash') data = await probeDash(entry.url, entry.headers);
    else throw new Error('暂不支持该类型');
    entry.variants = data.variants || [];
    entry.audios = data.audios || [];
    entry.subtitles = data.subtitles || [];
    entry.duration = data.duration || null;
    entry.live = !!data.live;
    entry.status = 'ready';
    entry.error = '';
    const best = entry.variants[0];
    entry.best = best
      ? {
          resolution: resolutionLabel(best),
          bitrate: formatBitrate(best.bandwidth),
          size: formatBytes(best.sizeEstimate),
          codec: codecLabel(best.codecs),
        }
      : null;
    if ((entry.variants.length || entry.duration) && (await getSettings()).autoSend) {
      await pushCapture(entry).catch(() => {});
      entry.pushed = true;
    }
  } catch (err) {
    entry.status = 'error';
    entry.error = String(err && err.message ? err.message : err);
  }
  return entry;
}

function makeTitle(url, pageTitle) {
  try {
    const u = new URL(url);
    const last = decodeURIComponent(u.pathname.split('/').filter(Boolean).pop() || '');
    const clean = last.replace(/\.(m3u8|mpd|ism)$/i, '').replace(/[_-]+/g, ' ').trim();
    return clean && clean.length > 2 ? clean : pageTitle || u.hostname;
  } catch {
    return pageTitle || '未命名资源';
  }
}

/** 文件名清洗：与后端保持一致的非法字符策略 */
function sanitizeName(name) {
  return String(name || '')
    .replace(/[\\/:*?"<>|\r\n\t]+/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^[.\s]+|[.\s]+$/g, '')
    .slice(0, 120);
}

async function addStream(tabId, url, kind, pageUrl, headers, pageTitle) {
  const dedupeKey = `${tabId}|${url}`;
  if (probed.has(dedupeKey)) return;
  probed.add(dedupeKey);
  setTimeout(() => probed.delete(dedupeKey), 60000);

  const list = await loadStreams(tabId);
  const page = trimPageUrl(pageUrl);
  if (list.length && list[0].pageUrl && page && list[0].pageUrl !== page) {
    list.length = 0;
  }
  if (list.some((s) => s.url === url)) return;

  const entry = {
    id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    url,
    kind,
    tabId,
    pageUrl: page,
    pageTitle: pageTitle || '',
    title: makeTitle(url, pageTitle),
    ts: Date.now(),
    status: 'parsing',
    headers: headers || {},
    variants: [],
    audios: [],
    subtitles: [],
    duration: null,
    live: false,
    error: '',
  };
  list.unshift(entry);
  await saveStreams(tabId, list);
  await probeEntry(entry);
  await saveStreams(tabId, list);
}

/* ---------------- 网络监听 ---------------- */
chrome.webRequest.onBeforeRequest.addListener(
  async (details) => {
    if (details.tabId < 0) return;
    const kind = detectKind(details.url);
    if (!kind) return;
    if (isSegment(details.url)) return;
    pendingHeaders.set(details.requestId, { url: details.url, tabId: details.tabId });
  },
  { urls: ['<all_urls>'], types: ['media', 'xmlhttprequest', 'other', 'object', 'main_frame'] }
);

chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    if (!pendingHeaders.has(details.requestId)) return;
    const kept = {};
    for (const h of details.requestHeaders || []) {
      const name = h.name.toLowerCase();
      if (name === 'referer' || name === 'origin' || name === 'cookie') kept[h.name] = h.value;
    }
    const info = pendingHeaders.get(details.requestId);
    info.headers = kept;
    info.tabId = details.tabId;
    pendingHeaders.delete(details.requestId);
    (async () => {
      let pageTitle = '';
      let pageUrl = kept.Referer || '';
      try {
        const tab = await chrome.tabs.get(details.tabId);
        pageTitle = tab.title || '';
        pageUrl = tab.url || pageUrl;
      } catch {
        /* ignore */
      }
      const cookies = await mergeCookies(details.url, kept);
      await addStream(details.tabId, details.url, detectKind(details.url), pageUrl, cookies, pageTitle);
    })();
  },
  { urls: ['<all_urls>'], types: ['media', 'xmlhttprequest', 'other', 'object', 'main_frame'] },
  ['requestHeaders', 'extraHeaders']
);

async function mergeCookies(url, headers) {
  const out = { ...headers };
  try {
    const list = await chrome.cookies.getAll({ url });
    if (list && list.length) {
      out.Cookie = list.map((c) => `${c.name}=${c.value}`).join('; ');
    }
  } catch {
    /* 没授权 cookies 时忽略 */
  }
  return out;
}

chrome.tabs.onRemoved.addListener(async (tabId) => {
  streamsByTab.delete(tabId);
  await chrome.storage.session.remove(`streams:${tabId}`);
});

/* ---------------- 与服务端通信 ---------------- */
function normalizeServer(url) {
  return (url || '').trim().replace(/\/+$/, '');
}

async function pushCapture(entry) {
  const settings = await getSettings();
  const server = normalizeServer(settings.serverUrl);
  if (!server) throw new Error('还没有配置服务器地址');
  const resp = await fetch(`${server}/api/captures`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(settings.token ? { 'X-Auth-Token': settings.token } : {}),
    },
    body: JSON.stringify({
      url: entry.url,
      title: entry.title,
      save_name: sanitizeName(entry.saveName) || entry.title,
      page_url: entry.pageUrl,
      page_title: entry.pageTitle,
      headers: entry.headers || {},
      kind: entry.kind,
      duration: entry.duration,
      is_live: entry.live,
      variants: entry.variants,
      source: 'extension',
    }),
  });
  if (!resp.ok) throw new Error(`推送失败 (HTTP ${resp.status})`);
  return resp.json();
}

async function createTask(payload) {
  const settings = await getSettings();
  const server = normalizeServer(settings.serverUrl);
  if (!server) throw new Error('还没有配置服务器地址');
  const resp = await fetch(`${server}/api/tasks`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(settings.token ? { 'X-Auth-Token': settings.token } : {}),
    },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return resp.json();
}

async function pingServer(serverUrl, token) {
  const server = normalizeServer(serverUrl);
  if (!server) return { ok: false, error: '未填写服务器地址' };
  try {
    const resp = await fetch(`${server}/api/health`, {
      headers: token ? { 'X-Auth-Token': token } : {},
    });
    if (!resp.ok) return { ok: false, error: `HTTP ${resp.status}` };
    const data = await resp.json();
    return { ok: true, version: data.version, engine: data.engine };
  } catch (err) {
    return { ok: false, error: String(err.message || err) };
  }
}

/* ---------------- 消息路由 ---------------- */
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    switch (msg && msg.type) {
      case 'get-streams': {
        const list = await loadStreams(msg.tabId);
        sendResponse({ streams: list });
        break;
      }
      case 'get-settings':
        sendResponse(await getSettings());
        break;
      case 'save-settings':
        await chrome.storage.local.set({ settings: { ...DEFAULT_SETTINGS, ...msg.settings } });
        sendResponse({ ok: true });
        break;
      case 'clear': {
        await saveStreams(msg.tabId, []);
        await chrome.storage.session.remove(`streams:${msg.tabId}`);
        sendResponse({ ok: true });
        break;
      }
      case 'reprobe': {
        const list = await loadStreams(msg.tabId);
        const entry = list.find((s) => s.id === msg.id);
        if (entry) {
          entry.status = 'parsing';
          await saveStreams(msg.tabId, list);
          await probeEntry(entry);
          await saveStreams(msg.tabId, list);
        }
        sendResponse({ ok: true, entry });
        break;
      }
      case 'push': {
        const list = await loadStreams(msg.tabId);
        const entry = list.find((s) => s.id === msg.id);
        if (!entry) {
          sendResponse({ ok: false, error: '资源已失效，请刷新页面重新播放' });
          break;
        }
        try {
          const res = await pushCapture(entry);
          entry.pushed = true;
          await saveStreams(msg.tabId, list);
          sendResponse({ ok: true, capture: res });
        } catch (err) {
          sendResponse({ ok: false, error: String(err.message || err) });
        }
        break;
      }
      case 'download': {
        const list = await loadStreams(msg.tabId);
        const entry = list.find((s) => s.id === msg.id);
        if (!entry) {
          sendResponse({ ok: false, error: '资源已失效，请刷新页面重新播放' });
          break;
        }
        const variant = msg.variant || entry.variants[0] || null;
        const saveName = sanitizeName(msg.saveName || entry.saveName) || entry.title;
        try {
          const task = await createTask({
            url: entry.url,
            title: entry.title,
            save_name: saveName,
            headers: entry.headers || {},
            kind: entry.kind,
            duration: entry.duration,
            variant: variant ? { ...variant } : null,
            source: 'extension',
          });
          entry.downloaded = true;
          entry.saveName = saveName;
          await saveStreams(msg.tabId, list);
          sendResponse({ ok: true, task, saveName });
        } catch (err) {
          sendResponse({ ok: false, error: String(err.message || err) });
        }
        break;
      }
      case 'rename': {
        const list = await loadStreams(msg.tabId);
        const entry = list.find((s) => s.id === msg.id);
        if (entry) {
          entry.saveName = sanitizeName(msg.saveName);
          await saveStreams(msg.tabId, list);
        }
        sendResponse({ ok: !!entry, saveName: entry ? entry.saveName : '' });
        break;
      }
      case 'ping': {
        sendResponse(await pingServer(msg.serverUrl, msg.token));
        break;
      }
      default:
        sendResponse({ ok: false, error: 'unknown message' });
    }
  })();
  return true;
});
