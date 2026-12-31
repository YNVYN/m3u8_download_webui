const serverUrlEl = document.getElementById('serverUrl');
const tokenEl = document.getElementById('token');
const autoSendEl = document.getElementById('autoSend');
const statusEl = document.getElementById('status');
const savedTip = document.getElementById('savedTip');

let settings = { serverUrl: '', token: '', autoSend: false, minHeight: 0, notifications: true };

function showStatus(text, ok) {
  statusEl.textContent = text;
  statusEl.className = `status show ${ok ? 'ok' : 'bad'}`;
}

function load() {
  chrome.storage.local.get('settings', (data) => {
    settings = { ...settings, ...(data.settings || {}) };
    serverUrlEl.value = settings.serverUrl || '';
    tokenEl.value = settings.token || '';
    autoSendEl.classList.toggle('on', !!settings.autoSend);
  });
}

function save() {
  settings.serverUrl = serverUrlEl.value.trim().replace(/\/+$/, '');
  settings.token = tokenEl.value.trim();
  chrome.storage.local.set({ settings }, () => {
    savedTip.classList.add('show');
    setTimeout(() => savedTip.classList.remove('show'), 1600);
  });
}

document.getElementById('saveBtn').onclick = save;
autoSendEl.onclick = () => {
  autoSendEl.classList.toggle('on');
  settings.autoSend = autoSendEl.classList.contains('on');
  save();
};

document.getElementById('testBtn').onclick = async () => {
  const url = serverUrlEl.value.trim().replace(/\/+$/, '');
  if (!url) {
    showStatus('请先填写服务器地址', false);
    return;
  }
  statusEl.className = 'status show';
  statusEl.textContent = '正在连接…';
  try {
    const resp = await fetch(`${url}/api/health`, {
      headers: tokenEl.value.trim() ? { 'X-Auth-Token': tokenEl.value.trim() } : {},
    });
    if (!resp.ok) {
      showStatus(`连接失败：HTTP ${resp.status}${resp.status === 401 ? '（令牌不正确）' : ''}`, false);
      return;
    }
    const data = await resp.json();
    const engine = data.engine || {};
    showStatus(
      `连接成功 · 服务 v${data.version} · 引擎 ${engine.found ? engine.version || '已就绪' : '未找到'}${
        engine.ffmpeg ? ' · ffmpeg 正常' : ''
      }`,
      true
    );
  } catch (err) {
    showStatus(`连接失败：${err.message || err}（检查地址、端口与是否允许跨域访问）`, false);
  }
};

load();
