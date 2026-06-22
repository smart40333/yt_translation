# TubeSub ZH - Personal YouTube Chinese Subtitle Overlay

個人用 Chrome Extension：在 YouTube 影片上疊加繁體中文字幕。

目前已支援：

1. Chrome Extension 注入 YouTube overlay。
2. Popup 按「產生 / 載入中文字幕」。
3. Extension 呼叫本機 backend：`http://127.0.0.1:8766/api/subtitles`。
4. Backend 優先抓 YouTube 既有非中文字幕 transcript。
5. 語言優先順序：日文 `ja` 優先，其次英文、韓文、德文、法文、西文等。
6. 沒有字幕時，自動 fallback：`yt-dlp` 下載音訊 + `faster-whisper` 聽寫 + OpenAI 翻譯。
7. 有 OpenAI API key 時翻成繁體中文；目前已從 LineBot 專案 `.env` 複製到本專案 `server/.env`。

## 1. 啟動本機 backend

```bash
cd /mnt/d/Claude_Code/Hermes/yt-zh-sub-extension/server
source .venv-uv/bin/activate
python run_server.py
```

如果你要重裝依賴：

```bash
cd /mnt/d/Claude_Code/Hermes/yt-zh-sub-extension/server
uv venv .venv-uv
source .venv-uv/bin/activate
uv pip install -r requirements.txt
```

健康檢查：

```bash
curl http://127.0.0.1:8766/health
```

應回傳類似：

```json
{"ok":true,"service":"TubeSub ZH Local Backend","version":"0.2.0","whisper_model":"small"}
```

## 2. 安裝 Chrome Extension

如果修改過 extension 檔案，請到 `chrome://extensions/` 按 TubeSub ZH 卡片上的 reload 圖示，然後重新整理 YouTube 影片頁。

先前載入錯誤是因為選到專案根目錄但根目錄沒有 manifest。現在已補上根目錄 manifest，所以兩種選法都可以：

推薦直接選：

```text
D:\Claude_Code\Hermes\yt-zh-sub-extension
```

也可以選舊路徑：

```text
D:\Claude_Code\Hermes\yt-zh-sub-extension\extension
```

Chrome 操作：

1. 開 Chrome：`chrome://extensions/`
2. 打開右上角 Developer mode
3. 點 `Load unpacked`
4. 選上面的資料夾

## 3. 使用方式

1. 開一個 YouTube 影片頁。
2. 點 Chrome toolbar 的 `TubeSub ZH`。
3. 點「產生 / 載入中文字幕」。
4. 字幕會 overlay 在影片下方。
5. 點「顯示 / 隱藏字幕」可切換。
6. 如果你想強制測沒有字幕的流程，勾「強制聽寫音訊（跳過 YouTube 字幕）」。

## 4. Backend API contract

Request:

```json
POST /api/subtitles
{
  "url": "https://www.youtube.com/watch?v=...",
  "target_lang": "zh-TW",
  "bilingual": true,
  "force_refresh": false,
  "force_whisper": false,
  "source_lang": null
}
```

Response:

```json
{
  "video_id": "...",
  "source": "youtube-transcript:ja",
  "language": "zh-TW",
  "items": [
    {"start": 1.2, "end": 4.5, "text": "中文字幕", "original": "元の字幕"}
  ]
}
```

Whisper fallback 的 source 會長這樣：

```text
whisper:ja:small
```

## 5. 設定

`server/.env`：

```bash
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini

# 可選：Whisper 模型，越大越準但越慢
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8

# 可選：如果 YouTube 影片需要登入/cookie
YTDLP_COOKIE_FILE=/path/to/cookies.txt
```

## 6. 注意

- 第一次使用 Whisper fallback 會下載 Whisper 模型，會比較久。
- 沒有字幕的影片要先下載音訊，所以第一次處理會慢。
- 目前是個人使用版，沒有做多人 queue；同時處理多支長影片可能會卡。
