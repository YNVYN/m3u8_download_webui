import { codecLabel, formatBitrate, formatBytes, formatDuration, resolutionLabel } from './lib/parse.js';

const listEl = document.getElementById('list');
const emptyEl = document.getElementById('empty');
const footInfo = document.getElementById('footInfo');
const clearBtn = document.getElementById('clearBtn');
const serverPill = document.getElementById('serverPill');
const serverText = document.getElementById('serverText');
const toastEl = document.getElementById('toast');
const setupEl = document.getElementById('setup');
const serverInput = document.getElementById('serverInput');
const tokenInput = document.getElementById('tokenInput');
const saveServerBtn = document.getElementById('saveServer');

let tabId = null;
let streams = [];
let settings = { serverUrl: '', token: '' };
const selection = {}; // entryId -> variant index
let serverState = 'unknown';

function send(msg) {
  return new Promise((resolve) => chrome.runtime.sendMessage(msg, (resp) => resolve(resp || {})));
}

function toast(message, tone = '') {
  toastEl.textContent = message;
  toastEl.className = `toast ${tone}`;
  toastEl.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => (toastEl.hidden = true), 2800);
}

function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return '';
  }
}

async function refreshServerState() {
  const cfg = await send({ type: 'get-settings' });
  settings = cfg;
  if (serverInput && !serverInput.value) serverInput.value = settings.serverUrl || '';
  if (tokenInput && !tokenInput.value) tokenInput.value = settings.token || '';
  if (!settings.serverUrl) {
    serverText.textContent = '未配置服务器';
    serverPill.className = 'pill';
    serverState = 'none';
    if (setupEl) setupEl.hidden = false;
    return;
  }
  const res = await send({ type: 'ping', serverUrl: settings.serverUrl, token: settings.token });
  if (res.ok) {
    serverText.textContent = settings.serverUrl.replace(/^https?:\/\//, '');
    serverPill.className = 'pill ok';
    serverPill.title = `已连接 M3U8 Studio ${res.version || ''}`;
    serverState = 'ok';
    if (setupEl) setupEl.hidden = true;
  } else {
    serverText.textContent = '服务器离线';
    serverPill.className = 'pill bad';
    serverPill.title = res.error || '无法连接';
    serverState = 'bad';
    if (setupEl) setupEl.hidden = false;
  }
}

async function saveServer() {
  const url = (serverInput.value || '').trim().replace(/\/+$/, '');
  if (!url) {
    toast('请填写服务器地址', 'bad');
    return;
  }
  saveServerBtn.disabled = true;
  saveServerBtn.textContent = '连接中…';
  await send({ type: 'save-settings', settings: { ...settings, serverUrl: url, token: (tokenInput.value || '').trim() } });
  await refreshServerState();
  saveServerBtn.disabled = false;
  saveServerBtn.textContent = '保存并连接';
  render();
  toast(serverState === 'ok' ? '已连接服务器，可以一键下载了' : '已保存，但连接不上，请检查地址', serverState === 'ok' ? 'ok' : 'bad');
}

function setPedText(el, text) {
  el.textContent = text || '—';
}

function render() {
  listEl.innerHTML = '';
  emptyEl.hidden = streams.length > 0;
  clearBtn.hidden = streams.length === 0;
  footInfo.textContent = streams.length
    ? `本页捕获 ${streams.length} 个资源` + (serverState === 'ok' ? ' · 服务器在线' : '')
    : '等待页面视频…';

  for (const entry of streams) {
    const idx = selection[entry.id] ?? 0;
    const variant = entry.variants[idx] || entry.variants[0] || null;
    const card = document.createElement('div');
    card.className = 'card';

    // 头部
    const head = document.createElement('div');
    head.className = 'card-head';
    const titleBlock = document.createElement('div');
    titleBlock.className = 'title-block';
    const title = document.createElement('div');
    title.className = 'title';
    title.textContent = entry.title || '未命名资源';
    title.title = entry.url;
    const host = document.createElement('div');
    host.className = 'host';
    host.textContent = hostOf(entry.url) + (entry.pageTitle ? ` · ${entry.pageTitle}` : '');
    titleBlock.append(title, host);
    const kind = document.createElement('span');
    kind.className = 'kind' + (entry.live ? ' live' : '');
    kind.textContent = entry.live ? 'LIVE' : entry.kind === 'dash' ? 'DASH' : 'HLS';
    head.append(titleBlock, kind);
    card.append(head);

    // 关键信息：清晰度 / 时长 / 体积
    const facts = document.createElement('div');
    facts.className = 'keyfacts';
    const mkFact = (label, value, dim = false) => {
      const f = document.createElement('div');
      f.className = 'fact';
      const s = document.createElement('span');
      s.textContent = label;
      const b = document.createElement('b');
      if (dim) b.className = 'dim';
      setPedText(b, value);
      f.append(s, b);
      return f;
    };
    const topVariant = entry.variants[0];
    facts.append(
      mkFact('清晰度', topVariant ? resolutionLabel(topVariant) : entry.status === 'parsing' ? '解析中' : '未知'),
      mkFact('时长', entry.live ? '直播中' : formatDuration(entry.duration)),
      mkFact(
        '预计体积',
        variant && variant.sizeEstimate
          ? formatBytes(variant.sizeEstimate)
          : topVariant && topVariant.sizeEstimate
            ? formatBytes(topVariant.sizeEstimate)
            : '—',
        !(variant && variant.sizeEstimate)
      )
    );
    card.append(facts);

    // 文件名：推送前就能改，不用下完再重命名
    const nameRow = document.createElement('div');
    nameRow.className = 'name-row';
    const nameLabel = document.createElement('span');
    nameLabel.className = 'name-label';
    nameLabel.textContent = '文件名';
    const nameInput = document.createElement('input');
    nameInput.className = 'name-input';
    nameInput.value = entry.saveName || entry.title;
    nameInput.placeholder = '留空则用视频标题';
    nameInput.spellcheck = false;
    nameInput.title = '下载时使用的文件名（不含扩展名）';
    // 输入时就同步到内存，避免「刚改完立刻点下载」时 change 还没触发
    nameInput.oninput = () => {
      entry.saveName = nameInput.value.trim();
    };
    nameInput.onchange = async () => {
      entry.saveName = nameInput.value.trim();
      const res = await send({ type: 'rename', tabId, id: entry.id, saveName: entry.saveName });
      if (res && res.saveName !== undefined) entry.saveName = res.saveName;
    };
    nameRow.append(nameLabel, nameInput);
    card.append(nameRow);

    // 清晰度选择
    if (entry.variants.length > 1) {
      const qs = document.createElement('div');
      qs.className = 'qualities';
      entry.variants.slice(0, 6).forEach((v, i) => {
        const btn = document.createElement('button');
        btn.className = 'q' + (i === idx ? ' sel' : '');
        const b = document.createElement('b');
        b.textContent = resolutionLabel(v);
        const meta = document.createElement('span');
        const bits = [];
        if (v.bandwidth) bits.push(formatBitrate(v.bandwidth).replace(' Mbps', 'M'));
        else if (v.codecs) bits.push(codecLabel(v.codecs));
        if (v.sizeEstimate) bits.push(formatBytes(v.sizeEstimate));
        meta.textContent = bits.join(' · ') || '默认';
        btn.append(b, meta);
        btn.onclick = () => {
          selection[entry.id] = i;
          render();
        };
        qs.append(btn);
      });
      card.append(qs);
    }

    // 操作
    const actions = document.createElement('div');
    actions.className = 'actions';
    const downloadBtn = document.createElement('button');
    downloadBtn.className = 'btn btn-primary';
    downloadBtn.textContent = entry.downloaded ? '已推送下载' : '一键下载';
    downloadBtn.onclick = async () => {
      if (!settings.serverUrl) {
        setupEl.hidden = false;
        serverInput.focus();
        toast('先填写服务器地址，下一次点就直接下载', 'bad');
        return;
      }
      downloadBtn.disabled = true;
      downloadBtn.textContent = '发送中…';
      const res = await send({
        type: 'download',
        tabId,
        id: entry.id,
        saveName: entry.saveName || entry.title,
        variant: entry.variants[selection[entry.id] ?? 0] || entry.variants[0] || null,
      });
      if (res.ok) {
        entry.saveName = res.saveName || entry.saveName;
        toast(`已加入队列：${entry.saveName || entry.title}`, 'ok');
        downloadBtn.textContent = '已推送下载';
        entry.downloaded = true;
      } else {
        toast(res.error || '下载失败', 'bad');
        downloadBtn.disabled = false;
        downloadBtn.textContent = '一键下载';
      }
    };
    const pushBtn = document.createElement('button');
    pushBtn.className = 'btn btn-ghost';
    pushBtn.textContent = '推送';
    pushBtn.title = '推送到网页版的捕获中心，稍后挑选清晰度';
    pushBtn.onclick = async () => {
      if (!settings.serverUrl) {
        setupEl.hidden = false;
        serverInput.focus();
        toast('先填写服务器地址', 'bad');
        return;
      }
      const res = await send({ type: 'push', tabId, id: entry.id });
      if (res.ok) toast('已推送到捕获中心', 'ok');
      else toast(res.error || '推送失败', 'bad');
    };
    const copyBtn = document.createElement('button');
    copyBtn.className = 'btn-icon-s';
    copyBtn.title = '复制流地址';
    copyBtn.textContent = '⧉';
    copyBtn.onclick = async () => {
      try {
        await navigator.clipboard.writeText(entry.url);
        toast('地址已复制', 'ok');
      } catch {
        toast('复制失败', 'bad');
      }
    };
    actions.append(downloadBtn, pushBtn, copyBtn);
    card.append(actions);

    // 状态行
    const status = document.createElement('div');
    if (entry.status === 'parsing') {
      status.className = 'status-line';
      const sp = document.createElement('span');
      sp.className = 'spinner';
      status.append(sp, document.createTextNode('正在读取清单，计算时长与清晰度…'));
      card.append(status);
    } else if (entry.status === 'error') {
      status.className = 'status-line err';
      status.append(document.createTextNode(`解析失败：${entry.error || '未知错误'}`));
      const retry = document.createElement('button');
      retry.className = 'link-btn';
      retry.style.marginLeft = '6px';
      retry.textContent = '重试';
      retry.onclick = async () => {
        entry.status = 'parsing';
        render();
        await send({ type: 'reprobe', tabId, id: entry.id });
        load();
      };
      status.append(retry);
      card.append(status);
    } else {
      const parts = [];
      if (variant && variant.codecs) parts.push(codecLabel(variant.codecs));
      if (variant && variant.frameRate) parts.push(`${Math.round(variant.frameRate)} fps`);
      if (entry.variants.length) parts.push(`${entry.variants.length} 档可选`);
      if (entry.audios && entry.audios.length) parts.push(`${entry.audios.length} 条音轨`);
      status.className = 'status-line ok';
      status.textContent = parts.join(' · ') || '已就绪';
      card.append(status);
    }

    listEl.append(card);
  }
}

async function load() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  tabId = tab ? tab.id : null;
  const res = await send({ type: 'get-streams', tabId });
  streams = res.streams || [];
  render();
}

document.getElementById('openOptions').onclick = () => chrome.runtime.openOptionsPage();
serverPill.onclick = () => {
  if (serverState === 'ok') {
    chrome.runtime.openOptionsPage();
  } else {
    setupEl.hidden = false;
    serverInput.focus();
  }
};
saveServerBtn.onclick = saveServer;
serverInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') saveServer();
});
tokenInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') saveServer();
});
clearBtn.onclick = async () => {
  await send({ type: 'clear', tabId });
  streams = [];
  render();
};

chrome.runtime.onMessage.addListener((msg) => {
  if (msg && msg.type === 'streams-updated' && msg.tabId === tabId) load();
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.settings) refreshServerState().then(render);
});

(async () => {
  await refreshServerState();
  await load();
})();
