let captions = [];
let visible = true;
let overlay;
let activeIndex = -1;
let ticker;

function ensureOverlay() {
  if (overlay) return overlay;
  overlay = document.createElement('div');
  overlay.id = 'tubesub-zh-overlay';
  overlay.innerHTML = '<span class="tubesub-line"></span><span class="tubesub-original"></span>';
  document.documentElement.appendChild(overlay);
  return overlay;
}

function getVideo() {
  return document.querySelector('video.html5-main-video') || document.querySelector('video');
}

function findCaptionIndex(time) {
  let lo = 0, hi = captions.length - 1;
  while (lo <= hi) {
    const mid = Math.floor((lo + hi) / 2);
    const c = captions[mid];
    if (time < c.start) hi = mid - 1;
    else if (time > c.end) lo = mid + 1;
    else return mid;
  }
  return -1;
}

function renderCaption(caption) {
  ensureOverlay();
  const zh = overlay.querySelector('.tubesub-line');
  const original = overlay.querySelector('.tubesub-original');
  if (!caption) {
    zh.textContent = '';
    original.textContent = '';
    overlay.classList.remove('tubesub-visible');
    return;
  }
  zh.textContent = caption.text || '';
  original.textContent = caption.original || '';
  original.style.display = caption.original ? 'block' : 'none';
  overlay.classList.toggle('tubesub-visible', visible);
}

function tick() {
  const video = getVideo();
  if (!video || !captions.length) return;
  const idx = findCaptionIndex(video.currentTime);
  if (idx !== activeIndex) {
    activeIndex = idx;
    renderCaption(idx >= 0 ? captions[idx] : null);
  }
}

function startTicker() {
  if (ticker) clearInterval(ticker);
  ticker = setInterval(tick, 180);
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === 'PREPARE_OVERLAY') {
    ensureOverlay();
    startTicker();
    sendResponse({ ok: true });
    return true;
  }
  if (message.type === 'LOAD_CAPTIONS') {
    captions = (message.payload.items || [])
      .filter(c => Number.isFinite(c.start) && Number.isFinite(c.end))
      .sort((a, b) => a.start - b.start);
    activeIndex = -1;
    visible = true;
    ensureOverlay().classList.add('tubesub-visible');
    startTicker();
    tick();
    sendResponse({ ok: true, count: captions.length });
    return true;
  }
  if (message.type === 'TOGGLE_OVERLAY') {
    visible = !visible;
    ensureOverlay().classList.toggle('tubesub-visible', visible && activeIndex >= 0);
    sendResponse({ ok: true, visible });
    return true;
  }
});

ensureOverlay();
startTicker();
