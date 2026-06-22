const statusEl = document.getElementById('status');
const generateBtn = document.getElementById('generate');
const toggleBtn = document.getElementById('toggle');

function setStatus(text) { statusEl.textContent = text; }

async function sendToBackground(message) {
  return await chrome.runtime.sendMessage(message);
}

generateBtn.addEventListener('click', async () => {
  generateBtn.disabled = true;
  setStatus('處理中：呼叫本機 backend 產生字幕...');
  try {
    const response = await sendToBackground({
      type: 'GENERATE_SUBTITLES',
      targetLang: document.getElementById('targetLang').value,
      bilingual: document.getElementById('bilingual').checked,
      forceRefresh: document.getElementById('forceRefresh').checked,
      forceWhisper: document.getElementById('forceWhisper').checked
    });
    if (!response?.ok) throw new Error(response?.error || 'unknown error');
    setStatus(`完成：已載入 ${response.count} 段字幕。\n來源：${response.source}`);
  } catch (error) {
    setStatus(`失敗：${error.message}\n請確認 server 已啟動：http://127.0.0.1:8766/health`);
  } finally {
    generateBtn.disabled = false;
  }
});

toggleBtn.addEventListener('click', async () => {
  try {
    const response = await sendToBackground({ type: 'TOGGLE_SUBTITLES' });
    if (!response?.ok) throw new Error(response?.error || 'toggle failed');
    setStatus(response.visible ? '字幕：顯示中' : '字幕：已隱藏');
  } catch (error) {
    setStatus(`切換失敗：${error.message}`);
  }
});
