/**
 * 清单解析：HLS / DASH → 统一的清晰度、码率、帧率、时长、体积估算。
 * 纯函数，方便在 popup / background / 测试中复用。
 */

const ATTR_RE = /([A-Z0-9-]+)=("[^"]*"|[^,]*)/g;

export function parseAttrs(line) {
  const out = {};
  let m;
  ATTR_RE.lastIndex = 0;
  while ((m = ATTR_RE.exec(line))) {
    out[m[1]] = (m[2] || '').replace(/^"|"$/g, '').trim();
  }
  return out;
}

export function detectKind(url) {
  const u = (url || '').split('?')[0].toLowerCase();
  if (u.endsWith('.m3u8') || u.endsWith('.m3u')) return 'hls';
  if (u.endsWith('.mpd')) return 'dash';
  if (u.endsWith('.ism') || /\/manifest($|\?)/i.test(url)) return 'mss';
  return null;
}

export function isSegment(url) {
  const u = (url || '').split('?')[0].toLowerCase();
  return /\.(ts|m4s|m4v|m4a|aac|cmfv|cmfa|mp4|vtt|key)$/.test(u);
}

export function containsMaster(text) {
  return text.includes('#EXT-X-STREAM-INF') || text.includes('#EXT-X-MEDIA:');
}

export function parseHlsMaster(text, baseUrl) {
  const lines = text.split(/\r?\n/).map((l) => l.trim());
  const variants = [];
  const medias = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith('#EXT-X-MEDIA:')) {
      const a = parseAttrs(line.slice('#EXT-X-MEDIA:'.length));
      if (['AUDIO', 'SUBTITLES'].includes((a.TYPE || '').toUpperCase())) {
        medias.push({
          type: (a.TYPE || '').toUpperCase(),
          groupId: a['GROUP-ID'] || '',
          name: a.NAME || '',
          language: a.LANGUAGE || '',
          default: (a.DEFAULT || '').toUpperCase() === 'YES',
          channels: a.CHANNELS || '',
          uri: a.URI ? new URL(a.URI, baseUrl).href : '',
        });
      }
    } else if (line.startsWith('#EXT-X-STREAM-INF:')) {
      const a = parseAttrs(line.slice('#EXT-X-STREAM-INF:'.length));
      let uri = '';
      for (let j = i + 1; j < lines.length; j++) {
        if (lines[j] && !lines[j].startsWith('#')) {
          uri = lines[j];
          i = j;
          break;
        }
      }
      if (!uri) continue;
      const res = a.RESOLUTION || '';
      let width = null;
      let height = null;
      if (/^\d+x\d+$/i.test(res)) {
        const [w, h] = res.toLowerCase().split('x').map(Number);
        width = w;
        height = h;
      }
      const codecs = a.CODECS || '';
      variants.push({
        kind: 'video',
        width,
        height,
        resolution: res || (width ? `${width}x${height}` : ''),
        bandwidth: Number(a.BANDWIDTH) || null,
        averageBandwidth: Number(a['AVERAGE-BANDWIDTH']) || null,
        frameRate: Number(a['FRAME-RATE']) || null,
        codecs,
        hdr: a['VIDEO-RANGE'] || (/hdr|dolby|pq|hlg/i.test(codecs) ? 'HDR' : ''),
        audioGroup: a.AUDIO || '',
        subtitleGroup: a.SUBTITLES || '',
        name: a.NAME || '',
        uri: new URL(uri, baseUrl).href,
        duration: null,
        segments: null,
        live: false,
        sizeEstimate: null,
      });
    }
  }
  variants.sort((a, b) => (b.height || 0) - (a.height || 0) || (b.bandwidth || 0) - (a.bandwidth || 0));
  return {
    variants,
    audios: medias.filter((m) => m.type === 'AUDIO'),
    subtitles: medias.filter((m) => m.type === 'SUBTITLES'),
  };
}

export function parseHlsMedia(text) {
  let duration = 0;
  let segments = 0;
  let target = 0;
  const lines = text.split(/\r?\n/);
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith('#EXTINF:')) {
      const value = parseFloat(line.slice(8).split(',')[0]);
      if (isFinite(value)) duration += value;
      segments++;
    } else if (line.startsWith('#EXT-X-TARGETDURATION:')) {
      target = parseFloat(line.slice(22)) || 0;
    }
  }
  const live = !text.includes('#EXT-X-ENDLIST');
  if (!duration && segments) duration = segments * (target || 4);
  return { duration: duration || null, segments, live };
}

