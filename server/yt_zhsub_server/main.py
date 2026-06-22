import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from youtube_transcript_api import NoTranscriptFound, TranscriptsDisabled, YouTubeTranscriptApi

load_dotenv()

APP_DIR = Path(__file__).resolve().parents[1]
CACHE_DIR = APP_DIR / "cache"
AUDIO_DIR = CACHE_DIR / "audio"
TRANSCRIPT_DIR = CACHE_DIR / "transcripts"
for directory in (AUDIO_DIR, TRANSCRIPT_DIR):
    directory.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="TubeSub ZH Local Backend", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["chrome-extension://*", "http://localhost", "http://127.0.0.1"],
    allow_origin_regex=r"chrome-extension://.*",
    allow_methods=["*"],
    allow_headers=["*"],
)


class SubtitleRequest(BaseModel):
    url: str
    target_lang: str = Field(default="zh-TW")
    bilingual: bool = True
    force_refresh: bool = False
    force_whisper: bool = False
    source_lang: str | None = None


class CaptionItem(BaseModel):
    start: float
    end: float
    text: str
    original: str | None = None


class SubtitleResponse(BaseModel):
    video_id: str
    source: str
    language: str
    items: list[CaptionItem]


VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})")
MUSIC_TAGS = {"[Music]", "[Applause]", "[音樂]", "[拍手]"}


def extract_video_id(url: str) -> str:
    match = VIDEO_ID_RE.search(url)
    if not match:
        raise HTTPException(status_code=400, detail="Cannot extract YouTube video id")
    return match.group(1)


def normalize_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text.replace("\n", " ")).strip()


def pick_transcript(video_id: str):
    transcripts = YouTubeTranscriptApi.list_transcripts(video_id)
    # Wayne 主要需求是日文；先拿日文，沒有才退到英文/韓文/歐語系。
    preferred = ["ja", "ja-JP", "en", "en-US", "en-GB", "ko", "de", "fr", "es", "it", "pt"]
    for lang in preferred:
        try:
            return transcripts.find_transcript([lang]), f"youtube-transcript:{lang}"
        except NoTranscriptFound:
            pass
    for transcript in transcripts:
        if not transcript.language_code.startswith("zh"):
            return transcript, f"youtube-transcript:{transcript.language_code}"
    raise NoTranscriptFound(video_id, preferred, transcripts)


@lru_cache(maxsize=128)
def fetch_youtube_transcript(video_id: str) -> tuple[str, tuple[dict[str, Any], ...]]:
    transcript, source = pick_transcript(video_id)
    raw_items = transcript.fetch()
    items = []
    for item in raw_items:
        text = normalize_text(item.get("text", ""))
        if not text or text in MUSIC_TAGS:
            continue
        start = float(item["start"])
        duration = max(float(item.get("duration", 1.5)), 0.4)
        items.append({"start": start, "end": start + duration, "original": text})
    return source, tuple(items)


