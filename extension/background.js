const BACKEND_URL = 'http://127.0.0.1:8766';

function getVideoId(url) {
  try { return new URL(url).searchParams.get('v'); } catch { return null; }
}

async function getActiveYoutubeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !tab.url?.startsWith('https://www.youtube.com/watch')) {
    throw new Error('目前分頁不是 YouTube 影片頁');
  }
  return tab;
}

async function injectContentScript(tabId) {
  // 支援兩種 Load unpacked 方式：專案根目錄、或 extension/ 子目錄。
  const candidates = [
    { js: 'content.js', css: 'content.css' },
    { js: 'extension/content.js', css: 'extension/content.css' }
  ];

  let lastError;
  for (const candidate of candidates) {
    try {
      await chrome.scripting.insertCSS({ target: { tabId }, files: [candidate.css] });
      await chrome.scripting.executeScript({ target: { tabId }, files: [candidate.js] });
      return;
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error('content script injection failed');
}

async function sendToTab(tabId, message) {
  try {
    return await chrome.tabs.sendMessage(tabId, message);
  } catch (firstError) {
    try {
      await injectContentScript(tabId);
      await new Promise(resolve => setTimeout(resolve, 150));
      return await chrome.tabs.sendMessage(tabId, message);
    } catch (secondError) {
      throw new Error(`無法連到 content script，已嘗試自動注入仍失敗：${secondError.message || firstError.message}`);
    }
  }
}

async function fetchSubtitles(tab, opts) {
  const videoId = getVideoId(tab.url);
  if (!videoId) throw new Error('找不到 video id');
  const cacheKey = `captions:${videoId}:${opts.targetLang}:${opts.bilingual ? 'bi' : 'zh'}:${opts.forceWhisper ? 'whisper' : 'auto'}`;

  if (!opts.forceRefresh) {
    const cached = await chrome.storage.local.get(cacheKey);
    if (cached[cacheKey]?.items?.length) {
      return { ...cached[cacheKey], source: 'extension-cache' };
    }
  }

  const res = await fetch(`${BACKEND_URL}/api/subtitles`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      url: tab.url,
      target_lang: opts.targetLang,
      bilingual: opts.bilingual,
      force_refresh: opts.forceRefresh,
      force_whisper: opts.forceWhisper,
      source_lang: opts.forceWhisper ? 'ja' : null
    })
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`backend ${res.status}: ${text.slice(0, 300)}`);
  }
  const payload = await res.json();
  if (!payload.items?.length) throw new Error('backend 沒有回傳字幕');
  await chrome.storage.local.set({ [cacheKey]: payload });
  return payload;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    if (message.type === 'GENERATE_SUBTITLES') {
      const tab = await getActiveYoutubeTab();
      await sendToTab(tab.id, { type: 'PREPARE_OVERLAY' });
      const subtitles = await fetchSubtitles(tab, message);
      await sendToTab(tab.id, { type: 'LOAD_CAPTIONS', payload: subtitles });
      sendResponse({ ok: true, count: subtitles.items.length, source: subtitles.source || 'backend' });
      return;
    }

    if (message.type === 'TOGGLE_SUBTITLES') {
      const tab = await getActiveYoutubeTab();
      const result = await sendToTab(tab.id, { type: 'TOGGLE_OVERLAY' });
      sendResponse({ ok: true, visible: result?.visible });
      return;
    }

    sendResponse({ ok: false, error: `unknown message: ${message.type}` });
  })().catch(error => sendResponse({ ok: false, error: error.message }));
  return true;
});