export function parseIsoDuration(text) {
  if (!text) return null;
  const m = /^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$/.exec(text.trim());
  if (!m) return null;
  const [, y, mo, d, h, mi, s] = m;
  return (
    Number(y || 0) * 365 * 86400 +
    Number(mo || 0) * 30 * 86400 +
    Number(d || 0) * 86400 +
    Number(h || 0) * 3600 +
    Number(mi || 0) * 60 +
    Number(s || 0)
  );
}

export function parseDash(xmlText, baseUrl) {
  const doc = new DOMParser().parseFromString(xmlText, 'application/xml');
  if (doc.querySelector('parsererror')) throw new Error('MPD 解析失败');
  const mpd = doc.documentElement;
  const mpdDuration = parseIsoDuration(mpd.getAttribute('mediaPresentationDuration'));
  const isLive = (mpd.getAttribute('type') || 'static').toLowerCase() === 'dynamic';
  const variants = [];
  const audios = [];
  const subtitles = [];

  for (const period of Array.from(doc.getElementsByTagName('Period'))) {
    const periodDuration = parseIsoDuration(period.getAttribute('duration')) || mpdDuration;
    for (const aset of Array.from(period.getElementsByTagName('AdaptationSet'))) {
      const mime = (aset.getAttribute('mimeType') || '').toLowerCase();
      const ctype = (aset.getAttribute('contentType') || '').toLowerCase();
      const lang = aset.getAttribute('lang') || '';
      for (const rep of Array.from(aset.getElementsByTagName('Representation'))) {
        const repMime = (rep.getAttribute('mimeType') || mime).toLowerCase();
        const width = Number(rep.getAttribute('width') || aset.getAttribute('width')) || null;
        const height = Number(rep.getAttribute('height') || aset.getAttribute('height')) || null;
        const bandwidth = Number(rep.getAttribute('bandwidth') || aset.getAttribute('bandwidth')) || null;
        const fr = rep.getAttribute('frameRate') || aset.getAttribute('frameRate') || '';
        let fps = null;
        if (fr) {
          const [a, b] = fr.split('/').map(Number);
          fps = b ? a / b : a;
        }
        const isVideo = ctype === 'video' || repMime.startsWith('video') || (width && height);
        const isAudio = ctype === 'audio' || repMime.startsWith('audio');
        const isText = ctype === 'text' || /ttml|vtt|stpp/.test(repMime);
        const item = {
          kind: isVideo ? 'video' : isAudio ? 'audio' : isText ? 'subtitle' : 'other',
          width,
          height,
          resolution: width && height ? `${width}x${height}` : '',
          bandwidth,
          frameRate: fps,
          codecs: rep.getAttribute('codecs') || aset.getAttribute('codecs') || '',
          language: lang,
          name: rep.getAttribute('id') || '',
          uri: baseUrl,
          duration: periodDuration,
          segments: null,
          live: isLive,
          sizeEstimate: bandwidth && periodDuration ? Math.round((bandwidth / 8) * periodDuration) : null,
        };
        if (isVideo) variants.push(item);
        else if (isAudio) audios.push(item);
        else if (isText) subtitles.push(item);
      }
    }
  }
  variants.sort((a, b) => (b.height || 0) - (a.height || 0) || (b.bandwidth || 0) - (a.bandwidth || 0));
  return { variants, audios, subtitles, duration: mpdDuration, live: isLive };
}

export function formatDuration(seconds) {
  if (!seconds || !isFinite(seconds)) return '--:--';
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

export function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '';
  const units = ['B', 'KB', 'MB', 'GB'];
  let v = bytes;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function formatBitrate(bps) {
  if (!bps) return '';
  return bps >= 1e6 ? `${(bps / 1e6).toFixed(2)} Mbps` : `${Math.round(bps / 1000)} Kbps`;
}

export function resolutionLabel(v) {
  if (!v) return '原始';
  const h = v.height;
  if (h) {
    const map = { 2160: '4K', 1440: '2K', 1080: '1080P', 720: '720P', 480: '480P', 360: '360P', 240: '240P' };
    return map[h] || `${h}P`;
  }
  return v.resolution || '原始';
}

export function codecLabel(codecs) {
  if (!codecs) return '';
  const c = codecs.toLowerCase();
  if (/hvc1|hev1/.test(c)) return 'HEVC';
  if (c.includes('av01')) return 'AV1';
  if (c.includes('vp09') || c.includes('vp9')) return 'VP9';
  if (c.includes('avc1')) return 'H.264';
  if (c.includes('mp4a')) return 'AAC';
  if (c.includes('ec-3') || c.includes('ac-3')) return 'AC3';
  return codecs.split(',')[0].toUpperCase();
}