def download_audio(url: str, video_id: str, force_refresh: bool = False) -> Path:
    audio_path = AUDIO_DIR / f"{video_id}.m4a"
    if audio_path.exists() and audio_path.stat().st_size > 0 and not force_refresh:
        return audio_path

    try:
        import yt_dlp
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="yt-dlp is not installed. Run: uv pip install -r requirements.txt") from exc

    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(AUDIO_DIR / f"{video_id}.%(ext)s"),
        "quiet": True,
        "noplaylist": True,
        "overwrites": True,
        "retries": 3,
        "fragment_retries": 3,
    }
    cookie_file = os.getenv("YTDLP_COOKIE_FILE")
    if cookie_file:
        ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            downloaded = Path(ydl.prepare_filename(info))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"yt-dlp failed: {exc}") from exc

    if downloaded.exists():
        if downloaded != audio_path:
            audio_path = downloaded
        return audio_path

    candidates = sorted(AUDIO_DIR.glob(f"{video_id}.*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        return candidates[0]
    raise HTTPException(status_code=502, detail="yt-dlp finished but audio file was not found")


def transcribe_with_whisper(url: str, video_id: str, source_lang: str | None, force_refresh: bool) -> tuple[str, tuple[dict[str, Any], ...]]:
    cache_path = TRANSCRIPT_DIR / f"{video_id}.whisper.json"
    if cache_path.exists() and not force_refresh:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data["source"], tuple(data["items"])

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="faster-whisper is not installed. Run: uv pip install -r requirements.txt") from exc

    audio_path = download_audio(url, video_id, force_refresh=force_refresh)
    model_name = os.getenv("WHISPER_MODEL", "small")
    compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
    device = os.getenv("WHISPER_DEVICE", "cpu")

    try:
        model = WhisperModel(model_name, device=device, compute_type=compute_type)
        segments, info = model.transcribe(
            str(audio_path),
            language=source_lang,
            vad_filter=True,
            beam_size=5,
        )
        items: list[dict[str, Any]] = []
        for segment in segments:
            text = normalize_text(segment.text)
            if not text or text in MUSIC_TAGS:
                continue
            items.append({"start": float(segment.start), "end": float(segment.end), "original": text})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Whisper transcription failed: {exc}") from exc

    source = f"whisper:{getattr(info, 'language', source_lang or 'auto')}:{model_name}"
    cache_path.write_text(json.dumps({"source": source, "items": items}, ensure_ascii=False), encoding="utf-8")
    return source, tuple(items)


def fetch_source_items(req: SubtitleRequest, video_id: str) -> tuple[str, tuple[dict[str, Any], ...]]:
    if not req.force_whisper:
        try:
            return fetch_youtube_transcript(video_id)
        except (TranscriptsDisabled, NoTranscriptFound):
            pass
        except Exception:
            # Transcript API can fail for age/region/cookie issues; personal-use tool should still try Whisper.
            pass
    return transcribe_with_whisper(req.url, video_id, req.source_lang, req.force_refresh)


def chunk_items(items: list[dict[str, Any]], max_chars: int = 4500) -> list[list[dict[str, Any]]]:
    chunks, current, size = [], [], 0
    for item in items:
        n = len(item["original"])
        if current and size + n > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(item)
        size += n
    if current:
        chunks.append(current)
    return chunks


def parse_json_array(content: str) -> list[dict[str, Any]]:
    content = content.strip()
    content = content.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start = content.find("[")
    end = content.rfind("]")
    if start >= 0 and end >= start:
        content = content[start : end + 1]
    return json.loads(content)


def translate_with_openai(items: list[dict[str, Any]], target_lang: str) -> list[str]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return [f"（未設定 OPENAI_API_KEY）{item['original']}" for item in items]

    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    translated: list[str] = []
    label = "繁體中文" if target_lang == "zh-TW" else "簡體中文"

    for chunk in chunk_items(items):
        payload = [{"i": idx, "text": item["original"]} for idx, item in enumerate(chunk)]
        prompt = (
            f"你是專業影音字幕翻譯。請把下列 YouTube 字幕翻成{label}。"
            "來源可能是日文、英文或 Whisper 自動轉錄。要求：自然口語、短句、適合字幕閱讀；"
            "若來源是日文，請保留語氣但不要硬逐字；不要加入解釋；保留序號 i；"
            "輸出 JSON array，每個元素格式為 {\"i\": number, \"text\": string}。\n\n"
            f"字幕：{json.dumps(payload, ensure_ascii=False)}"
        )
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        content = response.choices[0].message.content or "[]"
        data = parse_json_array(content)
        by_i = {int(row["i"]): normalize_text(row["text"]) for row in data if "i" in row and "text" in row}
        translated.extend(by_i.get(i, chunk[i]["original"]) for i in range(len(chunk)))
    return translated


@app.get("/health")
def health():
    return {
        "ok": True,
        "service": "TubeSub ZH Local Backend",
        "version": "0.2.0",
        "whisper_model": os.getenv("WHISPER_MODEL", "small"),
    }


@app.post("/api/subtitles", response_model=SubtitleResponse)
def subtitles(req: SubtitleRequest):
    video_id = extract_video_id(req.url)
    source, source_tuple = fetch_source_items(req, video_id)
    source_items = list(source_tuple)
    if not source_items:
        raise HTTPException(status_code=404, detail="Transcript is empty")

    translated = translate_with_openai(source_items, req.target_lang)
    items: list[CaptionItem] = []
    for item, zh in zip(source_items, translated):
        items.append(
            CaptionItem(
                start=item["start"],
                end=item["end"],
                text=zh,
                original=item["original"] if req.bilingual else None,
            )
        )
    return SubtitleResponse(video_id=video_id, source=source, language=req.target_lang, items=items)
