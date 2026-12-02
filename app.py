import os
import hashlib
from pathlib import Path
from typing import Any


def _load_env_file(path: str | Path) -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    try:
        content = env_path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    for raw_line in content:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or key in os.environ:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ[key] = value


_load_env_file(Path(__file__).resolve().parent / ".env")
from studio.provider_credentials import load_openai_key_file
load_openai_key_file()

if "CUDA_VISIBLE_DEVICES" not in os.environ:
    os.environ["CUDA_VISIBLE_DEVICES"] = os.getenv("LAZYEDIT_CUDA_VISIBLE_DEVICES", "0")


def _resolve_autocut_gpu_id() -> int:
    requested = (
        os.getenv("LAZYEDIT_WHISPER_GPU_ID")
        or os.getenv("LAZYEDIT_CUDA_VISIBLE_DEVICES")
        or os.getenv("CUDA_VISIBLE_DEVICES")
        or "0"
    )
    first = str(requested).split(",")[0].strip()
    try:
        return int(first)
    except (TypeError, ValueError):
        return 0


from lazyedit.openai_version_check import OpenAI
from lazyedit.openai_request_json import OpenAIRequestJSONBase
from lazyedit.publish_dispatch import find_uncertain_dispatch_receipt
from config import UPLOAD_FOLDER, PORT, AUTOPUBLISH_URL, AUTOPUBLISH_TIMEOUT



import shlex
import asyncio
import threading
import subprocess
import socket
import time
from urllib.parse import urlparse, urlencode

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
import tornado.ioloop
import tornado.web
from tornado import gen
import tornado.autoreload
from tornado.concurrent import run_on_executor
import tornado.httpclient


import zipfile  # for creating zip files

from lazyedit.autocut_processor import AutocutProcessor

from lazyedit.subtitle_metadata import Subtitle2Metadata
from lazyedit.words_card import VideoAddWordsCard, overlay_word_card_on_cover
from lazyedit.subtitle_translate import SubtitlesTranslator
from lazyedit.languages import LANGUAGES, TO_LANGUAGE_CODE
from lazyedit.subtitle_languages import (
    SubtitleLanguageError, normalize_subtitle_languages, resolve_subtitle_language,
    require_subtitle_language, subtitle_language, subtitle_language_family,
    subtitle_languages_from_options,
)
from lazyedit.video_prompt_generator import VideoPromptGenerator
from lazyedit.venice_a2e import (
    VenicePromptGenerator,
    AUDIO_EXTENSIONS,
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    A2EClient,
    run_venice_a2e_audio,
    run_venice_a2e_image,
    run_venice_a2e_pipeline,
    run_venice_a2e_wan_pipeline,
    run_venice_a2e_wan_video,
    run_venice_a2e_video,
)
from lazyedit.venice_video import VeniceVideoClient, poll_venice_video
from lazyedit.utils import find_font_size
from lazyedit.video_captioner import VideoCaptioner
from lazyedit.chinese_simplify import convert_items_to_simplified, convert_traditional_to_simplified
from lazyedit.music_publish import package_music_publish, post_music_package_to_autopublish
from lazyedit.pipeline_progress import PipelineProgress
from lazyedit.portrait_blurfill import (
    DEFAULT_PORTRAIT_BLURFILL,
    apply_portrait_blurfill,
    is_portrait_blurfill_enabled,
    resolve_portrait_blurfill_for_source,
    sanitize_portrait_blurfill,
)
from lazyedit.publish_categories import apply_publish_category
from lazyedit.local_delivery import local_package_params
from lazyedit.autopublish_attention import (
    find_remote_attention_artifact,
    same_origin_attention_url,
    sanitize_remote_attention,
)
from lazyedit.subtitles_burner import BurnSlotConfig, burn_video_with_slots

from pprint import pprint
import json5
import json

import subprocess
from urllib.parse import quote
import re

import cjkwrap
from moviepy.editor import VideoFileClip

import requests
import base64
import os
import subprocess

import cv2
import subprocess
import os
from PIL import Image, ImageDraw, ImageFont

import os
import subprocess
import traceback  # Import traceback for detailed error logging


import json
from datetime import datetime, timedelta

import shutil
import glob

from lingua import Language, LanguageDetectorBuilder

import os

from moviepy.editor import VideoFileClip
import moviepy.editor as mp

from lazyedit.handbrake import preprocess_video
from lazyedit.video_utils import preprocess_if_needed
from lazyedit import db as ldb
from lazyedit.plugins.languages import list_languages
from agi.video_providers import VideoRequest, get_video_provider, is_sora_model, normalize_video_model
from agi.veo_requests import create_veo_video_and_download


GRAMMAR_PALETTE_DIR = os.path.join(
    os.path.dirname(__file__),
    "lazyedit",
    "templates",
    "grammar_palettes",
)
METADATA_TEMPLATE_DIR = os.path.join(
    os.path.dirname(__file__),
    "lazyedit",
    "templates",
)
METADATA_TEMPLATE_MAP = {
    "zh": "metadata_zh",
    "en": "metadata_en",
    "ja": "metadata_ja",
}
VIDEO_PROMPT_TEMPLATE_DIR = os.path.join(METADATA_TEMPLATE_DIR, "video_prompt")
VIDEO_SPEC_TEMPLATE_DIR = os.path.join(METADATA_TEMPLATE_DIR, "video_spec")
SUBTITLE_POLISH_TEMPLATE_DIR = os.path.join(METADATA_TEMPLATE_DIR, "subtitle_polish")
PROMPT_TEMPLATE_DIR = os.path.join(UPLOAD_FOLDER, "prompt_templates")
VENICE_A2E_TEMPLATE_DIR = os.path.join(METADATA_TEMPLATE_DIR, "venice_a2e")
VENICE_WAN_TEMPLATE_DIR = os.path.join(METADATA_TEMPLATE_DIR, "venice_wan")
PROMPT_TEMPLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "original_prompt": {"type": "string"},
        "moderated_prompt": {"type": "string"},
        "status": {"type": "string", "enum": ["allowed", "rewritten", "blocked"]},
        "model": {"type": "string"},
        "size": {"type": "string"},
        "seconds": {"type": "integer"},
        "timestamp": {"type": "string"},
        "moderation": {"type": "object"},
    },
    "required": ["original_prompt", "status", "timestamp"],
}

DEFAULT_TRANSLATION_STYLE = {
    "outlineEnabled": True,
    "shadowEnabled": True,
    "outlineThickness": 10.0,
    "outlineStrength": 0.85,
    "outlineColor": "#000000",
    "paletteMode": "base",
    "bgColor": "#000000",
    "bgOpacity": 0.5,
}
DEFAULT_TRANSLATION_LANGUAGES = ["ja", "en", "zh-Hant"]
DEFAULT_SUBTITLE_POLISH = {
    "notes": "",
}
DEEPSEEK_FLASH_MODEL = "deepseek-v4-flash"
DEEPSEEK_PRO_MODEL = "deepseek-v4-pro"
DEFAULT_AI_MODEL_SETTINGS = {
    "defaultProvider": "deepseek",
    "defaultModel": DEEPSEEK_FLASH_MODEL,
    "translationProvider": "deepseek",
    "translationModel": DEEPSEEK_FLASH_MODEL,
    "correctionProvider": "deepseek",
    "correctionModel": DEEPSEEK_PRO_MODEL,
    "correctionFallbackModel": DEEPSEEK_FLASH_MODEL,
    "correctionMaxRetries": 1,
}
PUBLISH_PLATFORM_KEYS = [
    "douyin",
    "xiaohongshu",
    "shipinhao",
    "bilibili",
    "youtube",
    "instagram",
]
DEFAULT_PUBLISH_PLATFORMS = {
    "douyin": False,
    "xiaohongshu": True,
    "shipinhao": True,
    "bilibili": False,
    "youtube": True,
    "instagram": True,
}
DEFAULT_PUBLISH_OPTIONS = {
    "burnSubtitles": True,
    "usePolishedSubtitles": True,
    "useCorrectionPromptForMetadata": True,
    "subtitleSourceVersion": "polished",
    "publicationMode": "override",
    "publicationSessionId": None,
}
DEFAULT_VIDEO_PROMPT_SPEC = {
    "autoTitle": False,
    "title": "Epic Vision",
    "subject": "A fictional protagonist in a vast imagined world",
    "action": "They confront a revelation that changes their journey",
    "environment": "An epic, timeless setting (mythic history or distant planet) with sweeping scale",
    "camera": "Cinematic movement that reveals scale and detail",
    "lighting": "Atmospheric, dramatic lighting with soft volumetric depth",
    "mood": "Epic, awe-inspiring, contemplative",
    "style": "Cinematic, richly detailed, timeless tone",
    "model": "sora-2",
    "aspectRatio": "9:16",
    "durationSeconds": "12",
    "audioLanguage": "auto",
    "sceneCount": "",
    "spokenWords": "Include a short original philosophical line of dialogue.",
    "extraRequirements": "Let the model invent distinct moments and symbolism while keeping a coherent arc.",
    "negative": "no text, no logos, no gore, no real people",
}
DEFAULT_VIDEO_PROMPT_HISTORY = {
    "title": [],
    "subject": [],
    "action": [],
    "environment": [],
    "camera": [],
    "lighting": [],
    "mood": [],
    "style": [],
    "model": [],
    "audioLanguage": [],
    "sceneCount": [],
    "spokenWords": [],
    "extraRequirements": [],
    "negative": [],
}
DEFAULT_BURN_LAYOUT = {
    "heightRatio": 0.5,
    "rows": 4,
    "cols": 1,
    "liftRatio": 0.1,
    "liftSlots": 0,
    "rubySpacing": 0.1,
    "fontScale": 1.0,
    "fontBold": True,
    "fontColor": "#FFFFFF",
    "outlineBold": True,
    "outlineColor": "#000000",
    "portraitBlurFill": DEFAULT_PORTRAIT_BLURFILL.copy(),
    "slots": [
        {
            "slot": 1,
            "language": "en",
            "romaji": True,
            "pinyin": True,
            "ipa": True,
            "jyutping": False,
            "romaja": False,
            "arabicTranslit": False,
        },
        {
            "slot": 2,
            "language": "ja",
            "romaji": True,
            "pinyin": True,
            "ipa": True,
            "jyutping": False,
            "romaja": False,
            "arabicTranslit": False,
        },
        {
            "slot": 3,
            "language": "zh-Hant",
            "romaji": True,
            "pinyin": True,
            "ipa": True,
            "jyutping": False,
            "romaja": False,
            "arabicTranslit": False,
        },
        {
            "slot": 4,
            "language": "fr",
            "romaji": True,
            "pinyin": True,
            "ipa": True,
            "jyutping": False,
            "romaja": False,
            "arabicTranslit": False,
        },
    ]
}

DEFAULT_VENICE_A2E_SETTINGS = {
    "engine": "wan",
    "aspect_ratio": "9:16",
    "video_time": "10",
    "audio_language": "auto",
    "venice_model": "venice-uncensored",
    "negative_prompt": "blurry, low quality, chaotic, deformed, watermark, bad anatomy, shaky camera view point",
    "wan_model": "wan2.6-i2v",
    "wan_resolution": "720p",
    "wan_audio": True,
    "wan_duration": "10",
    "veo_model": "veo3.1-pro",
    "veo_aspect_ratio": "9:16",
    "veo_seconds": "8",
}

DEFAULT_VENICE_WAN_SETTINGS = {
    "model": "wan-2.6-text-to-video",
    "aspect_ratio": "9:16",
    "duration": "5",
    "resolution": "1080p",
    "audio": "on",
}
DEFAULT_LOGO_SETTINGS = {
    "logoPath": None,
    "logoUrl": None,
    "heightRatio": 0.1,
    "position": "top-right",
    "bgOpacity": 0.5,
    "bgShape": "circle",
    "enabled": True,
}

BURN_EXECUTOR = ThreadPoolExecutor(max_workers=1)
PROXY_EXECUTOR = ThreadPoolExecutor(max_workers=1)
_DEFAULT_BG_WORKERS = max(8, min(32, (os.cpu_count() or 4) * 2))
_BG_WORKERS = int(os.getenv("LAZYEDIT_BACKGROUND_WORKERS", str(_DEFAULT_BG_WORKERS)))
BACKGROUND_EXECUTOR = ThreadPoolExecutor(max_workers=_BG_WORKERS)
BURN_STATE_LOCK = threading.Lock()
ACTIVE_BURN_FUTURES: dict[int, Any] = {}
PROXY_STATE_LOCK = threading.Lock()
QUEUED_PREVIEW_VIDEO_IDS: set[int] = set()
PROBING_PREVIEW_VIDEO_IDS: set[int] = set()
PREVIEW_BACKFILL_LOCK = threading.Lock()
PREVIEW_BACKFILL_STARTED = False
PUBLISH_WORKER_LOCK = threading.Lock()
PUBLISH_WORKER_WAKE_EVENT = threading.Event()
PUBLISH_WORKER_STARTED = False
PUBLISH_PROCESS_TIMEOUT = int(os.getenv("LAZYEDIT_PUBLISH_PROCESS_TIMEOUT", str(6 * 60 * 60)))
PUBLISH_QUEUE_HISTORY_LIMIT = int(os.getenv("LAZYEDIT_PUBLISH_QUEUE_HISTORY_LIMIT", "80"))
PUBLISH_REMOTE_STALE_SECONDS = int(os.getenv("LAZYEDIT_PUBLISH_REMOTE_STALE_SECONDS", str(6 * 60 * 60)))


async def run_blocking(func, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        BACKGROUND_EXECUTOR,
        lambda: func(*args, **kwargs),
    )


def _is_burn_future_active(burn_id: int) -> bool:
    with BURN_STATE_LOCK:
        # Presence in this registry is the lifecycle signal.  A Future becomes
        # ``done`` before its callbacks finish, so checking ``future.done()``
        # creates a small window where status polling can falsely recover a
        # successfully finishing burn as stale.
        return burn_id in ACTIVE_BURN_FUTURES


def _get_latest_subtitle_burn_with_recovery(video_id: int, publication_session_id: int | None = None) -> tuple | None:
    row = ldb.get_latest_subtitle_burn(video_id, publication_session_id=publication_session_id)
    if not row:
        return None
    burn_id, status, _output_path, _progress, _config, error, _created_at = row
    if status != "processing" or _is_burn_future_active(burn_id):
        return row

    stale_error = error or "Stale burn state recovered after backend restart or worker crash"
    try:
        ldb.finalize_subtitle_burn(burn_id, "failed", None, stale_error, progress=0)
    except Exception:
        return row
    return ldb.get_latest_subtitle_burn(video_id, publication_session_id=publication_session_id)


def _forget_active_burn_future(burn_id: int) -> None:
    with BURN_STATE_LOCK:
        ACTIVE_BURN_FUTURES.pop(burn_id, None)


def _finalize_subtitle_burn_reliably(
    burn_id: int,
    status: str,
    output_path: str | None,
    error: str | None,
    *,
    progress: int,
    attempts: int = 4,
) -> None:
    """Persist a terminal burn state despite a short database interruption."""
    last_error: Exception | None = None
    for attempt in range(1, max(1, attempts) + 1):
        try:
            ldb.finalize_subtitle_burn(
                burn_id,
                status,
                output_path,
                error,
                progress=progress,
            )
            return
        except Exception as exc:
            last_error = exc
            if attempt >= attempts:
                break
            print(
                f"Subtitle burn {burn_id} finalization failed on attempt {attempt}; "
                f"retrying: {exc}"
            )
            time.sleep(min(2.0 * attempt, 5.0))
    if last_error is not None:
        raise last_error


def _track_active_burn_future(burn_id: int, future: Any) -> None:
    """Keep a burn active through terminal-state persistence and report crashes."""
    with BURN_STATE_LOCK:
        ACTIVE_BURN_FUTURES[burn_id] = future

    def _done(completed_future: Any) -> None:
        try:
            exception = completed_future.exception()
            if exception is not None:
                print(f"Subtitle burn worker {burn_id} crashed: {exception}")
                try:
                    _finalize_subtitle_burn_reliably(
                        burn_id,
                        "failed",
                        None,
                        str(exception),
                        progress=0,
                    )
                except Exception as finalize_exc:
                    print(f"Subtitle burn {burn_id} failure state could not be saved: {finalize_exc}")
        except Exception as exc:
            print(f"Subtitle burn worker {burn_id} completion check failed: {exc}")
        finally:
            _forget_active_burn_future(burn_id)

    future.add_done_callback(_done)


def _should_create_preview_proxy(file_path: str) -> bool:
    if not file_path:
        return False
    normalized_path = os.path.normpath(file_path).lower()
    legacy_preview_dirs = (
        os.path.join(UPLOAD_FOLDER, "venice_a2e").lower(),
        os.path.join(UPLOAD_FOLDER, "venice_wan").lower(),
    )
    if any(
        normalized_path == legacy_dir
        or normalized_path.startswith(f"{legacy_dir}{os.sep}")
        for legacy_dir in legacy_preview_dirs
    ):
        return True
    _, ext = os.path.splitext(file_path)
    ext = (ext or "").lower()
    if ext in {".mov"}:
        return True
    # Best-effort detection for HEVC/HDR in MP4/etc.
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,color_transfer",
                "-of",
                "json",
                file_path,
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
        payload = json.loads(probe.stdout.decode("utf-8", errors="replace") or "{}")
        streams = payload.get("streams") or []
        stream = streams[0] if streams else {}
        codec = str(stream.get("codec_name") or "").lower()
        transfer = str(stream.get("color_transfer") or "").lower()
        if codec in {"hevc", "h265"}:
            return True
        if transfer in {"smpte2084", "arib-std-b67"}:
            return True
    except Exception:
        pass
    return False


def _preview_proxy_path(video_id: int) -> str:
    proxies_dir = os.path.join(UPLOAD_FOLDER, "proxy_previews")
    os.makedirs(proxies_dir, exist_ok=True)
    return os.path.join(proxies_dir, f"video_{video_id}_proxy.mp4")


def _preview_poster_path(video_id: int) -> str:
    proxies_dir = os.path.join(UPLOAD_FOLDER, "proxy_previews")
    os.makedirs(proxies_dir, exist_ok=True)
    return os.path.join(proxies_dir, f"video_{video_id}_poster.jpg")


def _create_preview_proxy(video_id: int, input_path: str) -> str | None:
    if not input_path or not os.path.exists(input_path):
        return None
    output_path = _preview_proxy_path(video_id)

    try:
        if os.path.exists(output_path) and os.path.getmtime(output_path) >= os.path.getmtime(input_path):
            return output_path
    except Exception:
        pass

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path,
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        output_path,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_path


def _create_preview_poster(video_id: int, source_path: str) -> str | None:
    if not source_path or not os.path.exists(source_path):
        return None
    output_path = _preview_poster_path(video_id)

    try:
        if os.path.exists(output_path) and os.path.getmtime(output_path) >= os.path.getmtime(source_path):
            return output_path
    except Exception:
        pass

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        source_path,
        "-vf",
        "thumbnail,scale='min(720,iw)':-2",
        "-frames:v",
        "1",
        output_path,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_path


def _submit_preview_proxy(video_id: int, input_path: str, create_proxy: bool = True, create_poster: bool = True) -> None:
    if not input_path or not os.path.exists(input_path):
        return
    proxy_path = _preview_proxy_path(video_id)
    poster_path = _preview_poster_path(video_id)
    proxy_ready = False
    poster_ready = False

    if create_proxy:
        try:
            proxy_ready = os.path.exists(proxy_path) and os.path.getmtime(proxy_path) >= os.path.getmtime(input_path)
        except Exception:
            proxy_ready = False
    else:
        proxy_ready = True

    if create_poster:
        poster_source = proxy_path if os.path.exists(proxy_path) else input_path
        try:
            poster_ready = os.path.exists(poster_path) and os.path.getmtime(poster_path) >= os.path.getmtime(poster_source)
        except Exception:
            poster_ready = False
    else:
        poster_ready = True

    if proxy_ready and poster_ready:
        return

    with PROXY_STATE_LOCK:
        if video_id in QUEUED_PREVIEW_VIDEO_IDS:
            return
        QUEUED_PREVIEW_VIDEO_IDS.add(video_id)

    def _run() -> None:
        try:
            source_for_poster = input_path
            if create_proxy:
                proxy_result = _create_preview_proxy(video_id, input_path)
                if proxy_result and os.path.exists(proxy_result):
                    source_for_poster = proxy_result
            elif os.path.exists(proxy_path):
                source_for_poster = proxy_path
            if create_poster:
                _create_preview_poster(video_id, source_for_poster)
        except Exception as exc:
            print(f"Proxy transcode failed for video {video_id}: {exc}")
        finally:
            with PROXY_STATE_LOCK:
                QUEUED_PREVIEW_VIDEO_IDS.discard(video_id)

    PROXY_EXECUTOR.submit(_run)


def _enqueue_preview_proxy(video_id: int, input_path: str, needs_proxy: bool | None = None) -> None:
    if needs_proxy is None:
        needs_proxy = _should_create_preview_proxy(input_path)
    needs_poster = True
    poster_path = _preview_poster_path(video_id)
    poster_source = _preview_proxy_path(video_id) if os.path.exists(_preview_proxy_path(video_id)) else input_path
    try:
        needs_poster = not os.path.exists(poster_path) or os.path.getmtime(poster_path) < os.path.getmtime(poster_source)
    except Exception:
        needs_poster = True
    if not needs_proxy and not needs_poster:
        return
    _submit_preview_proxy(video_id, input_path, create_proxy=bool(needs_proxy), create_poster=needs_poster)


def _enqueue_preview_probe(video_id: int, input_path: str) -> None:
    """Probe preview requirements off the Tornado request thread."""
    if not input_path or not os.path.exists(input_path):
        return
    with PROXY_STATE_LOCK:
        if video_id in QUEUED_PREVIEW_VIDEO_IDS or video_id in PROBING_PREVIEW_VIDEO_IDS:
            return
        PROBING_PREVIEW_VIDEO_IDS.add(video_id)

    def _run() -> None:
        needs_proxy = False
        try:
            needs_proxy = _should_create_preview_proxy(input_path)
        finally:
            with PROXY_STATE_LOCK:
                PROBING_PREVIEW_VIDEO_IDS.discard(video_id)
        _enqueue_preview_proxy(video_id, input_path, needs_proxy=needs_proxy)

    PROXY_EXECUTOR.submit(_run)


def _preview_info_for_video(video_id: int, file_path: str | None, auto_enqueue: bool = False) -> dict[str, Any]:
    if not file_path:
        return {
            "preview_media_url": None,
            "preview_image_url": None,
            "needs_preview_proxy": False,
            "has_preview_proxy": False,
            "has_preview_image": False,
        }
    proxy_path = _preview_proxy_path(video_id)
    poster_path = _preview_poster_path(video_id)
    has_proxy = os.path.exists(proxy_path)
    has_poster = os.path.exists(poster_path)
    if auto_enqueue and os.path.exists(file_path) and (not has_proxy or not has_poster):
        if has_proxy:
            _enqueue_preview_proxy(video_id, file_path, needs_proxy=False)
        else:
            _enqueue_preview_probe(video_id, file_path)
    if os.path.exists(proxy_path):
        return {
            "preview_media_url": media_url_for_path(proxy_path),
            "preview_image_url": media_url_for_path(poster_path) if has_poster else None,
            "needs_preview_proxy": False,
            "has_preview_proxy": True,
            "has_preview_image": has_poster,
        }

    return {
        "preview_media_url": media_url_for_path(file_path),
        "preview_image_url": media_url_for_path(poster_path) if has_poster else None,
        "needs_preview_proxy": False,
        "has_preview_proxy": False,
        "has_preview_image": has_poster,
    }


def _schedule_preview_backfill() -> None:
    global PREVIEW_BACKFILL_STARTED
    with PREVIEW_BACKFILL_LOCK:
        if PREVIEW_BACKFILL_STARTED:
            return
        PREVIEW_BACKFILL_STARTED = True

    def _run() -> None:
        try:
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute(
                    """
                    SELECT id, file_path
                    FROM (
                        SELECT DISTINCT ON (file_path)
                            id, file_path, created_at
                        FROM videos
                        ORDER BY file_path, created_at DESC, id DESC
                    ) latest
                    ORDER BY created_at DESC
                    """
                )
                rows = cur.fetchall()
            for video_id, file_path in rows:
                if not file_path or not os.path.exists(file_path):
                    continue
                _enqueue_preview_probe(video_id, file_path)
        except Exception as exc:
            print(f"Preview backfill scheduling failed: {exc}")

    threading.Thread(target=_run, daemon=True, name="lazyedit-preview-backfill").start()


def _ensure_preview_proxy_for_upload(video_id: int, input_path: str) -> str | None:
    """Create a browser-safe preview proxy before returning upload success when needed."""
    if not _should_create_preview_proxy(input_path):
        return None
    try:
        return _create_preview_proxy(video_id, input_path)
    except Exception as exc:
        print(f"Preview proxy creation failed during upload for video {video_id}: {exc}")
        _enqueue_preview_proxy(video_id, input_path)
        return None


def _ensure_preview_assets_for_upload(video_id: int, input_path: str) -> tuple[str | None, str | None]:
    proxy_path = _ensure_preview_proxy_for_upload(video_id, input_path)
    poster_source = proxy_path if proxy_path and os.path.exists(proxy_path) else input_path
    poster_path = None
    try:
        poster_path = _create_preview_poster(video_id, poster_source)
    except Exception as exc:
        print(f"Preview poster creation failed during upload for video {video_id}: {exc}")
        _enqueue_preview_proxy(video_id, input_path, needs_proxy=False if proxy_path else None)
    return proxy_path, poster_path


def load_grammar_palette(lang):
    safe_lang = re.sub(r"[^a-zA-Z0-9_-]", "", lang or "").strip() or "default"
    for candidate in (safe_lang, "default"):
        path = os.path.join(GRAMMAR_PALETTE_DIR, f"{candidate}.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as handle:
                return json.load(handle)
    return None


def _normalize_metadata_language(value: str | None) -> str | None:
    if not value:
        return None
    lowered = str(value).strip().lower()
    if lowered in {"zh", "zh-cn", "zh-hans", "chinese", "cn"}:
        return "zh"
    if lowered in {"en", "english"}:
        return "en"
    if lowered in {"ja", "jp", "ja-jp", "japanese"}:
        return "ja"
    return None


def _normalize_video_source(value: str | None) -> str | None:
    if not value:
        return None
    lowered = str(value).strip().lower()
    if lowered in {"upload", "generate", "remix", "api", "venice_a2e", "wan_26"}:
        return lowered
    return None


def _read_text_file(path: str | None, max_chars: int = 12000) -> str:
    if not path or not os.path.exists(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            content = handle.read()
        return content[:max_chars]
    except Exception:
        return ""


def _parse_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    value_str = str(value).strip().lower()
    if value_str in {"1", "true", "yes", "y", "on"}:
        return True
    if value_str in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _parse_int_value(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _slugify(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "generated"
    dashed = re.sub(r"\s+", "-", raw, flags=re.UNICODE)
    cleaned = re.sub(r"[^\w\-]+", "-", dashed, flags=re.UNICODE)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned.lower() or "generated"


def _truncate_slug(value: str, max_len: int = 60) -> str:
    if not value:
        return value
    if len(value) <= max_len:
        return value
    trimmed = value[:max_len].rstrip("-")
    return trimmed or value[:max_len]


def _short_title_from_idea(idea: str, max_words: int = 3) -> str:
    if not idea:
        return ""
    words = re.findall(r"[A-Za-z0-9]+", idea)
    if words:
        return " ".join(words[:max_words])
    return idea.strip()


def _sanitize_title(value: str) -> str:
    cleaned = re.sub(r"[\r\n\t]+", " ", value or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "Generated video"


def _load_metadata_templates(lang_code: str) -> tuple[dict, dict]:
    template_key = METADATA_TEMPLATE_MAP.get(lang_code)
    if not template_key:
        raise ValueError(f"unsupported metadata language: {lang_code}")
    template_dir = os.path.join(METADATA_TEMPLATE_DIR, template_key)
    prompt_path = os.path.join(template_dir, "prompt.json")
    schema_path = os.path.join(template_dir, "schema.json")
    if not os.path.exists(prompt_path) or not os.path.exists(schema_path):
        raise FileNotFoundError(f"metadata template missing for {lang_code}")
    with open(prompt_path, "r", encoding="utf-8") as handle:
        prompt_payload = json.load(handle)
    with open(schema_path, "r", encoding="utf-8") as handle:
        schema_payload = json.load(handle)
    return prompt_payload, schema_payload


def _load_subtitle_polish_templates() -> tuple[dict, dict]:
    prompt_path = os.path.join(SUBTITLE_POLISH_TEMPLATE_DIR, "prompt.json")
    schema_path = os.path.join(SUBTITLE_POLISH_TEMPLATE_DIR, "schema.json")
    if not os.path.exists(prompt_path) or not os.path.exists(schema_path):
        raise FileNotFoundError("subtitle polish template missing")
    with open(prompt_path, "r", encoding="utf-8") as handle:
        prompt_payload = json.load(handle)
    with open(schema_path, "r", encoding="utf-8") as handle:
        schema_payload = json.load(handle)
    return prompt_payload, schema_payload


def _sanitize_translation_style(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return DEFAULT_TRANSLATION_STYLE.copy()

    palette_mode = str(payload.get("paletteMode") or DEFAULT_TRANSLATION_STYLE["paletteMode"])
    if palette_mode not in {"base", "deep", "soft", "mono"}:
        palette_mode = DEFAULT_TRANSLATION_STYLE["paletteMode"]

    bg_color = str(payload.get("bgColor") or DEFAULT_TRANSLATION_STYLE["bgColor"]).strip()
    if not bg_color.startswith("#") or len(bg_color) not in {4, 7}:
        bg_color = DEFAULT_TRANSLATION_STYLE["bgColor"]

    try:
        bg_opacity = float(payload.get("bgOpacity", DEFAULT_TRANSLATION_STYLE["bgOpacity"]))
    except Exception:
        bg_opacity = DEFAULT_TRANSLATION_STYLE["bgOpacity"]
    bg_opacity = min(max(bg_opacity, 0.0), 1.0)

    try:
        outline_thickness = float(payload.get("outlineThickness", DEFAULT_TRANSLATION_STYLE["outlineThickness"]))
    except Exception:
        outline_thickness = DEFAULT_TRANSLATION_STYLE["outlineThickness"]
    outline_thickness = min(max(outline_thickness, 0.0), 20.0)

    try:
        outline_strength = float(payload.get("outlineStrength", DEFAULT_TRANSLATION_STYLE["outlineStrength"]))
    except Exception:
        outline_strength = DEFAULT_TRANSLATION_STYLE["outlineStrength"]
    outline_strength = min(max(outline_strength, 0.0), 1.0)

    outline_color = str(payload.get("outlineColor") or DEFAULT_TRANSLATION_STYLE["outlineColor"]).strip()
    if not outline_color.startswith("#") or len(outline_color) not in {4, 7}:
        outline_color = DEFAULT_TRANSLATION_STYLE["outlineColor"]

    return {
        "outlineEnabled": bool(payload.get("outlineEnabled", DEFAULT_TRANSLATION_STYLE["outlineEnabled"])),
        "shadowEnabled": bool(payload.get("shadowEnabled", DEFAULT_TRANSLATION_STYLE["shadowEnabled"])),
        "outlineThickness": outline_thickness,
        "outlineStrength": outline_strength,
        "outlineColor": outline_color,
        "paletteMode": palette_mode,
        "bgColor": bg_color,
        "bgOpacity": bg_opacity,
    }


def _normalize_translation_language(value: object | None) -> str | None:
    return resolve_subtitle_language(value)


def _sanitize_translation_languages(payload) -> list[str]:
    return normalize_subtitle_languages(payload, default=DEFAULT_TRANSLATION_LANGUAGES)


def _sanitize_subtitle_polish(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        payload = {}
    notes = payload.get("notes")
    if notes is None:
        notes = ""
    notes = str(notes)
    if len(notes) > 4000:
        notes = notes[:4000]
    return {"notes": notes}


def _sanitize_ai_provider(value: str | None, default: str = "deepseek") -> str:
    provider = str(value or default).strip().lower()
    return provider if provider in {"deepseek", "openai"} else default


def _sanitize_model_name(value: str | None, default: str) -> str:
    cleaned = str(value or default).strip()
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]", "", cleaned)
    return cleaned[:120] or default


def _sanitize_ai_model_settings(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        payload = {}
    try:
        correction_max_retries = max(
            1,
            min(5, int(payload.get("correctionMaxRetries", DEFAULT_AI_MODEL_SETTINGS["correctionMaxRetries"]))),
        )
    except (TypeError, ValueError):
        correction_max_retries = DEFAULT_AI_MODEL_SETTINGS["correctionMaxRetries"]
    return {
        "defaultProvider": _sanitize_ai_provider(
            payload.get("defaultProvider") or payload.get("default_provider"),
            DEFAULT_AI_MODEL_SETTINGS["defaultProvider"],
        ),
        "defaultModel": _sanitize_model_name(
            payload.get("defaultModel") or payload.get("default_model"),
            DEFAULT_AI_MODEL_SETTINGS["defaultModel"],
        ),
        "translationProvider": _sanitize_ai_provider(
            payload.get("translationProvider") or payload.get("translation_provider"),
            DEFAULT_AI_MODEL_SETTINGS["translationProvider"],
        ),
        "translationModel": _sanitize_model_name(
            payload.get("translationModel") or payload.get("translation_model"),
            DEFAULT_AI_MODEL_SETTINGS["translationModel"],
        ),
        "correctionProvider": _sanitize_ai_provider(
            payload.get("correctionProvider") or payload.get("correction_provider"),
            DEFAULT_AI_MODEL_SETTINGS["correctionProvider"],
        ),
        "correctionModel": _sanitize_model_name(
            payload.get("correctionModel") or payload.get("correction_model"),
            DEFAULT_AI_MODEL_SETTINGS["correctionModel"],
        ),
        "correctionFallbackModel": _sanitize_model_name(
            payload.get("correctionFallbackModel") or payload.get("correction_fallback_model"),
            DEFAULT_AI_MODEL_SETTINGS["correctionFallbackModel"],
        ),
        "correctionMaxRetries": correction_max_retries,
    }


def _sanitize_publish_platforms(payload) -> dict:
    if isinstance(payload, list):
        payload = {str(item): True for item in payload}
    if not isinstance(payload, dict):
        return DEFAULT_PUBLISH_PLATFORMS.copy()
    cleaned = {}
    for key in PUBLISH_PLATFORM_KEYS:
        cleaned[key] = bool(payload.get(key, DEFAULT_PUBLISH_PLATFORMS.get(key, False)))
    return cleaned


def _sanitize_publish_options(payload) -> dict:
    if not isinstance(payload, dict):
        payload = {}
    burn_subtitles = payload.get("burnSubtitles")
    if burn_subtitles is None:
        burn_subtitles = payload.get("burn_subtitles")
    if burn_subtitles is None:
        burn_subtitles = DEFAULT_PUBLISH_OPTIONS["burnSubtitles"]

    translation_languages = subtitle_languages_from_options(payload, default=DEFAULT_TRANSLATION_LANGUAGES)
    if _parse_bool(burn_subtitles, default=True) and not translation_languages:
        raise SubtitleLanguageError("Choose at least one subtitle language when burning subtitles")

    use_polished = payload.get("usePolishedSubtitles")
    if use_polished is None:
        use_polished = payload.get("use_polished_subtitles")
    subtitle_source = str(
        payload.get("subtitleSourceVersion")
        or payload.get("subtitle_source_version")
        or ""
    ).strip().lower()
    if subtitle_source in {"latest", "corrected", "polished"}:
        use_polished = True
        subtitle_source = "polished"
    elif subtitle_source in {"raw", "mixed", "original"}:
        use_polished = False
        subtitle_source = "original"
    elif use_polished is None:
        use_polished = DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"]
        subtitle_source = DEFAULT_PUBLISH_OPTIONS["subtitleSourceVersion"]
    else:
        subtitle_source = "polished" if _parse_bool(
            use_polished,
            default=DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"],
        ) else "original"

    publication_mode = str(
        payload.get("publicationMode")
        or payload.get("publication_mode")
        or DEFAULT_PUBLISH_OPTIONS["publicationMode"]
    ).strip().lower()
    if publication_mode not in {"override", "new"}:
        publication_mode = DEFAULT_PUBLISH_OPTIONS["publicationMode"]

    session_raw = (
        payload.get("publicationSessionId")
        if payload.get("publicationSessionId") is not None
        else payload.get("publication_session_id")
    )
    publication_session_id = _parse_int_value(session_raw)
    auto_correct_raw = payload.get("autoCorrectSubtitles")
    if auto_correct_raw is None:
        auto_correct_raw = payload.get("auto_correct_subtitles")
    auto_correct_prompt = str(
        payload.get("autoCorrectPrompt")
        or payload.get("auto_correct_prompt")
        or ""
    ).strip()
    auto_correct_subtitles = _parse_bool(auto_correct_raw, default=False) and bool(auto_correct_prompt)
    authoritative_subtitles_raw = payload.get("authoritativeSubtitles")
    if authoritative_subtitles_raw is None:
        authoritative_subtitles_raw = payload.get("authoritative_subtitles")
    authoritative_subtitles = _parse_bool(authoritative_subtitles_raw, default=False)
    use_correction_prompt_for_metadata_raw = payload.get("useCorrectionPromptForMetadata")
    if use_correction_prompt_for_metadata_raw is None:
        use_correction_prompt_for_metadata_raw = payload.get("use_correction_prompt_for_metadata")
    metadata_prompt = str(
        payload.get("metadataPrompt")
        or payload.get("metadata_prompt")
        or payload.get("metadataNotes")
        or payload.get("metadata_notes")
        or ""
    ).strip()
    publish_category = str(
        payload.get("publishCategory")
        or payload.get("publish_category")
        or ""
    ).strip().lower()
    if publish_category not in {"simplelife", "lazyingart", "musia", "lalachan", "lalamv", "music"}:
        publish_category = ""
    youtube_playlist = str(
        payload.get("youtubePlaylist")
        or payload.get("youtube_playlist")
        or ""
    ).strip()
    shipinhao_collection = str(
        payload.get("shipinhaoCollection")
        or payload.get("shipinhao_collection")
        or ""
    ).strip()
    logo_payload = payload.get("logo")
    if logo_payload is None:
        logo_payload = payload.get("logoSettings") or payload.get("logo_settings")

    cleaned = {
        "burnSubtitles": _parse_bool(burn_subtitles, default=DEFAULT_PUBLISH_OPTIONS["burnSubtitles"]),
        "translationLanguages": translation_languages,
        "usePolishedSubtitles": _parse_bool(
            use_polished,
            default=DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"],
        ),
        "subtitleSourceVersion": subtitle_source,
        "publicationMode": publication_mode,
        "publicationSessionId": publication_session_id,
        "autoCorrectSubtitles": auto_correct_subtitles,
        "autoCorrectPrompt": auto_correct_prompt if auto_correct_subtitles else "",
        "authoritativeSubtitles": authoritative_subtitles,
        "useCorrectionPromptForMetadata": _parse_bool(
            use_correction_prompt_for_metadata_raw,
            default=DEFAULT_PUBLISH_OPTIONS["useCorrectionPromptForMetadata"],
        ),
        "metadataPrompt": metadata_prompt,
        "burnLayout": _burn_layout_payload_from_request(payload),
    }
    if publish_category:
        cleaned["publishCategory"] = publish_category
    if youtube_playlist:
        cleaned["youtubePlaylist"] = youtube_playlist
    if shipinhao_collection:
        cleaned["shipinhaoCollection"] = shipinhao_collection
    if isinstance(logo_payload, dict):
        cleaned["logo"] = _sanitize_logo_settings(logo_payload)
    return cleaned


def _persistable_publish_options(options: dict) -> dict:
    cleaned = dict(options or {})
    cleaned.pop("autoCorrectSubtitles", None)
    cleaned.pop("autoCorrectPrompt", None)
    cleaned.pop("metadataPrompt", None)
    cleaned.pop("authoritativeSubtitles", None)
    cleaned.pop("burnLayout", None)
    cleaned.pop("logo", None)
    return cleaned


def _load_translation_languages_setting() -> list[str]:
    saved = ldb.get_ui_preference("translation_languages")
    if saved is None:
        return DEFAULT_TRANSLATION_LANGUAGES.copy()
    return _sanitize_translation_languages(saved)


def _load_subtitle_polish_setting() -> dict:
    saved = ldb.get_ui_preference("subtitle_polish")
    if saved is None:
        return DEFAULT_SUBTITLE_POLISH.copy()
    return _sanitize_subtitle_polish(saved)


def _load_ai_model_settings() -> dict:
    saved = ldb.get_ui_preference("ai_model_settings")
    if saved is None:
        return _sanitize_ai_model_settings({
            "defaultProvider": os.getenv("LAZYEDIT_AI_PROVIDER", DEFAULT_AI_MODEL_SETTINGS["defaultProvider"]),
            "defaultModel": os.getenv("LAZYEDIT_AI_MODEL", DEFAULT_AI_MODEL_SETTINGS["defaultModel"]),
            "translationProvider": os.getenv(
                "LAZYEDIT_TRANSLATION_PROVIDER",
                DEFAULT_AI_MODEL_SETTINGS["translationProvider"],
            ),
            "translationModel": os.getenv(
                "LAZYEDIT_TRANSLATION_MODEL",
                os.getenv("DEEPSEEK_MODEL", DEFAULT_AI_MODEL_SETTINGS["translationModel"]),
            ),
            "correctionProvider": os.getenv(
                "LAZYEDIT_SUBTITLE_CORRECTION_PROVIDER",
                DEFAULT_AI_MODEL_SETTINGS["correctionProvider"],
            ),
            "correctionModel": (
                os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MODEL")
                or (os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MODELS", "").split(",")[0].strip() if os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MODELS") else "")
                or DEFAULT_AI_MODEL_SETTINGS["correctionModel"]
            ),
            "correctionFallbackModel": os.getenv(
                "LAZYEDIT_SUBTITLE_CORRECTION_FALLBACK_MODEL",
                DEFAULT_AI_MODEL_SETTINGS["correctionFallbackModel"],
            ),
            "correctionMaxRetries": os.getenv(
                "LAZYEDIT_SUBTITLE_CORRECTION_MAX_RETRIES",
                str(DEFAULT_AI_MODEL_SETTINGS["correctionMaxRetries"]),
            ),
        })
    return _sanitize_ai_model_settings(saved)


def _apply_ai_model_settings_to_env(settings: dict | None = None) -> dict:
    cleaned = _sanitize_ai_model_settings(settings or _load_ai_model_settings())
    os.environ["LAZYEDIT_AI_PROVIDER"] = cleaned["defaultProvider"]
    os.environ["LAZYEDIT_AI_MODEL"] = cleaned["defaultModel"]
    os.environ["LAZYEDIT_TRANSLATION_PROVIDER"] = cleaned["translationProvider"]
    os.environ["LAZYEDIT_TRANSLATION_MODEL"] = cleaned["translationModel"]
    os.environ["LAZYEDIT_SUBTITLE_CORRECTION_PROVIDER"] = cleaned["correctionProvider"]
    os.environ["LAZYEDIT_SUBTITLE_CORRECTION_MODEL"] = cleaned["correctionModel"]
    os.environ["LAZYEDIT_SUBTITLE_CORRECTION_MODELS"] = ",".join(
        model
        for model in [cleaned["correctionModel"], cleaned["correctionFallbackModel"]]
        if model
    )
    os.environ["LAZYEDIT_SUBTITLE_CORRECTION_FALLBACK_MODEL"] = cleaned["correctionFallbackModel"]
    os.environ["LAZYEDIT_SUBTITLE_CORRECTION_MAX_RETRIES"] = str(cleaned["correctionMaxRetries"])
    return cleaned


def _translation_openai_client():
    """Create the legacy OpenAI client only when translation uses OpenAI."""
    provider = os.getenv("LAZYEDIT_TRANSLATION_PROVIDER", "deepseek").strip().lower()
    if provider == "deepseek":
        return None
    return OpenAI()


def _metadata_openai_client():
    """Create the legacy OpenAI client only when metadata uses OpenAI."""
    provider = os.getenv("LAZYEDIT_AI_PROVIDER", "deepseek").strip().lower()
    if provider == "deepseek":
        return None
    return OpenAI()


def _configured_subtitle_correction_models() -> list[str]:
    configured = (
        os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MODELS")
        or os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MODEL")
        or ""
    )
    fallback = (
        os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_FALLBACK_MODEL")
        or os.getenv("OPENAI_MODEL")
        or "gpt-4o-mini"
    )
    raw_models = [part.strip() for part in configured.split(",") if part.strip()] if configured else []
    if fallback:
        raw_models.append(str(fallback).strip())
    models: list[str] = []
    for model in raw_models:
        if model and model not in models:
            models.append(model)
    return models or ["gpt-4o-mini"]


def _subtitle_correction_max_retries() -> int:
    raw = os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_MAX_RETRIES", "1")
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _request_subtitle_correction(
    prompt_text: str,
    schema_payload: dict,
    system_text: str,
    use_cache: bool,
) -> tuple[dict, str]:
    provider = os.getenv("LAZYEDIT_SUBTITLE_CORRECTION_PROVIDER", "openai").strip().lower() or "openai"
    errors = []
    for model_name in _configured_subtitle_correction_models():
        try:
            print(f"Subtitle correction model: provider={provider}, model={model_name}")
            client = OpenAIRequestJSONBase(
                use_cache=use_cache,
                cache_dir="cache/subtitle_polish",
                api_provider=provider,
                model=model_name,
                max_retries=_subtitle_correction_max_retries(),
            )
            response = client.send_request_with_json_schema(
                prompt_text,
                schema_payload,
                system_content=system_text,
                schema_name="subtitle_polish",
            )
            if not isinstance(response, dict):
                raise RuntimeError("subtitle polish response is not an object")
            return response, model_name
        except Exception as exc:
            message = f"{model_name}: {exc}"
            errors.append(message)
            print(f"Subtitle correction model failed: {message}")
    raise RuntimeError("All subtitle correction models failed: " + "; ".join(errors))


def _load_burn_layout_setting() -> dict:
    saved = ldb.get_ui_preference("burn_layout")
    if saved is None:
        return DEFAULT_BURN_LAYOUT.copy()
    return _sanitize_burn_layout(saved)


def _load_publish_options_setting() -> dict:
    saved = ldb.get_ui_preference("publish_options")
    if saved is None:
        return _sanitize_publish_options({
            **DEFAULT_PUBLISH_OPTIONS,
            "translationLanguages": _load_translation_languages_setting(),
        })
    cleaned = _sanitize_publish_options(saved)
    if isinstance(saved, dict) and not (
        saved.get("subtitleSourceVersion") or saved.get("subtitle_source_version")
    ):
        cleaned["usePolishedSubtitles"] = True
        cleaned["subtitleSourceVersion"] = "polished"
    if not cleaned.get("translationLanguages"):
        cleaned["translationLanguages"] = _load_translation_languages_setting()
    return cleaned


def _sanitize_logo_settings(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        payload = {}

    height_ratio = DEFAULT_LOGO_SETTINGS.get("heightRatio", 0.1)
    try:
        height_ratio = float(payload.get("heightRatio", height_ratio))
    except Exception:
        height_ratio = DEFAULT_LOGO_SETTINGS.get("heightRatio", 0.1)
    height_ratio = min(max(height_ratio, 0.02), 0.4)

    position = str(payload.get("position") or DEFAULT_LOGO_SETTINGS.get("position", "top-right"))
    if position not in {"top-right", "top-left", "bottom-right", "bottom-left", "center"}:
        position = DEFAULT_LOGO_SETTINGS.get("position", "top-right")

    enabled = payload.get("enabled")
    if not isinstance(enabled, bool):
        enabled = DEFAULT_LOGO_SETTINGS.get("enabled", False)

    bg_opacity_raw = payload.get("bgOpacity", payload.get("backgroundOpacity", DEFAULT_LOGO_SETTINGS.get("bgOpacity", 0.5)))
    try:
        bg_opacity = float(bg_opacity_raw)
    except Exception:
        bg_opacity = float(DEFAULT_LOGO_SETTINGS.get("bgOpacity", 0.5))
    bg_opacity = min(max(bg_opacity, 0.0), 1.0)

    bg_shape = str(payload.get("bgShape") or payload.get("backgroundShape") or DEFAULT_LOGO_SETTINGS.get("bgShape", "circle"))
    if bg_shape not in {"circle", "square"}:
        bg_shape = DEFAULT_LOGO_SETTINGS.get("bgShape", "circle")

    logo_path = payload.get("logoPath") or payload.get("logo_path")
    if isinstance(logo_path, str):
        logo_path = logo_path.strip() or None
    else:
        logo_path = None
    logo_url = media_url_for_path(logo_path) if logo_path else None

    return {
        "logoPath": logo_path,
        "logoUrl": logo_url,
        "heightRatio": height_ratio,
        "position": position,
        "bgOpacity": bg_opacity,
        "bgShape": bg_shape,
        "enabled": enabled,
    }


def _load_logo_settings_setting() -> dict:
    saved = ldb.get_ui_preference("logo_settings")
    if saved is None:
        return DEFAULT_LOGO_SETTINGS.copy()
    return _sanitize_logo_settings(saved)


def _logo_overlay_enabled(logo_config: dict | None) -> bool:
    return bool(
        isinstance(logo_config, dict)
        and logo_config.get("enabled")
        and logo_config.get("logoPath")
    )


def _sanitize_video_prompt_spec(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return DEFAULT_VIDEO_PROMPT_SPEC.copy()

    def _string(key: str, fallback: str) -> str:
        value = payload.get(key, fallback)
        if value is None:
            return fallback
        text = str(value).strip()
        return text or fallback

    auto_title = payload.get("autoTitle")
    auto_title = bool(auto_title) if isinstance(auto_title, bool) else DEFAULT_VIDEO_PROMPT_SPEC["autoTitle"]

    aspect_ratio = str(payload.get("aspectRatio") or DEFAULT_VIDEO_PROMPT_SPEC["aspectRatio"])
    if aspect_ratio not in {"16:9", "9:16", "auto"}:
        aspect_ratio = DEFAULT_VIDEO_PROMPT_SPEC["aspectRatio"]

    model_provided = "model" in payload and payload.get("model") is not None
    model_value = normalize_video_model(payload.get("model"), DEFAULT_VIDEO_PROMPT_SPEC["model"])

    duration_value = str(payload.get("durationSeconds") or DEFAULT_VIDEO_PROMPT_SPEC["durationSeconds"])
    duration_value = "".join(ch for ch in duration_value if ch.isdigit())
    if duration_value:
        try:
            duration_int = int(duration_value)
        except Exception:
            duration_int = int(DEFAULT_VIDEO_PROMPT_SPEC["durationSeconds"])
    else:
        duration_int = int(DEFAULT_VIDEO_PROMPT_SPEC["durationSeconds"])
    if is_sora_model(model_value):
        max_seconds = 25 if (model_provided and model_value == "sora-2-pro") or not model_provided else 12
    else:
        max_seconds = 12
    duration_int = min(max(duration_int, 4), max_seconds)
    duration_value = str(duration_int)

    audio_language = str(payload.get("audioLanguage") or DEFAULT_VIDEO_PROMPT_SPEC["audioLanguage"])
    if audio_language not in {"auto", "en", "zh", "ja", "ko", "vi", "ar", "fr", "es"}:
        audio_language = DEFAULT_VIDEO_PROMPT_SPEC["audioLanguage"]

    scene_count = str(payload.get("sceneCount") or "").strip()
    scene_count = "".join(ch for ch in scene_count if ch.isdigit())

    return {
        "autoTitle": auto_title,
        "title": _string("title", DEFAULT_VIDEO_PROMPT_SPEC["title"]),
        "subject": _string("subject", DEFAULT_VIDEO_PROMPT_SPEC["subject"]),
        "action": _string("action", DEFAULT_VIDEO_PROMPT_SPEC["action"]),
        "environment": _string("environment", DEFAULT_VIDEO_PROMPT_SPEC["environment"]),
        "camera": _string("camera", DEFAULT_VIDEO_PROMPT_SPEC["camera"]),
        "lighting": _string("lighting", DEFAULT_VIDEO_PROMPT_SPEC["lighting"]),
        "mood": _string("mood", DEFAULT_VIDEO_PROMPT_SPEC["mood"]),
        "style": _string("style", DEFAULT_VIDEO_PROMPT_SPEC["style"]),
        "model": model_value,
        "aspectRatio": aspect_ratio,
        "durationSeconds": duration_value,
        "audioLanguage": audio_language,
        "sceneCount": scene_count,
        "spokenWords": _string("spokenWords", DEFAULT_VIDEO_PROMPT_SPEC["spokenWords"]),
        "extraRequirements": _string("extraRequirements", DEFAULT_VIDEO_PROMPT_SPEC["extraRequirements"]),
        "negative": _string("negative", DEFAULT_VIDEO_PROMPT_SPEC["negative"]),
    }


def _sanitize_venice_a2e_settings(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return DEFAULT_VENICE_A2E_SETTINGS.copy()

    def _string(key: str, fallback: str) -> str:
        value = payload.get(key, fallback)
        if value is None:
            return fallback
        text = str(value).strip()
        return text or fallback

    engine = _string("engine", DEFAULT_VENICE_A2E_SETTINGS["engine"]).lower()
    if engine not in {"a2e", "wan", "veo"}:
        engine = DEFAULT_VENICE_A2E_SETTINGS["engine"]

    aspect_ratio = _string("aspect_ratio", DEFAULT_VENICE_A2E_SETTINGS["aspect_ratio"])
    if aspect_ratio not in {"9:16", "16:9", "1:1", "4:3", "3:4"}:
        aspect_ratio = DEFAULT_VENICE_A2E_SETTINGS["aspect_ratio"]

    video_time = "".join(ch for ch in _string("video_time", DEFAULT_VENICE_A2E_SETTINGS["video_time"]) if ch.isdigit())
    if video_time not in {"5", "10", "15", "20"}:
        video_time = DEFAULT_VENICE_A2E_SETTINGS["video_time"]

    audio_language = _string("audio_language", DEFAULT_VENICE_A2E_SETTINGS["audio_language"]).lower()
    if audio_language not in {"auto", "en", "zh", "ja", "ko", "vi", "ar", "fr", "es"}:
        audio_language = DEFAULT_VENICE_A2E_SETTINGS["audio_language"]

    venice_model = _string("venice_model", DEFAULT_VENICE_A2E_SETTINGS["venice_model"])

    negative_prompt = _string(
        "negative_prompt",
        DEFAULT_VENICE_A2E_SETTINGS["negative_prompt"],
    )

    wan_model = _string("wan_model", DEFAULT_VENICE_A2E_SETTINGS["wan_model"])
    if wan_model not in {"wan2.6-i2v", "wan2.6-i2v-flash", "wan2.5-i2v-preview"}:
        wan_model = DEFAULT_VENICE_A2E_SETTINGS["wan_model"]

    wan_resolution = _string("wan_resolution", DEFAULT_VENICE_A2E_SETTINGS["wan_resolution"]).lower()
    if wan_resolution not in {"480p", "720p", "1080p"}:
        wan_resolution = DEFAULT_VENICE_A2E_SETTINGS["wan_resolution"]

    wan_audio = _parse_bool(payload.get("wan_audio"), DEFAULT_VENICE_A2E_SETTINGS["wan_audio"])

    wan_duration = "".join(
        ch for ch in _string("wan_duration", DEFAULT_VENICE_A2E_SETTINGS["wan_duration"]) if ch.isdigit()
    )
    if wan_duration not in {"5", "10", "15"}:
        wan_duration = DEFAULT_VENICE_A2E_SETTINGS["wan_duration"]

    veo_model = _string("veo_model", DEFAULT_VENICE_A2E_SETTINGS["veo_model"])
    if veo_model not in {"veo3.1-fast", "veo3.1-pro", "veo3-fast", "veo3-pro"}:
        veo_model = DEFAULT_VENICE_A2E_SETTINGS["veo_model"]

    veo_aspect_ratio = _string("veo_aspect_ratio", DEFAULT_VENICE_A2E_SETTINGS["veo_aspect_ratio"])
    if veo_aspect_ratio not in {"9:16", "16:9"}:
        veo_aspect_ratio = DEFAULT_VENICE_A2E_SETTINGS["veo_aspect_ratio"]

    veo_seconds_raw = "".join(
        ch for ch in _string("veo_seconds", DEFAULT_VENICE_A2E_SETTINGS["veo_seconds"]) if ch.isdigit()
    )
    try:
        veo_seconds_int = int(veo_seconds_raw or DEFAULT_VENICE_A2E_SETTINGS["veo_seconds"])
    except Exception:
        veo_seconds_int = int(DEFAULT_VENICE_A2E_SETTINGS["veo_seconds"])
    veo_seconds_int = max(4, min(veo_seconds_int, 12))
    veo_seconds = str(veo_seconds_int)

    return {
        "engine": engine,
        "aspect_ratio": aspect_ratio,
        "video_time": video_time,
        "audio_language": audio_language,
        "venice_model": venice_model,
        "negative_prompt": negative_prompt,
        "wan_model": wan_model,
        "wan_resolution": wan_resolution,
        "wan_audio": wan_audio,
        "wan_duration": wan_duration,
        "veo_model": veo_model,
        "veo_aspect_ratio": veo_aspect_ratio,
        "veo_seconds": veo_seconds,
    }


def _sanitize_venice_wan_settings(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return DEFAULT_VENICE_WAN_SETTINGS.copy()

    def _string(key: str, fallback: str) -> str:
        value = payload.get(key, fallback)
        if value is None:
            return fallback
        text = str(value).strip()
        return text or fallback

    model = _string("model", DEFAULT_VENICE_WAN_SETTINGS["model"])
    if model not in {"wan-2.6-text-to-video"}:
        model = DEFAULT_VENICE_WAN_SETTINGS["model"]

    aspect_ratio = _string("aspect_ratio", DEFAULT_VENICE_WAN_SETTINGS["aspect_ratio"])
    if aspect_ratio not in {"9:16", "16:9", "1:1", "4:3", "3:4"}:
        aspect_ratio = DEFAULT_VENICE_WAN_SETTINGS["aspect_ratio"]

    duration = "".join(ch for ch in _string("duration", DEFAULT_VENICE_WAN_SETTINGS["duration"]) if ch.isdigit())
    if duration not in {"5", "10", "15", "20"}:
        duration = DEFAULT_VENICE_WAN_SETTINGS["duration"]

    resolution = _string("resolution", DEFAULT_VENICE_WAN_SETTINGS["resolution"]).lower()
    if resolution not in {"720p", "1080p"}:
        resolution = DEFAULT_VENICE_WAN_SETTINGS["resolution"]

    audio_value = payload.get("audio")
    if isinstance(audio_value, str):
        audio = audio_value.strip().lower()
    else:
        audio = "on" if _parse_bool(audio_value, True) else "off"
    if audio not in {"on", "off"}:
        audio = DEFAULT_VENICE_WAN_SETTINGS["audio"]

    return {
        "model": model,
        "aspect_ratio": aspect_ratio,
        "duration": duration,
        "resolution": resolution,
        "audio": audio,
    }


def _sanitize_history_list(payload) -> list[str]:
    if not isinstance(payload, (list, tuple)):
        return []
    cleaned: list[str] = []
    for item in payload:
        if item is None:
            continue
        text = str(item).strip()
        if not text:
            continue
        if text in cleaned:
            continue
        cleaned.append(text)
    return cleaned[:50]


def _sanitize_video_prompt_history(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        return DEFAULT_VIDEO_PROMPT_HISTORY.copy()

    def _clean_list(value) -> list[str]:
        if not isinstance(value, (list, tuple)):
            return []
        cleaned = []
        for item in value:
            text = str(item).strip()
            if not text or text in cleaned:
                continue
            cleaned.append(text)
        return cleaned[:20]

    return {
        "title": _clean_list(payload.get("title")),
        "subject": _clean_list(payload.get("subject")),
        "action": _clean_list(payload.get("action")),
        "environment": _clean_list(payload.get("environment")),
        "camera": _clean_list(payload.get("camera")),
        "lighting": _clean_list(payload.get("lighting")),
        "mood": _clean_list(payload.get("mood")),
        "style": _clean_list(payload.get("style")),
        "audioLanguage": _clean_list(payload.get("audioLanguage")),
        "sceneCount": _clean_list(payload.get("sceneCount")),
        "spokenWords": _clean_list(payload.get("spokenWords")),
        "extraRequirements": _clean_list(payload.get("extraRequirements")),
        "negative": _clean_list(payload.get("negative")),
    }


def _sanitize_hex_color(value, fallback: str) -> str:
    color = str(value or fallback).strip()
    if not color.startswith("#") or len(color) not in {4, 7}:
        return fallback
    hex_part = color[1:]
    if not all(char in "0123456789abcdefABCDEF" for char in hex_part):
        return fallback
    if len(color) == 4:
        color = "#" + "".join(char * 2 for char in hex_part)
    return color.upper()


def _sanitize_burn_layout(payload: dict | list | None) -> dict:
    if payload is None:
        return DEFAULT_BURN_LAYOUT.copy()

    slots_payload = None
    height_ratio = DEFAULT_BURN_LAYOUT.get("heightRatio", 0.5)
    rows = DEFAULT_BURN_LAYOUT.get("rows", 4)
    cols = DEFAULT_BURN_LAYOUT.get("cols", 1)
    lift_ratio = DEFAULT_BURN_LAYOUT.get("liftRatio", 0.1)
    lift_slots = DEFAULT_BURN_LAYOUT.get("liftSlots", 0)
    ruby_spacing = DEFAULT_BURN_LAYOUT.get("rubySpacing", 0.1)
    romaji_default = DEFAULT_BURN_LAYOUT.get("romajiEnabled", True)
    pinyin_default = DEFAULT_BURN_LAYOUT.get("pinyinEnabled", True)
    global_font_scale = DEFAULT_BURN_LAYOUT.get("fontScale", 1.0)
    font_bold = DEFAULT_BURN_LAYOUT.get("fontBold", True)
    font_color = DEFAULT_BURN_LAYOUT.get("fontColor", "#FFFFFF")
    outline_bold = DEFAULT_BURN_LAYOUT.get("outlineBold", True)
    outline_color = DEFAULT_BURN_LAYOUT.get("outlineColor", "#000000")
    portrait_blurfill = sanitize_portrait_blurfill(DEFAULT_BURN_LAYOUT.get("portraitBlurFill"))
    font_scale_override = False
    if isinstance(payload, dict):
        slots_payload = payload.get("slots")
        portrait_blurfill = sanitize_portrait_blurfill(
            payload.get("portraitBlurFill")
            or payload.get("portrait_blur_fill")
            or payload.get("portrait")
            or portrait_blurfill
        )
        if "heightRatio" in payload:
            try:
                height_ratio = float(payload.get("heightRatio"))
            except Exception:
                height_ratio = DEFAULT_BURN_LAYOUT.get("heightRatio", 0.5)
        if "rows" in payload:
            try:
                rows = int(payload.get("rows"))
            except Exception:
                rows = DEFAULT_BURN_LAYOUT.get("rows", 4)
        if "cols" in payload:
            try:
                cols = int(payload.get("cols"))
            except Exception:
                cols = DEFAULT_BURN_LAYOUT.get("cols", 1)
        if "liftRatio" in payload:
            try:
                lift_ratio = float(payload.get("liftRatio"))
            except Exception:
                lift_ratio = DEFAULT_BURN_LAYOUT.get("liftRatio", 0.1)
        if "liftSlots" in payload:
            try:
                lift_slots = int(payload.get("liftSlots"))
            except Exception:
                lift_slots = DEFAULT_BURN_LAYOUT.get("liftSlots", 0)
        if "rubySpacing" in payload:
            try:
                ruby_spacing = float(payload.get("rubySpacing"))
            except Exception:
                ruby_spacing = DEFAULT_BURN_LAYOUT.get("rubySpacing", 0.1)
        if "romajiEnabled" in payload:
            value = payload.get("romajiEnabled")
            if isinstance(value, bool):
                romaji_default = value
        if "pinyinEnabled" in payload:
            value = payload.get("pinyinEnabled")
            if isinstance(value, bool):
                pinyin_default = value
        if "fontScale" in payload or "subtitleFontScale" in payload:
            font_scale_override = True
            try:
                global_font_scale = float(payload.get("fontScale", payload.get("subtitleFontScale")))
            except Exception:
                global_font_scale = DEFAULT_BURN_LAYOUT.get("fontScale", 1.0)
        if "fontBold" in payload or "subtitleFontBold" in payload:
            font_bold = _parse_bool(
                payload.get("fontBold", payload.get("subtitleFontBold")),
                default=DEFAULT_BURN_LAYOUT.get("fontBold", True),
            )
        if "bold" in payload:
            font_bold = _parse_bool(payload.get("bold"), default=font_bold)
        if "fontColor" in payload or "subtitleFontColor" in payload:
            font_color = _sanitize_hex_color(
                payload.get("fontColor", payload.get("subtitleFontColor")),
                DEFAULT_BURN_LAYOUT.get("fontColor", "#FFFFFF"),
            )
        if "textColor" in payload:
            font_color = _sanitize_hex_color(payload.get("textColor"), font_color)
        if "outlineBold" in payload or "subtitleOutlineBold" in payload:
            outline_bold = _parse_bool(
                payload.get("outlineBold", payload.get("subtitleOutlineBold")),
                default=DEFAULT_BURN_LAYOUT.get("outlineBold", True),
            )
        if "outlineEnabled" in payload:
            outline_bold = _parse_bool(payload.get("outlineEnabled"), default=outline_bold)
        if "outlineColor" in payload or "subtitleOutlineColor" in payload:
            outline_color = _sanitize_hex_color(
                payload.get("outlineColor", payload.get("subtitleOutlineColor")),
                DEFAULT_BURN_LAYOUT.get("outlineColor", "#000000"),
            )
    elif isinstance(payload, list):
        slots_payload = payload

    if not isinstance(slots_payload, list):
        slots_payload = DEFAULT_BURN_LAYOUT.get("slots", [])

    height_ratio = min(max(height_ratio, 0.2), 0.6)
    rows = min(max(rows, 1), 10)
    cols = min(max(cols, 1), 4)
    lift_slots = min(max(lift_slots, 0), rows)
    if lift_ratio is None:
        lift_ratio = DEFAULT_BURN_LAYOUT.get("liftRatio", 0.1)
    if not isinstance(lift_ratio, (int, float)):
        lift_ratio = DEFAULT_BURN_LAYOUT.get("liftRatio", 0.1)
    if "liftRatio" not in (payload or {}) and lift_slots:
        lift_ratio = (height_ratio / max(rows, 1)) * lift_slots
    lift_ratio = min(max(float(lift_ratio), 0.0), 0.4)
    ruby_spacing = min(max(float(ruby_spacing), 0.0), 0.2)
    global_font_scale = min(max(float(global_font_scale), 0.6), 2.5)
    slot_count = rows * cols

    slot_map: dict[int, dict[str, object]] = {}
    for idx, entry in enumerate(slots_payload):
        slot_id = idx + 1
        language = None
        font_scale = global_font_scale
        romaji = romaji_default
        pinyin = pinyin_default
        ipa = False
        jyutping = False
        romaja = False
        arabic_translit = False
        if isinstance(entry, dict):
            try:
                slot_id = int(entry.get("slot") or slot_id)
            except Exception:
                slot_id = idx + 1
            language = entry.get("language")
            try:
                font_scale = global_font_scale if font_scale_override else float(entry.get("fontScale", global_font_scale))
            except Exception:
                font_scale = global_font_scale
            if isinstance(entry.get("romaji"), bool):
                romaji = entry.get("romaji")
            if isinstance(entry.get("pinyin"), bool):
                pinyin = entry.get("pinyin")
            if isinstance(entry.get("ipa"), bool):
                ipa = entry.get("ipa")
            if isinstance(entry.get("jyutping"), bool):
                jyutping = entry.get("jyutping")
            if isinstance(entry.get("romaja"), bool):
                romaja = entry.get("romaja")
            if isinstance(entry.get("arabicTranslit"), bool):
                arabic_translit = entry.get("arabicTranslit")
        else:
            language = entry
        if slot_id < 1 or slot_id > slot_count:
            continue
        normalized = _normalize_translation_language(language) if language else None
        if language not in (None, "") and normalized is None:
            raise SubtitleLanguageError(f"Unsupported subtitle slot language: {language!r}")
        font_scale = min(max(font_scale, 0.6), 2.5)
        slot_map[slot_id] = {
            "language": normalized,
            "fontScale": font_scale,
            "romaji": romaji,
            "pinyin": pinyin,
            "ipa": ipa,
            "jyutping": jyutping,
            "romaja": romaja,
            "arabicTranslit": arabic_translit,
        }

    normalized_slots = []
    for slot_id in range(1, slot_count + 1):
        entry = slot_map.get(
            slot_id,
            {
                "language": None,
                "fontScale": global_font_scale,
                "romaji": romaji_default,
                "pinyin": pinyin_default,
                "ipa": False,
                "jyutping": False,
                "romaja": False,
                "arabicTranslit": False,
            },
        )
        normalized_slots.append(
            {
                "slot": slot_id,
                "language": entry.get("language"),
                "fontScale": entry.get("fontScale", global_font_scale),
                "romaji": entry.get("romaji", romaji_default),
                "pinyin": entry.get("pinyin", pinyin_default),
                "ipa": entry.get("ipa", False),
                "jyutping": entry.get("jyutping", False),
                "romaja": entry.get("romaja", False),
                "arabicTranslit": entry.get("arabicTranslit", False),
            }
        )

    return {
        "slots": normalized_slots,
        "heightRatio": height_ratio,
        "rows": rows,
        "cols": cols,
        "liftRatio": lift_ratio,
        "liftSlots": lift_slots,
        "rubySpacing": ruby_spacing,
        "romajiEnabled": romaji_default,
        "pinyinEnabled": pinyin_default,
        "fontScale": global_font_scale,
        "fontBold": bool(font_bold),
        "fontColor": _sanitize_hex_color(font_color, DEFAULT_BURN_LAYOUT.get("fontColor", "#FFFFFF")),
        "outlineBold": bool(outline_bold),
        "outlineColor": _sanitize_hex_color(outline_color, DEFAULT_BURN_LAYOUT.get("outlineColor", "#000000")),
        "portraitBlurFill": portrait_blurfill,
    }


def _burn_layout_for_languages(layout: dict | list | None, languages) -> dict:
    cleaned = _sanitize_burn_layout(layout)
    selected_languages = _sanitize_translation_languages(languages)
    if not selected_languages:
        return cleaned

    slots_by_language: dict[str, dict] = {}
    for slot in cleaned.get("slots") or []:
        if not isinstance(slot, dict):
            continue
        language = _normalize_translation_language(slot.get("language"))
        if not language or language in slots_by_language:
            continue
        slots_by_language[language] = dict(slot)

    default_slots_by_language = {
        _normalize_translation_language(slot.get("language")): slot
        for slot in DEFAULT_BURN_LAYOUT.get("slots", [])
        if isinstance(slot, dict) and _normalize_translation_language(slot.get("language"))
    }
    cols = max(1, int(cleaned.get("cols") or DEFAULT_BURN_LAYOUT.get("cols", 1)))
    rows = max(1, int(cleaned.get("rows") or DEFAULT_BURN_LAYOUT.get("rows", 4)))
    rows = max(rows, (len(selected_languages) + cols - 1) // cols)
    slot_count = max(1, rows * cols)
    fixed_slots = [dict(slot) for slot in cleaned.get("slots") or [] if isinstance(slot, dict)]
    fixed_slots = fixed_slots[:slot_count]
    while len(fixed_slots) < slot_count:
        fixed_slots.append({
            "slot": len(fixed_slots) + 1,
            "language": None,
            "fontScale": cleaned.get("fontScale", DEFAULT_BURN_LAYOUT.get("fontScale", 1.0)),
            "romaji": cleaned.get("romajiEnabled", True),
            "pinyin": cleaned.get("pinyinEnabled", True),
            "ipa": False,
            "jyutping": False,
            "romaja": False,
            "arabicTranslit": False,
        })
    for slot_id, slot in enumerate(fixed_slots, start=1):
        slot["slot"] = slot_id
        slot["language"] = None

    for index, language in enumerate(selected_languages):
        if index >= slot_count:
            break
        target_row = rows - 1 - (index // cols)
        if target_row < 0:
            break
        target_col = index % cols
        target_slot_id = target_row * cols + target_col + 1
        slot = slots_by_language.get(language) or dict(default_slots_by_language.get(language) or {})
        next_slot = dict(slot)
        next_slot["slot"] = target_slot_id
        next_slot["language"] = language
        next_slot.setdefault("fontScale", cleaned.get("fontScale", DEFAULT_BURN_LAYOUT.get("fontScale", 1.0)))
        fixed_slots[target_slot_id - 1] = next_slot

    compact = dict(cleaned)
    compact["rows"] = rows
    compact["cols"] = cols
    compact["slots"] = fixed_slots
    compact["liftSlots"] = min(int(compact.get("liftSlots") or 0), rows)
    return _sanitize_burn_layout(compact)


def _burn_layout_payload_from_request(payload: dict | None, base_layout: dict | None = None) -> dict:
    """Build a non-persistent subtitle burn layout from API payload overrides."""
    base = dict(base_layout or _load_burn_layout_setting())
    if not isinstance(payload, dict):
        return _sanitize_burn_layout(base)

    layout_payload = payload.get("burnLayout") or payload.get("burn_layout") or payload.get("layout")
    if isinstance(layout_payload, dict):
        base.update(layout_payload)
    elif isinstance(layout_payload, list):
        base["slots"] = layout_payload

    portrait_payload = (
        payload.get("portraitBlurFill")
        or payload.get("portrait_blur_fill")
        or payload.get("portrait")
    )
    if isinstance(portrait_payload, dict):
        base["portraitBlurFill"] = portrait_payload

    key_map = {
        "subtitleLiftRatio": "liftRatio",
        "subtitle_lift_ratio": "liftRatio",
        "liftRatio": "liftRatio",
        "subtitleRows": "rows",
        "subtitle_rows": "rows",
        "rows": "rows",
        "subtitleFontScale": "fontScale",
        "subtitle_font_scale": "fontScale",
        "fontScale": "fontScale",
        "subtitleFontBold": "fontBold",
        "subtitle_font_bold": "fontBold",
        "fontBold": "fontBold",
        "bold": "fontBold",
        "subtitleFontColor": "fontColor",
        "subtitle_font_color": "fontColor",
        "fontColor": "fontColor",
        "textColor": "fontColor",
        "subtitleOutlineBold": "outlineBold",
        "subtitle_outline_bold": "outlineBold",
        "outlineBold": "outlineBold",
        "outlineEnabled": "outlineBold",
        "subtitleOutlineColor": "outlineColor",
        "subtitle_outline_color": "outlineColor",
        "outlineColor": "outlineColor",
    }
    for source_key, target_key in key_map.items():
        if source_key in payload:
            base[target_key] = payload[source_key]

    portrait_key_map = {
        "portraitBlurFillEnabled": "enabled",
        "portrait_blur_fill_enabled": "enabled",
        "portraitMode": "mode",
        "portrait_mode": "mode",
        "portraitBlurFillMode": "mode",
        "portrait_blur_fill_mode": "mode",
        "portraitForegroundY": "foregroundY",
        "portrait_foreground_y": "foregroundY",
        "portraitBlurFillY": "foregroundY",
        "portrait_blur_fill_y": "foregroundY",
        "portraitForegroundWidth": "foregroundWidth",
        "portrait_foreground_width": "foregroundWidth",
        "portraitCenterShiftRatio": "centerShiftRatio",
        "portrait_center_shift_ratio": "centerShiftRatio",
        "portraitShiftRatio": "centerShiftRatio",
        "portrait_shift_ratio": "centerShiftRatio",
        "portraitBottomSpaceRatio": "bottomSpaceRatio",
        "portrait_bottom_space_ratio": "bottomSpaceRatio",
        "portraitBottomRatio": "bottomSpaceRatio",
        "portrait_bottom_ratio": "bottomSpaceRatio",
        "portraitWidth": "width",
        "portrait_width": "width",
        "portraitHeight": "height",
        "portrait_height": "height",
        "portraitBlur": "blur",
        "portrait_blur": "blur",
    }
    portrait_updates = {}
    for source_key, target_key in portrait_key_map.items():
        if source_key in payload:
            portrait_updates[target_key] = payload[source_key]
    if portrait_updates:
        current_portrait = base.get("portraitBlurFill")
        if not isinstance(current_portrait, dict):
            current_portrait = {}
        base["portraitBlurFill"] = {**current_portrait, **portrait_updates}

    return _sanitize_burn_layout(base)



def detect_language_with_lingua(text, detector):
    """
    Detects the language of a given text using Lingua.
    Returns the ISO 639-1 code of the detected language if detection is confident; otherwise, returns None.
    """
    try:
        language = detector.detect_language_of(text)
        return language.iso_code_639_1.name.lower()  # Use .name to get the ISO code as a string
    except Exception as e:
        print(f"Language detection failed: {e}")
        return 'und'

def get_seconds(timestamp):
    print("timestamp: ", timestamp)
    # Split by ';' and take the last timestamp (if multiple timestamps are present)
    last_timestamp = timestamp.split(';')[0].strip()
    # Convert HH:MM:SS,mmm to HH:MM:SS.mmm and then to seconds
    h, m, s = last_timestamp.replace(',', '.').split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)




# def extract_cover(video_path, image_path, time):
#     # Replace comma with dot for milliseconds
#     time = time.replace(',', '.')
#     ffmpeg_command = f"ffmpeg -y -ss {time} -i \"{video_path}\" -frames:v 1 \"{image_path}\""
#     subprocess.run(ffmpeg_command, shell=True, check=True)

def extract_cover(video_path, image_path, time):
    """
    Extracts a frame from a video at the specified time and saves it as an image.
    Compatible with newer FFmpeg versions that require additional flags for single image output.
    
    Args:
        video_path (str): Path to the input video file
        image_path (str): Path where the extracted frame will be saved
        time (str): Timestamp for the frame to extract (in format HH:MM:SS.ms)
    """
    import subprocess
    import os
    import shutil
    
    # Replace comma with dot for milliseconds
    time = time.replace(',', '.')
    
    # Try different approaches to extract the frame
    methods = [
        # Method 1: Use -update flag as suggested in the error message
        f"ffmpeg -y -ss {time} -i \"{video_path}\" -frames:v 1 -update 1 \"{image_path}\"",
        
        # Method 2: Explicitly specify the format
        f"ffmpeg -y -ss {time} -i \"{video_path}\" -frames:v 1 -f image2 -update 1 \"{image_path}\"",
        
        # Method 3: Use vframes instead of frames:v
        f"ffmpeg -y -ss {time} -i \"{video_path}\" -vframes 1 \"{image_path}\"",
        
        # Method 4: Use a temporary pattern filename and then rename
        f"ffmpeg -y -ss {time} -i \"{video_path}\" -vframes 1 \"{os.path.dirname(image_path)}/temp%03d.jpg\""
    ]
    
    success = False
    
    for i, method in enumerate(methods):
        try:
            print(f"Trying method {i+1} to extract cover frame...")
            subprocess.run(method, shell=True, check=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
            
            # If using Method 4 (temp filename with pattern), rename the file
            if i == 3:
                temp_file = f"{os.path.dirname(image_path)}/temp001.jpg"
                if os.path.exists(temp_file):
                    shutil.move(temp_file, image_path)
            
            success = True
            print(f"Successfully extracted cover frame using method {i+1}")
            break
            
        except subprocess.CalledProcessError as e:
            print(f"Method {i+1} failed: {e.stderr.decode() if e.stderr else str(e)}")
            continue
    
    if not success:
        print("Failed to extract cover frame using all methods. Attempting fallback...")
        try:
            # Fallback method: Use OpenCV to extract a frame
            import cv2
            
            cap = cv2.VideoCapture(video_path)
            # Convert time string to seconds
            time_parts = time.split(':')
            if len(time_parts) == 3:
                seconds = float(time_parts[0]) * 3600 + float(time_parts[1]) * 60 + float(time_parts[2])
            else:
                seconds = float(time)
                
            # Set position and read frame
            cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
            ret, frame = cap.read()
            
            if ret:
                cv2.imwrite(image_path, frame)
                print("Successfully extracted cover frame using OpenCV fallback")
                success = True
            
            cap.release()
            
        except Exception as e:
            print(f"OpenCV fallback failed: {str(e)}")
            
    if not success:
        raise RuntimeError("Failed to extract cover frame using all available methods")


def escape_ffmpeg_text(text):
    # Escaping single quotes and other special characters for FFmpeg drawtext filter
    return text.replace("'", "\\'").replace(":", "\\:")








def get_seconds_from_timestamp(timestamp):
    try:
        h, m, s = timestamp.split(':')
        s, ms = s.split(',')
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    except ValueError:
        # Return 0 if the timestamp is not parseable
        return 0

def format_timestamp(seconds):
    # Helper function to format seconds back to a timestamp string
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

# def get_time_range(time_range):
#     timestamps = time_range.split(' --> ')
#     if len(timestamps) == 2:
#         start_timestamp, end_timestamp = timestamps
#     elif len(timestamps) == 1:
#         # If there's only one timestamp, use it as the start and add 1 second for the end
#         start_timestamp = timestamps[0]
#         end_timestamp = format_timestamp(get_seconds_from_timestamp(start_timestamp) + 1)
#     else:
#         # Handle unexpected format by setting both start and end to 0
#         start_timestamp, end_timestamp = '00:00:00,000', '00:00:00,000'

#     start_seconds = get_seconds_from_timestamp(start_timestamp)
#     end_seconds = get_seconds_from_timestamp(end_timestamp)
    
#     # Add 1 second to end_timestamp if there's an error in parsing either timestamp
#     if start_seconds == 0 or end_seconds == 0:
#         end_seconds = start_seconds + 1
#         end_timestamp = format_timestamp(end_seconds)

#     return start_seconds, end_seconds


def get_time_range(time_range):
    """
    Updated to handle both old string format and new object format
    """
    if isinstance(time_range, dict):
        # New format: {"start": "HH:MM:SS,mmm", "end": "HH:MM:SS,mmm"}
        start_timestamp = time_range.get("start", "00:00:00,000")
        end_timestamp = time_range.get("end", "00:00:01,000")
    else:
        # Old format: "HH:MM:SS,mmm --> HH:MM:SS,mmm"
        timestamps = time_range.split(' --> ')
        if len(timestamps) == 2:
            start_timestamp, end_timestamp = timestamps
        elif len(timestamps) == 1:
            # If there's only one timestamp, use it as the start and add 1 second for the end
            start_timestamp = timestamps[0]
            end_timestamp = format_timestamp(get_seconds_from_timestamp(start_timestamp) + 1)
        else:
            # Handle unexpected format by setting both start and end to 0
            start_timestamp, end_timestamp = '00:00:00,000', '00:00:01,000'

    start_seconds = get_seconds_from_timestamp(start_timestamp)
    end_seconds = get_seconds_from_timestamp(end_timestamp)
    
    # Add 1 second to end_timestamp if there's an error in parsing either timestamp
    if start_seconds == 0 or end_seconds == 0:
        end_seconds = start_seconds + 1
        end_timestamp = format_timestamp(end_seconds)

    return start_seconds, end_seconds


def get_video_length_alternative(filename):
    from moviepy.editor import VideoFileClip
    import moviepy.editor as mp
    """Returns the length of the video in seconds using moviepy. Returns -1 if unable to determine."""
    try:
        with VideoFileClip(filename) as video:
            return video.duration
    except Exception as e:
        print(f"Warning: Failed to get video length for {filename}. Error: {e}")
        return -1



def get_video_length(filename):
    """Returns the length of the video in seconds or None if unable to determine."""
    try:
        cmd = f"ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 \"{filename}\""
        output = subprocess.check_output(cmd, shell=True, stderr=subprocess.STDOUT)
        video_length = float(output)
        return video_length
    except Exception as e:
        print(f"Warning: Failed to get video length for {filename}. Error: {e}")
        # return None
        return get_video_length_alternative(filename)


def get_video_resolution(video_path):
    cap = cv2.VideoCapture(video_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return width, height


def _parse_size(size_value):
    if not size_value or not isinstance(size_value, str) or "x" not in size_value:
        return None
    parts = size_value.lower().split("x", 1)
    try:
        width = int(parts[0].strip())
        height = int(parts[1].strip())
    except Exception:
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def _prepare_image_reference(image_path, size_value):
    target = _parse_size(size_value)
    if not target:
        return image_path
    target_w, target_h = target
    with Image.open(image_path) as img:
        if img.width == target_w and img.height == target_h:
            return image_path
        scale = min(target_w / img.width, target_h / img.height)
        new_w = max(1, int(img.width * scale))
        new_h = max(1, int(img.height * scale))
        resized = img.convert("RGB").resize((new_w, new_h), Image.LANCZOS)
        canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
        x = (target_w - new_w) // 2
        y = (target_h - new_h) // 2
        canvas.paste(resized, (x, y))

    hasher = hashlib.sha256()
    with open(image_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    suffix = hasher.hexdigest()[:12]
    output_folder = os.path.join(UPLOAD_FOLDER, "ui_assets", "input_references")
    os.makedirs(output_folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(image_path))[0]
    output_path = os.path.join(output_folder, f"{base}_{target_w}x{target_h}_{suffix}.png")
    if not os.path.exists(output_path):
        canvas.save(output_path, format="PNG")
    return output_path


def _extract_moderation_result(response):
    if hasattr(response, "model_dump"):
        data = response.model_dump()
    elif isinstance(response, dict):
        data = response
    else:
        data = {}
    results = data.get("results")
    if not results and hasattr(response, "results"):
        try:
            results = [item.model_dump() if hasattr(item, "model_dump") else item for item in response.results]
        except Exception:
            results = None
    first = results[0] if isinstance(results, list) and results else {}
    flagged = bool(first.get("flagged"))
    categories = first.get("categories") or {}
    scores = first.get("category_scores") or {}
    return {"flagged": flagged, "categories": categories, "category_scores": scores}


def _rewrite_prompt_for_moderation(client, prompt):
    system = (
        "You are a prompt editor. Rewrite user video prompts to comply with OpenAI policies. "
        "Keep the original intent and style as much as possible while removing disallowed content. "
        "Return only the revised prompt, no extra commentary."
    )
    try:
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_REWRITE_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
        )
    except Exception:
        return None
    message = response.choices[0].message if response.choices else None
    content = message.content if message else None
    if not content:
        return None
    return str(content).strip()


def _save_prompt_template(payload):
    os.makedirs(PROMPT_TEMPLATE_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    base = f"prompt_{timestamp}_{digest}"
    template_path = os.path.join(PROMPT_TEMPLATE_DIR, f"{base}.json")
    schema_path = os.path.join(PROMPT_TEMPLATE_DIR, f"{base}.schema.json")
    with open(template_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    with open(schema_path, "w", encoding="utf-8") as handle:
        json.dump(PROMPT_TEMPLATE_SCHEMA, handle, ensure_ascii=False, indent=2)
    return template_path, schema_path


def overlay_logo_on_video(
    video_path,
    logo_path,
    output_path,
    height_ratio=0.1,
    position="top-right",
    bg_opacity=0.5,
    bg_shape="circle",
):
    if not logo_path or not os.path.exists(logo_path):
        raise FileNotFoundError("logo file missing")
    width, height = get_video_resolution(video_path)
    if width <= 0 or height <= 0:
        raise ValueError("invalid video resolution")

    height_ratio = min(max(float(height_ratio), 0.02), 0.4)
    pad = max(0, int(height * 0.02))
    try:
        bg_opacity = float(bg_opacity)
    except Exception:
        bg_opacity = 0.5
    bg_opacity = min(max(bg_opacity, 0.0), 1.0)
    bg_shape = str(bg_shape or "circle")
    if bg_shape not in {"circle", "square"}:
        bg_shape = "circle"

    logo_img = Image.open(logo_path).convert("RGBA")
    if logo_img.height <= 0:
        raise ValueError("invalid logo dimensions")
    target_height = max(1, int(height * height_ratio))
    target_width = max(1, int(target_height * (logo_img.width / logo_img.height)))

    if position == "top-left":
        x_pos, y_pos = pad, pad
    elif position == "bottom-right":
        x_pos, y_pos = width - target_width - pad, height - target_height - pad
    elif position == "bottom-left":
        x_pos, y_pos = pad, height - target_height - pad
    elif position == "center":
        x_pos, y_pos = (width - target_width) // 2, (height - target_height) // 2
    else:
        x_pos, y_pos = width - target_width - pad, pad

    x_pos = min(max(x_pos, 0), max(width - target_width, 0))
    y_pos = min(max(y_pos, 0), max(height - target_height, 0))

    import tempfile

    with tempfile.TemporaryDirectory() as temp_dir:
        scaled_path = os.path.join(temp_dir, "logo.png")
        logo_resized = logo_img.resize((target_width, target_height), Image.LANCZOS)
        alpha = int(255 * bg_opacity)
        logo_bg = Image.new("RGBA", (target_width, target_height), (255, 255, 255, 0))
        if alpha > 0:
            if bg_shape == "square":
                logo_bg = Image.new("RGBA", (target_width, target_height), (255, 255, 255, alpha))
            else:
                draw = ImageDraw.Draw(logo_bg)
                diameter = min(target_width, target_height)
                offset_x = (target_width - diameter) // 2
                offset_y = (target_height - diameter) // 2
                draw.ellipse(
                    [offset_x, offset_y, offset_x + diameter, offset_y + diameter],
                    fill=(255, 255, 255, alpha),
                )
        logo_bg.alpha_composite(logo_resized)
        logo_bg.save(scaled_path, format="PNG")
        overlay_filter = f"overlay=x={x_pos}:y={y_pos}"
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            video_path,
            "-i",
            scaled_path,
            "-filter_complex",
            overlay_filter,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
        ]
        if has_audio_stream(video_path):
            cmd += ["-c:a", "aac", "-b:a", get_audio_bitrate(video_path)]
        else:
            cmd += ["-an"]
        cmd += ["-movflags", "+faststart"]
        cmd.append(output_path)
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def has_audio_stream(video_path):
    command = (
        f"ffprobe -v error -select_streams a "
        f"-show_entries stream=codec_type -of csv=p=0 \"{video_path}\""
    )
    result = subprocess.run(
        command,
        shell=True,
        text=True,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        check=False,
    )
    return bool(result.stdout.strip())


def write_empty_transcription_files(output_json_path, output_srt_path, output_md_path, message):
    os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
    with open(output_json_path, "w", encoding="utf-8") as json_file:
        json.dump([], json_file)
    with open(output_srt_path, "w", encoding="utf-8") as srt_file:
        srt_file.write("")
    with open(output_md_path, "w", encoding="utf-8") as md_file:
        md_file.write(f"{message}\n")


def write_markdown_from_srt(srt_path, md_path, empty_message="No transcription available."):
    if not os.path.exists(srt_path):
        with open(md_path, "w", encoding="utf-8") as md_file:
            md_file.write(f"{empty_message}\n")
        return
    entries = []
    current_time = None
    current_text = []
    with open(srt_path, "r", encoding="utf-8", errors="ignore") as srt_file:
        for line in srt_file:
            stripped = line.strip()
            if not stripped:
                if current_time and current_text:
                    entries.append(f"- {current_time}: {' '.join(current_text)}")
                current_time = None
                current_text = []
                continue
            if stripped.isdigit():
                continue
            if "-->" in stripped:
                current_time = stripped
                current_text = []
                continue
            current_text.append(stripped)
    if current_time and current_text:
        entries.append(f"- {current_time}: {' '.join(current_text)}")
    if not entries:
        entries.append(empty_message)
    with open(md_path, "w", encoding="utf-8") as md_file:
        md_file.write("\n".join(entries) + "\n")


def build_transcription_preview(md_path=None, srt_path=None, max_lines=6):
    def read_lines(path):
        if not path or not os.path.exists(path):
            return None
        lines = []
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                lines.append(stripped)
                if len(lines) >= max_lines:
                    break
        return "\n".join(lines) if lines else None

    md_preview = read_lines(md_path)
    if md_preview:
        return md_preview

    if not srt_path or not os.path.exists(srt_path):
        return None
    lines = []
    with open(srt_path, "r", encoding="utf-8", errors="ignore") as srt_file:
        for line in srt_file:
            stripped = line.strip()
            if not stripped or stripped.isdigit() or "-->" in stripped:
                continue
            lines.append(stripped)
            if len(lines) >= max_lines:
                break
    return "\n".join(lines) if lines else None


def find_latest_caption_outputs(output_folder, base_name):
    srt_pattern = os.path.join(output_folder, f"{base_name}_caption_*.srt")
    json_pattern = os.path.join(output_folder, f"{base_name}_caption_*.json")
    srt_files = glob.glob(srt_pattern)
    json_files = glob.glob(json_pattern)
    latest_srt = max(srt_files, key=os.path.getmtime) if srt_files else None
    latest_json = max(json_files, key=os.path.getmtime) if json_files else None
    return latest_srt, latest_json


def _publication_session_dir(output_folder: str, publication_session_id: int | None, create: bool = False) -> str:
    if not publication_session_id:
        return output_folder
    session_dir = os.path.join(output_folder, "publications", f"session_{int(publication_session_id)}")
    if create:
        os.makedirs(session_dir, exist_ok=True)
    return session_dir


def _publication_session_publish_dir(video_path: str, publication_session_id: int | None = None) -> str:
    if not publication_session_id:
        return _get_publish_dir(video_path)
    publish_dir = os.path.join(
        _publication_session_dir(os.path.dirname(video_path), publication_session_id, create=True),
        "publish",
    )
    os.makedirs(publish_dir, exist_ok=True)
    return publish_dir


def _transcription_variant_paths(
    output_folder: str,
    base_name: str,
    variant: str,
    publication_session_id: int | None = None,
    create: bool = False,
) -> tuple[str, str, str]:
    folder = _publication_session_dir(output_folder, publication_session_id, create=create)
    suffix = "mixed_polished" if variant == "polished" else "mixed"
    return (
        os.path.join(folder, f"{base_name}_{suffix}.json"),
        os.path.join(folder, f"{base_name}_{suffix}.srt"),
        os.path.join(folder, f"{base_name}_{suffix}.md"),
    )


def find_latest_transcription_outputs(
    output_folder,
    base_name,
    *,
    use_polished: bool = True,
    publication_session_id: int | None = None,
):
    if not output_folder or not base_name:
        return None, None

    def latest_pair(json_patterns: list[str], *, polished: bool) -> tuple[str | None, str | None]:
        pairs: list[tuple[float, str, str]] = []
        for pattern in json_patterns:
            for json_path in glob.glob(pattern):
                basename = os.path.basename(json_path)
                is_polished = "_mixed_polished" in basename
                if polished != is_polished:
                    continue
                srt_path = os.path.splitext(json_path)[0] + ".srt"
                if not os.path.exists(srt_path):
                    continue
                pairs.append((max(os.path.getmtime(json_path), os.path.getmtime(srt_path)), json_path, srt_path))
        if not pairs:
            return None, None
        _mtime, json_path, srt_path = max(pairs, key=lambda item: item[0])
        return json_path, srt_path

    raw_json = None
    raw_srt = None
    if publication_session_id:
        session_json, session_srt, _ = _transcription_variant_paths(
            output_folder,
            base_name,
            "mixed",
            publication_session_id,
        )
        if os.path.exists(session_json) and os.path.exists(session_srt):
            raw_json, raw_srt = session_json, session_srt

    if not raw_json:
        default_json = os.path.join(output_folder, f"{base_name}_mixed.json")
        default_srt = os.path.join(output_folder, f"{base_name}_mixed.srt")
        if os.path.exists(default_json) and os.path.exists(default_srt):
            raw_json, raw_srt = default_json, default_srt

    if not raw_json:
        raw_json, raw_srt = latest_pair(
            [
                os.path.join(output_folder, f"{base_name}_mixed*.json"),
                os.path.join(output_folder, "*_mixed*.json"),
            ],
            polished=False,
        )

    if use_polished:
        base_polished_json, base_polished_srt, _ = _transcription_variant_paths(output_folder, base_name, "polished")
        polished_json, polished_srt = None, None
        if os.path.exists(base_polished_json) and os.path.exists(base_polished_srt):
            polished_json, polished_srt = base_polished_json, base_polished_srt
        latest_polished_json, latest_polished_srt = latest_pair(
            [
                os.path.join(output_folder, f"{base_name}_mixed_polished.json"),
                os.path.join(output_folder, "*_mixed_polished.json"),
            ],
            polished=True,
        )
        if latest_polished_json and latest_polished_srt:
            if not polished_json or (
                max(os.path.getmtime(latest_polished_json), os.path.getmtime(latest_polished_srt))
                > max(os.path.getmtime(polished_json), os.path.getmtime(polished_srt))
            ):
                polished_json, polished_srt = latest_polished_json, latest_polished_srt

        if polished_json and polished_srt:
            return polished_json, polished_srt

    return raw_json, raw_srt


def _normalize_transcription_language(value: object | None) -> str | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    if raw in {"yue", "zh-yue", "yue-hk", "zh-yue-hk"}:
        return "yue"
    if raw in {"zh", "zho", "cmn", "zh-cn", "zh-tw", "zh-hk", "zh-mo", "zh-hans", "zh-hant"}:
        return "zh"
    if raw in {"en", "ja", "ko", "vi", "ar", "fr", "es", "ru"}:
        return raw
    return raw


def _summarize_transcription_languages(json_path: str | None) -> tuple[str | None, list[dict[str, int]]]:
    if not json_path or not os.path.exists(json_path):
        return None, []
    try:
        with open(json_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return None, []

    if isinstance(payload, dict):
        items = payload.get("items") or payload.get("subtitles") or payload.get("segments") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []

    counts: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        lang = _normalize_transcription_language(item.get("lang") or item.get("language"))
        if not lang:
            continue
        counts[lang] = counts.get(lang, 0) + 1

    if not counts:
        return None, []

    primary = max(counts.items(), key=lambda pair: pair[1])[0]
    summary = [
        {"language": lang, "count": count}
        for lang, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    return primary, summary


def _build_transcription_language_map(json_path: str | None) -> dict[tuple[str, str], str]:
    if not json_path or not os.path.exists(json_path):
        return {}
    try:
        with open(json_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}

    if isinstance(payload, dict):
        items = payload.get("items") or payload.get("subtitles") or payload.get("segments") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []

    mapping: dict[tuple[str, str], str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        if not start or not end:
            continue
        lang = _normalize_transcription_language(item.get("lang") or item.get("language"))
        if not lang:
            continue
        mapping[(str(start), str(end))] = lang
    return mapping


def _speaker_lang_key(value: str | None) -> str | None:
    if not value:
        return None
    raw = str(value).strip().lower()
    if raw in {"zh", "zh-hant", "zh_hant", "zh-hans", "zh_hans", "zh-cn", "zh-tw", "zh-hk", "zh-mo"}:
        return "zh"
    if raw in {"yue", "zh-yue", "yue-hk", "zh-yue-hk"}:
        return "yue"
    return subtitle_language_family(value) or raw


def _prepare_speaker_json(
    json_path: str,
    output_dir: str,
    slot_language: str,
    text_key: str | None,
    speaker_map: dict[tuple[str, str], str],
    icon: str = "🔊",
) -> str:
    if not speaker_map or not json_path or not os.path.exists(json_path):
        return json_path
    try:
        with open(json_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return json_path

    if isinstance(payload, dict):
        items = payload.get("items") or payload.get("subtitles") or payload.get("segments") or []
        container = payload
    elif isinstance(payload, list):
        items = payload
        container = None
    else:
        return json_path

    slot_key = _speaker_lang_key(slot_language)
    if not slot_key:
        return json_path

    modified = False
    for item in items:
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        if not start or not end:
            continue
        original_lang = _speaker_lang_key(speaker_map.get((str(start), str(end))))
        if not original_lang or original_lang != slot_key:
            continue

        tokens = item.get("tokens")
        if isinstance(tokens, list):
            if tokens and isinstance(tokens[0], dict) and tokens[0].get("type") == "speaker":
                # Ensure the speaker token carries a non-empty glyph so downstream
                # token normalization (e.g. kana-affix splitting) doesn't drop it.
                if not tokens[0].get("text"):
                    tokens[0]["text"] = icon
                    modified = True
                continue
            item["tokens"] = [{"text": icon, "type": "speaker"}] + tokens
            modified = True
            continue

        key = text_key or "text"
        text_value = None
        if key in item and isinstance(item[key], str):
            text_value = item[key]
        elif "text" in item and isinstance(item["text"], str):
            text_value = item["text"]

        if text_value:
            item["tokens"] = [
                {"text": icon, "type": "speaker"},
                {"text": text_value},
            ]
            modified = True
            continue

    if not modified:
        return json_path

    os.makedirs(output_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(json_path))[0]
    safe_lang = slot_language.replace("/", "_")
    output_path = os.path.join(output_dir, f"{base_name}_speaker_{safe_lang}.json")
    try:
        with open(output_path, "w", encoding="utf-8") as handle:
            json.dump(container if container is not None else items, handle, ensure_ascii=False, indent=2)
    except Exception:
        return json_path
    return output_path


def build_srt_preview_with_timestamps(srt_path, max_entries=6):
    if not srt_path or not os.path.exists(srt_path):
        return None
    preview_lines = []
    with open(srt_path, "r", encoding="utf-8", errors="ignore") as handle:
        block = []
        for raw in handle:
            line = raw.strip()
            if not line:
                if block:
                    preview_lines.append(block)
                    block = []
                continue
            block.append(line)
        if block:
            preview_lines.append(block)

    lines = []
    for block in preview_lines:
        if not block:
            continue
        time_line = next((b for b in block if "-->" in b), None)
        if not time_line:
            continue
        parts = [p.strip() for p in time_line.split("-->")]
        if len(parts) != 2:
            continue
        text_lines = [b for b in block if b != time_line and not b.isdigit()]
        text = " ".join(text_lines).strip()
        if not text:
            continue
        lines.append(f"- {parts[0]} --> {parts[1]}: {text}")
        if len(lines) >= max_entries:
            break
    return "\n".join(lines) if lines else None


def _load_subtitle_payload(json_path: str) -> tuple[dict | None, list[dict], str | None]:
    if not json_path or not os.path.exists(json_path):
        return None, [], None
    try:
        with open(json_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return None, [], None

    if isinstance(payload, dict):
        for key in ("items", "subtitles", "segments"):
            value = payload.get(key)
            if isinstance(value, list):
                return payload, value, key
        return payload, [], None
    if isinstance(payload, list):
        return None, payload, None
    return None, [], None


def _write_subtitle_payload(json_path: str, payload: dict | None, items: list[dict], container_key: str | None) -> None:
    if payload is None:
        data = items
    else:
        if container_key:
            payload[container_key] = items
        data = payload
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def _write_srt_from_items(items: list[dict], output_path: str, text_key: str | None = None) -> None:
    blocks = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        if not start or not end:
            continue
        if text_key:
            text_value = item.get(text_key)
        else:
            text_value = item.get("text")
        text = "" if text_value is None else str(text_value)
        blocks.append(f"{index}\n{start} --> {end}\n{text}")
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write("\n\n".join(blocks).strip() + "\n")


_SRT_TIMESTAMP_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$")


def _normalize_srt_timestamp(value: object) -> str | None:
    match = _SRT_TIMESTAMP_RE.match(str(value or "").strip())
    if not match:
        return None
    return f"{match.group(1)}:{match.group(2)}:{match.group(3)},{match.group(4)}"


def _srt_timestamp_seconds(value: object) -> float | None:
    normalized = _normalize_srt_timestamp(value)
    if not normalized:
        return None
    hours, minutes, rest = normalized.split(":")
    seconds, millis = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0


def _subtitle_midpoint(item: dict) -> float | None:
    start = _srt_timestamp_seconds(item.get("start"))
    end = _srt_timestamp_seconds(item.get("end"))
    if start is None or end is None:
        return None
    return (start + end) / 2.0


def _nearest_subtitle_item(items: list[dict], midpoint: float | None) -> dict | None:
    if midpoint is None:
        return items[0] if items else None
    candidates: list[tuple[float, dict]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_midpoint = _subtitle_midpoint(item)
        if item_midpoint is None:
            continue
        candidates.append((abs(item_midpoint - midpoint), item))
    if not candidates:
        return items[0] if items else None
    return min(candidates, key=lambda pair: pair[0])[1]


def _validated_resegmented_subtitle_items(
    original_items: list[dict],
    candidate_items: list[dict],
    *,
    max_end_seconds: float | None = None,
    enforce_original_span: bool = True,
) -> list[dict] | None:
    original_valid = [item for item in original_items if isinstance(item, dict)]
    if not original_valid or not candidate_items:
        return None
    if len(candidate_items) > max(len(original_valid) * 3, len(original_valid) + 12):
        return None

    original_start = _srt_timestamp_seconds(original_valid[0].get("start"))
    original_end = _srt_timestamp_seconds(original_valid[-1].get("end"))
    if original_start is None or original_end is None or original_end <= original_start:
        return None
    if not enforce_original_span and max_end_seconds is not None:
        upper_end = max_end_seconds
    else:
        upper_end = original_end
        if max_end_seconds is not None and max_end_seconds > upper_end:
            upper_end = max_end_seconds

    cleaned: list[dict] = []
    previous_end: float | None = None
    for candidate in candidate_items:
        if not isinstance(candidate, dict):
            return None
        start_text = _normalize_srt_timestamp(candidate.get("start"))
        end_text = _normalize_srt_timestamp(candidate.get("end"))
        start_seconds = _srt_timestamp_seconds(start_text)
        end_seconds = _srt_timestamp_seconds(end_text)
        text = str(candidate.get("text") or "").strip()
        if not start_text or not end_text or start_seconds is None or end_seconds is None:
            return None
        if end_seconds <= start_seconds or not text:
            return None
        if previous_end is not None and start_seconds < previous_end - 0.05:
            return None
        lower_start = original_start - 0.5 if enforce_original_span else -0.05
        end_tolerance = 0.75 if enforce_original_span else 0.05
        if start_seconds < lower_start or end_seconds > upper_end + end_tolerance:
            return None

        nearest = _nearest_subtitle_item(original_valid, (start_seconds + end_seconds) / 2.0)
        merged = dict(nearest or {})
        merged["start"] = start_text
        merged["end"] = end_text
        merged["text"] = text
        if nearest:
            for lang_key in ("language", "lang"):
                if lang_key in nearest and lang_key not in merged:
                    merged[lang_key] = nearest[lang_key]
        cleaned.append(merged)
        previous_end = end_seconds

    cleaned_start = _srt_timestamp_seconds(cleaned[0].get("start"))
    cleaned_end = _srt_timestamp_seconds(cleaned[-1].get("end"))
    if cleaned_start is None or cleaned_end is None:
        return None
    if enforce_original_span:
        if abs(cleaned_start - original_start) > 1.0:
            return None
        if cleaned_end < original_end - 1.0 or cleaned_end > upper_end + 0.75:
            return None
    return cleaned


def _merge_subtitle_polish_items(
    original_items: list[dict],
    polished_items: list[dict],
    *,
    allow_resegment: bool,
    max_end_seconds: float | None = None,
) -> tuple[list[dict], str]:
    if len(polished_items) == len(original_items):
        for idx, item in enumerate(original_items):
            if not isinstance(item, dict):
                continue
            candidate = polished_items[idx]
            if isinstance(candidate, dict) and candidate.get("text") is not None:
                item["text"] = str(candidate.get("text"))
        return original_items, "same_count"

    if allow_resegment:
        resegmented = _validated_resegmented_subtitle_items(
            original_items,
            polished_items,
            max_end_seconds=max_end_seconds,
        )
        if resegmented:
            return resegmented, "resegmented"

    mapped = {}
    for candidate in polished_items:
        if not isinstance(candidate, dict):
            continue
        key = (candidate.get("start"), candidate.get("end"))
        if key[0] and key[1]:
            mapped[key] = candidate
    for item in original_items:
        if not isinstance(item, dict):
            continue
        key = (item.get("start"), item.get("end"))
        if key in mapped and mapped[key].get("text") is not None:
            item["text"] = str(mapped[key].get("text"))
    return original_items, "timestamp_mapped"


def _items_to_srt_text(items: list[dict], text_key: str = "text") -> str:
    blocks = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        if not start or not end:
            continue
        text_value = item.get(text_key)
        text = "" if text_value is None else str(text_value)
        blocks.append(f"{index}\n{start} --> {end}\n{text}")
    return "\n\n".join(blocks).strip() + ("\n" if blocks else "")


def _parse_srt_edit_text(text: str) -> list[dict]:
    blocks = re.split(r"\n\s*\n", str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip())
    items: list[dict] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        time_index = next((idx for idx, line in enumerate(lines) if "-->" in line), None)
        if time_index is None:
            continue
        parts = [part.strip() for part in lines[time_index].split("-->", 1)]
        if len(parts) != 2 or not parts[0] or not parts[1]:
            continue
        text_lines = [
            line
            for idx, line in enumerate(lines)
            if idx > time_index and not line.strip().isdigit()
        ]
        items.append({"start": parts[0], "end": parts[1], "text": "\n".join(text_lines).strip()})
    return items


def _validated_imported_subtitle_items(
    items: list[dict],
    *,
    language_code: str,
    max_end_seconds: float | None = None,
) -> list[dict] | None:
    if not items or len(items) > 10000:
        return None
    normalized_language = _normalize_transcription_language(language_code) or "mixed"
    cleaned: list[dict] = []
    previous_end: float | None = None
    for candidate in items:
        if not isinstance(candidate, dict):
            return None
        start_text = _normalize_srt_timestamp(candidate.get("start"))
        end_text = _normalize_srt_timestamp(candidate.get("end"))
        start_seconds = _srt_timestamp_seconds(start_text)
        end_seconds = _srt_timestamp_seconds(end_text)
        text = str(candidate.get("text") or "").strip()
        if not start_text or not end_text or start_seconds is None or end_seconds is None:
            return None
        if start_seconds < 0 or end_seconds <= start_seconds or not text:
            return None
        if previous_end is not None and start_seconds < previous_end - 0.05:
            return None
        if max_end_seconds is not None and end_seconds > max_end_seconds + 0.1:
            return None
        cleaned.append(
            {
                "start": start_text,
                "end": end_text,
                "lang": normalized_language,
                "text": text,
            }
        )
        previous_end = end_seconds
    return cleaned


def _merge_edited_subtitle_items(original_items: list[dict], edited_items: list[dict]) -> list[dict]:
    if len(original_items) == len(edited_items):
        merged = []
        for original, edited in zip(original_items, edited_items):
            item = dict(original) if isinstance(original, dict) else {}
            item["text"] = edited.get("text", "")
            merged.append(item)
        return merged
    mapped = {
        (item.get("start"), item.get("end")): item
        for item in edited_items
        if isinstance(item, dict) and item.get("start") and item.get("end")
    }
    merged = []
    for original in original_items:
        item = dict(original) if isinstance(original, dict) else {}
        edited = mapped.get((item.get("start"), item.get("end")))
        if edited is not None:
            item["text"] = edited.get("text", "")
        merged.append(item)
    return merged


def _resolve_translation_text_key(language: str, item: dict) -> str:
    if language in {"zh", "zh-Hant", "zh-Hans"}:
        preferred = "zh"
    else:
        preferred = language
    if preferred in item:
        return preferred
    for key in ("ja", "en", "zh", "ar", "ko", "es", "fr", "ru", "vi", "yue"):
        if key in item:
            return key
    return preferred


def find_latest_caption_frames_dir(output_folder, base_name):
    if not output_folder or not base_name:
        return None
    candidates = []
    default_dir = os.path.join(output_folder, f"{base_name}_captioning_frames")
    if os.path.isdir(default_dir):
        candidates.append(default_dir)
    pattern = os.path.join(output_folder, f"{base_name}_captioning_frames_*")
    for path in glob.glob(pattern):
        if os.path.isdir(path):
            candidates.append(path)
    if not candidates:
        return None
    scored = []
    for path in candidates:
        files = list_caption_frame_files(path)
        if files:
            scored.append((len(files), os.path.getmtime(path), path))
    if scored:
        scored.sort(reverse=True)
        return scored[0][2]
    return max(candidates, key=os.path.getmtime)


def list_caption_frame_files(output_dir):
    if not output_dir or not os.path.isdir(output_dir):
        return []
    files = [
        os.path.join(output_dir, name)
        for name in os.listdir(output_dir)
        if name.lower().endswith((".jpg", ".jpeg", ".png"))
    ]
    files = sorted(files)
    preferred = [path for path in files if "-R" not in os.path.basename(path)]
    return preferred or files


def load_caption_entries(json_path, srt_path):
    if json_path and os.path.exists(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            entries = []
            if isinstance(data, list):
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    text = item.get("text") or item.get("caption")
                    if not text:
                        continue
                    entries.append({
                        "start": item.get("start"),
                        "end": item.get("end"),
                        "text": text,
                    })
            if entries:
                return entries
        except Exception:
            pass
    if not srt_path or not os.path.exists(srt_path):
        return []
    entries = []
    current = None
    buffer = []
    with open(srt_path, "r", encoding="utf-8", errors="ignore") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                if current:
                    current["text"] = " ".join(buffer).strip()
                    entries.append(current)
                current = None
                buffer = []
                continue
            if line.isdigit():
                continue
            if "-->" in line:
                parts = [part.strip() for part in line.split("-->")]
                if len(parts) == 2:
                    current = {"start": parts[0], "end": parts[1], "text": ""}
                continue
            if current is not None:
                buffer.append(line)
    if current:
        current["text"] = " ".join(buffer).strip()
        entries.append(current)
    return entries


def build_caption_frame_payload(output_folder, base_name, json_path, srt_path):
    frames_dir = find_latest_caption_frames_dir(output_folder, base_name)
    frame_files = list_caption_frame_files(frames_dir)
    entries = load_caption_entries(json_path, srt_path)
    payload = []
    for idx, path in enumerate(frame_files):
        url = media_url_for_path(path)
        if not url:
            continue
        entry = entries[idx] if idx < len(entries) else {}
        payload.append({
            "url": url,
            "text": entry.get("text"),
            "start": entry.get("start"),
            "end": entry.get("end"),
        })
    return payload


def list_keyframe_files(output_dir):
    if not output_dir or not os.path.isdir(output_dir):
        return []
    files = [
        os.path.join(output_dir, name)
        for name in os.listdir(output_dir)
        if name.lower().endswith((".jpg", ".jpeg", ".png"))
    ]
    return sorted(files)


def clean_keyframe_dir(output_dir):
    os.makedirs(output_dir, exist_ok=True)
    for name in os.listdir(output_dir):
        if name.lower().endswith((".jpg", ".jpeg", ".png")):
            os.remove(os.path.join(output_dir, name))


def extract_keyframes_scene(input_file, output_dir, scene_threshold=0.35):
    command = (
        f'ffmpeg -y -i "{input_file}" '
        f'-vf "select=\'gt(scene,{scene_threshold})\',scale=480:-2" '
        f'-vsync vfr -q:v 3 "{output_dir}/scene_%03d.jpg"'
    )
    subprocess.run(command, shell=True, check=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)


def extract_keyframes_uniform(input_file, output_dir, target_count=8, duration=None):
    if not duration or duration <= 0:
        duration = None
    if duration:
        fps = target_count / duration
        fps = max(min(fps, 8.0), 0.2)
    else:
        fps = 1.0
    command = (
        f'ffmpeg -y -i "{input_file}" '
        f'-vf "fps={fps},scale=480:-2" '
        f'-frames:v {target_count} -q:v 3 "{output_dir}/uniform_%03d.jpg"'
    )
    subprocess.run(command, shell=True, check=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)


def extract_keyframes_opencv(input_file, output_dir, target_count=8):
    cap = cv2.VideoCapture(input_file)
    if not cap.isOpened():
        raise RuntimeError("Failed to open video for keyframe extraction.")
    total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    fps = cap.get(cv2.CAP_PROP_FPS)
    duration = None
    if fps and fps > 0 and total_frames and total_frames > 0:
        duration = total_frames / fps
    if duration and duration > 0:
        times = [(i + 0.5) * duration / target_count for i in range(target_count)]
        for idx, t in enumerate(times):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ret, frame = cap.read()
            if not ret:
                continue
            cv2.imwrite(os.path.join(output_dir, f"cv_{idx:03d}.jpg"), frame)
    elif total_frames and total_frames > 0:
        indices = [int((i + 0.5) * total_frames / target_count) for i in range(target_count)]
        for idx, frame_idx in enumerate(indices):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if not ret:
                continue
            cv2.imwrite(os.path.join(output_dir, f"cv_{idx:03d}.jpg"), frame)
    else:
        cap.release()
        raise RuntimeError("Unable to determine video duration for keyframes.")
    cap.release()


def extract_keyframes(input_file, output_dir, target_count=8):
    clean_keyframe_dir(output_dir)
    duration = get_video_length(input_file)

    try:
        extract_keyframes_scene(input_file, output_dir)
        frames = list_keyframe_files(output_dir)
        if len(frames) >= max(3, min(target_count, 6)):
            return frames, "scene"
    except Exception:
        frames = []

    clean_keyframe_dir(output_dir)
    try:
        extract_keyframes_uniform(input_file, output_dir, target_count=target_count, duration=duration)
        frames = list_keyframe_files(output_dir)
        if frames:
            return frames, "uniform"
    except Exception:
        frames = []

    clean_keyframe_dir(output_dir)
    extract_keyframes_opencv(input_file, output_dir, target_count=target_count)
    frames = list_keyframe_files(output_dir)
    return frames, "opencv"




def convert_time_to_seconds(time_str):
    """
    Convert a timestamp from "HH:MM:SS,mmm" format to seconds.
    """
    hours, minutes, seconds = time_str.split(':')
    seconds, milliseconds = seconds.split(',')
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(milliseconds) / 1000



# def adjust_teaser_range(teaser_start, teaser_end, subtitles, video_length, max_length=4, min_length=2):
#     """
#     Adjust the teaser range based on subtitle timings, treating start and end as equivalent time points.
#     """
#     print("Adjusting teaser range...")

#     teaser_start_td = timedelta(seconds=teaser_start)
#     teaser_end_td = timedelta(seconds=teaser_end)
#     video_length_td = timedelta(seconds=video_length)

#     # Get all subtitle boundaries (start and end) as a sorted list of time points
#     subtitle_boundaries = sorted({timedelta(seconds=s['start']) for s in subtitles} | {timedelta(seconds=s['end']) for s in subtitles})

#     # Function to find closest subtitle boundary for adjustment
#     def find_adjustment(time, adjust_end=True, increase=True):
#         if adjust_end:
#             if increase:
#                 # Extend end: find the next boundary after current end
#                 return next((t for t in subtitle_boundaries if t > time), None)
#             else:
#                 # Reduce end: find the last boundary before current end
#                 return next((t for t in reversed(subtitle_boundaries) if t < time), None)
#         else:
#             if increase:
#                 # Extend start: find the last boundary before current start
#                 return next((t for t in reversed(subtitle_boundaries) if t < time), None)
#             else:
#                 # Reduce start: find the next boundary after current start
#                 return next((t for t in subtitle_boundaries if t > time), None)
    

#     # Adjusting for too long teaser
#     while teaser_end_td - teaser_start_td > timedelta(seconds=max_length):
#         new_end = find_adjustment(teaser_end_td, adjust_end=True, increase=False)
#         if new_end and new_end - teaser_start_td >= timedelta(seconds=min_length):
#             teaser_end_td = new_end
#         else:
#             new_start = find_adjustment(teaser_start_td, adjust_end=False, increase=False)
#             if new_start and teaser_end_td - new_start >= timedelta(seconds=min_length):
#                 teaser_start_td = new_start
#             else:
#                 break

#     # Adjusting for too short teaser
#     while teaser_end_td - teaser_start_td < timedelta(seconds=min_length):
#         new_end = find_adjustment(teaser_end_td, adjust_end=True, increase=True)
#         if new_end and new_end - teaser_start_td <= timedelta(seconds=max_length) and new_end <= video_length_td:
#             teaser_end_td = new_end
#         else:
#             new_start = find_adjustment(teaser_start_td, adjust_end=False, increase=True)
#             if new_start and teaser_end_td - new_start <= timedelta(seconds=max_length) and new_start >= 0:
#                 teaser_start_td = new_start
#             else:
#                 break  # No suitable adjustment found

#     return teaser_start_td.total_seconds(), teaser_end_td.total_seconds()

def adjust_teaser_range(teaser_start, teaser_end, subtitles, video_length, max_length=4, min_length=2):
    """
    Adjust the teaser range based on subtitle timings, treating start and end as equivalent time points.
    """
    teaser_start_td = timedelta(seconds=teaser_start)
    teaser_end_td = timedelta(seconds=teaser_end)
    video_length_td = timedelta(seconds=video_length)

    subtitle_boundaries = sorted({timedelta(seconds=s['start']) for s in subtitles} | {timedelta(seconds=s['end']) for s in subtitles})

    def find_adjustment(time, adjust_end=True, increase=True):
        if adjust_end:
            if increase:
                return next((t for t in subtitle_boundaries if t > time), None)
            else:
                return next((t for t in reversed(subtitle_boundaries) if t < time), None)
        else:
            if increase:
                return next((t for t in reversed(subtitle_boundaries) if t < time), None)
            else:
                return next((t for t in subtitle_boundaries if t > time), None)
    
    while teaser_end_td - teaser_start_td > timedelta(seconds=max_length):
        new_end = find_adjustment(teaser_end_td, adjust_end=True, increase=False)
        if new_end and new_end - teaser_start_td >= timedelta(seconds=min_length):
            teaser_end_td = new_end
        else:
            new_start = find_adjustment(teaser_start_td, adjust_end=False, increase=False)
            if new_start and teaser_end_td - new_start >= timedelta(seconds=min_length):
                teaser_start_td = new_start
            else:
                break

    while teaser_end_td - teaser_start_td < timedelta(seconds=min_length):
        new_end = find_adjustment(teaser_end_td, adjust_end=True, increase=True)
        if new_end and new_end - teaser_start_td <= timedelta(seconds=max_length) and new_end <= video_length_td:
            teaser_end_td = new_end
        else:
            new_start = find_adjustment(teaser_start_td, adjust_end=False, increase=True)
            if new_start and teaser_end_td - new_start <= timedelta(seconds=max_length) and new_start >= timedelta(seconds=0):
                teaser_start_td = new_start
            else:
                break

    return teaser_start_td.total_seconds(), teaser_end_td.total_seconds()


# def calculate_optimal_teaser_range(metadata_path, subtitle_json_path, video_length):
#     """
#     Calculate an optimized teaser range based on the video's metadata and subtitle timings.
#     """

#     print("Calculating optimal teaser time...")
#     try:
#         with open(metadata_path, 'r') as meta_file:
#             metadata = json.load(meta_file)
#             teaser = metadata["teaser"].split(" --> ")
#             teaser_start, teaser_end = convert_time_to_seconds(teaser[0]), convert_time_to_seconds(teaser[1])
            
#             teaser_start = max(teaser_start, 0)
#             teaser_end = min(teaser_end, video_length)

#         with open(subtitle_json_path, 'r') as sub_file:
#             subtitles = json.load(sub_file)
#             subtitles = [{'start': convert_time_to_seconds(sub['start']), 'end': convert_time_to_seconds(sub['end'])} for sub in subtitles]

#         adjusted_start, adjusted_end = adjust_teaser_range(teaser_start, teaser_end, subtitles, video_length)

#         return adjusted_start, adjusted_end
#     except Exception as e:
#         print(f"Error adjusting teaser range: {e}")
#         # Return default range if there's an error
#         default_start, default_end = 0, calculate_optimal_repeat_sec(subtitle_json_path)
#         return default_start, default_end

def calculate_optimal_teaser_range(metadata_path, subtitle_json_path, video_length):
    """
    Calculate an optimized teaser range based on the video's metadata and subtitle timings.
    Updated to handle new JSON format.
    """
    print("Calculating optimal teaser time...")
    try:
        with open(metadata_path, 'r') as meta_file:
            metadata = json.load(meta_file)
            teaser = metadata["teaser"]
            
            # Handle both old and new format
            if isinstance(teaser, dict):
                # New format: {"start": "HH:MM:SS,mmm", "end": "HH:MM:SS,mmm"}
                teaser_start = convert_time_to_seconds(teaser["start"])
                teaser_end = convert_time_to_seconds(teaser["end"])
            else:
                # Old format: "HH:MM:SS,mmm --> HH:MM:SS,mmm"
                teaser_parts = teaser.split(" --> ")
                teaser_start = convert_time_to_seconds(teaser_parts[0])
                teaser_end = convert_time_to_seconds(teaser_parts[1])
            
            teaser_start = max(teaser_start, 0)
            teaser_end = min(teaser_end, video_length)

        with open(subtitle_json_path, 'r') as sub_file:
            subtitles = json.load(sub_file)
            subtitles = [{'start': convert_time_to_seconds(sub['start']), 'end': convert_time_to_seconds(sub['end'])} for sub in subtitles]

        adjusted_start, adjusted_end = adjust_teaser_range(teaser_start, teaser_end, subtitles, video_length)

        return adjusted_start, adjusted_end
    except Exception as e:
        print(f"Error adjusting teaser range: {e}")
        # Return default range if there's an error
        default_start, default_end = 0, calculate_optimal_repeat_sec(subtitle_json_path)
        return default_start, default_end

def calculate_optimal_repeat_sec(subtitle_json_path):
    with open(subtitle_json_path, 'r') as file:
        subtitles = json.load(file)

    # Initialize thresholds
    min_threshold = timedelta(seconds=2)
    optimal_threshold = timedelta(seconds=3)
    max_threshold = timedelta(seconds=4)
    
    video_start = datetime.strptime("00:00:00,000", "%H:%M:%S,%f")
    optimal_duration = 0
    min_duration_over_two = 0  # Track if we have a duration over 2 seconds

    print("Calculating optimal repeat time...")
    for subtitle in subtitles:
        start_time = datetime.strptime(subtitle["start"], "%H:%M:%S,%f")
        end_time = datetime.strptime(subtitle["end"], "%H:%M:%S,%f")
        current_duration = (end_time - video_start).total_seconds()

        if optimal_threshold.total_seconds() < current_duration <= max_threshold.total_seconds():
            return current_duration  # Return this duration if it's within the optimal range (over 3 but not over 4)

        if min_threshold.total_seconds() < current_duration <= optimal_threshold.total_seconds():
            min_duration_over_two = max(min_duration_over_two, current_duration)  # Update if this is the largest duration over 2 but under 3

    # If we found a duration over 2 but under 3 seconds, return it
    if min_duration_over_two > 0:
        return min_duration_over_two

    # If no duration is found within the optimal or acceptable range, default to 2 seconds
    return 3.0

def repeat_start_of_video(video_path, repeat_sec, output_path):
    # repeat_command = [
    #     "ffmpeg", "-y", "-i", video_path, "-filter_complex",
    #     f"[0:v]trim=0:{repeat_sec},setpts=PTS-STARTPTS[first3v];[0:a]atrim=0:{repeat_sec},asetpts=PTS-STARTPTS[first3a];"
    #     f"[first3v][0:v]concat=n=2:v=1:a=0[finalv];[first3a][0:a]concat=n=2:v=0:a=1[finala]",
    #     "-map", "[finalv]", "-map", "[finala]", output_path
    # ]
    # subprocess.run(repeat_command, check=True)
    repeat_command = [
        "ffmpeg", "-y", "-i", video_path, "-filter_complex",
        f"[0:v]trim=0:{repeat_sec},setpts=PTS-STARTPTS[first3v];[0:a]atrim=0:{repeat_sec},asetpts=PTS-STARTPTS[first3a];"
        f"[first3v][0:v]concat=n=2:v=1:a=0[finalv];[first3a][0:a]concat=n=2:v=0:a=1[finala]",
        "-map", "[finalv]", "-map", "[finala]", "-movflags", "+faststart", output_path  # Add here
    ]

# def insert_video_segment_at_start(video_path, start_time, end_time, output_path):
#     """
#     Inserts a specific segment of a video at the beginning of the original video.

#     Args:
#     - video_path: Path to the input video file.
#     - start_time: Start time of the segment to insert (in seconds).
#     - end_time: End time of the segment to insert (in seconds).
#     - output_path: Path to save the output video with the segment inserted at the start.
#     """

#     print("Adding teaser...")

#     # Correctly format the ffmpeg command
#     ffmpeg_command = (
#         f'ffmpeg -y -i "{video_path}" -filter_complex '
#         f'"[0:v]trim=start={start_time}:end={end_time},setpts=PTS-STARTPTS[firstv];'
#         f'[0:a]atrim=start={start_time}:end={end_time},asetpts=PTS-STARTPTS[firsta];'
#         f'[firstv][0:v]concat=n=2:v=1:a=0[finalv];'
#         f'[firsta][0:a]concat=n=2:v=0:a=1[finala]" '
#         f'-map "[finalv]" -map "[finala]" "{output_path}"'
#     )

#     try:
#         # Execute the ffmpeg command
#         subprocess.run(ffmpeg_command, check=True, shell=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
#         print("Segment successfully inserted at the start of the video.")
#     except subprocess.CalledProcessError as e:
#         print(f"An error occurred: {e.stderr.decode()}\nReturning the original file.")
#         # Use shutil.copy2 to copy the original file to the output path, preserving metadata
#         shutil.copy2(video_path, output_path)
#         # return output_path  # Return the path to the copied original file

#         # return video_path

#     return output_path

def insert_video_segment_at_start(video_path, start_time, end_time, output_path):
    """
    Inserts a specific segment of a video at the beginning of the original video.
    
    Args:
    - video_path: Path to the input video file.
    - start_time: Start time of the segment to insert (in seconds).
    - end_time: End time of the segment to insert (in seconds).
    - output_path: Path to save the output video with the segment inserted at the start.
    """
    import os
    import subprocess
    import shutil
    import tempfile

    print("Adding teaser...")
    
    # Create temporary directory for intermediate files
    with tempfile.TemporaryDirectory() as temp_dir:
        # First extract the segment to a separate file with the same codec
        segment_path = os.path.join(temp_dir, "segment.mp4")
        extract_cmd = (
            f'ffmpeg -y -i "{video_path}" -ss {start_time} -to {end_time} '
            f'-c:v libx264 -c:a aac -strict experimental "{segment_path}"'
        )
        
        try:
            # Extract the segment
            subprocess.run(extract_cmd, check=True, shell=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
            
            # Now concatenate the segment with the original video using the concat demuxer
            concat_list_path = os.path.join(temp_dir, "concat_list.txt")
            
            # Write the concat list file with absolute paths
            with open(concat_list_path, 'w') as f:
                f.write(f"file '{os.path.abspath(segment_path)}'\n")
                f.write(f"file '{os.path.abspath(video_path)}'\n")
            
            # Use the concat demuxer for more reliable concatenation
            concat_cmd = (
                f'ffmpeg -y -f concat -safe 0 -i "{concat_list_path}" '
                f'-c copy "{output_path}"'
            )
            
            subprocess.run(concat_cmd, check=True, shell=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
            print("Segment successfully inserted at the start of the video.")
            
        except subprocess.CalledProcessError as e:
            print(f"An error occurred: {e.stderr.decode()}")
            print("Trying alternative method...")
            
            try:
                # Alternative method using the concat filter with explicit codec specification
                alt_concat_cmd = (
                    f'ffmpeg -y -i "{segment_path}" -i "{video_path}" -filter_complex '
                    f'"[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[outv][outa]" '
                    f'-map "[outv]" -map "[outa]" -c:v libx264 -c:a aac -strict experimental "{output_path}"'
                )
                
                subprocess.run(alt_concat_cmd, check=True, shell=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
                print("Segment successfully inserted using alternative method.")
                
            except subprocess.CalledProcessError as e2:
                print(f"Alternative method also failed: {e2.stderr.decode()}")
                print("Returning the original file.")
                shutil.copy2(video_path, output_path)
    
    return output_path

def insert_video_segment_at_start_with_temp(video_path, start_time, end_time, output_path):
    """
    Inserts a specific segment of a video at the beginning of the original video.
    
    Args:
    - video_path: Path to the input video file (can be relative or absolute).
    - start_time: Start time of the segment to insert (in seconds).
    - end_time: End time of the segment to insert (in seconds).
    - output_path: Path to save the output video with the segment inserted at the start (can be relative or absolute).
    """

    # Convert paths to absolute paths to avoid confusion
    video_path = os.path.abspath(video_path)
    output_path = os.path.abspath(output_path)
    directory = os.path.dirname(video_path)
    basename = os.path.splitext(os.path.basename(video_path))[0]
    temp_segment_path = os.path.join(directory, f"{basename}_temp_segment.mp4")
    concat_list_path = os.path.join(directory, f"{basename}_concat_list.txt")

    print("Adding teaser...")

    try:
        # Step 1: Extract the segment
        subprocess.run(
            ['ffmpeg', '-y', '-i', video_path,
             '-ss', str(start_time), '-to', str(end_time),
             '-c:v', 'libx264', '-c:a', 'aac', temp_segment_path],
            check=True
        )

        # Step 2: Create a concat list file with absolute paths
        with open(concat_list_path, 'w') as f:
            f.writelines([f"file '{temp_segment_path}'\n", f"file '{video_path}'\n"])

        # Step 3: Concatenate using the concat list
        subprocess.run(
            ['ffmpeg', '-y', '-f', 'concat', '-safe', '0',
             '-i', concat_list_path, '-c:v', 'libx264', '-c:a', 'aac',
             '-strict', 'experimental', output_path],
            check=True
        )

        print(f"Segment successfully inserted. Output saved to {output_path}")
    except subprocess.CalledProcessError as e:
        print(f"An error occurred: {e}\nReturning the original file.")
        shutil.copy2(video_path, output_path)
        # return video_path
    finally:
        # Clean up temporary files
        os.remove(temp_segment_path)
        os.remove(concat_list_path)

    return output_path

def get_word_card_image(word, output_folder):
    # URL of the API
    url = 'http://lazyingart:8082/get_words_card'
    # url = 'http://lazyingart:7788/get_word_etymology/'
    data = {"word": word}

    response = requests.post(url, json=data)

    if response.status_code == 200:
        content = response.json()
        image_data = base64.b64decode(content['image'])

        # Construct file path
        image_path = os.path.join(output_folder, f"{word}.jpeg")
        with open(image_path, 'wb') as file:
            file.write(image_data)
        print(f'Image for word "{word}" saved as {image_path}')
        return image_path
    else:
        print(f'Error fetching image for word "{word}": {response.status_code}')
        return None

def get_etymology_image(word, output_folder):
    # URL of the API
    # url = 'http://lazyingart:8082/get_words_card'
    url = 'http://lazyingart:7788/get_word_etymology/'
    data = {"word": word}

    response = requests.post(url, json=data)

    if response.status_code == 200:
        content = response.json()
        image_data = base64.b64decode(content['image'])

        # Construct file path
        image_path = os.path.join(output_folder, f"{word}-etymology.jpeg")
        with open(image_path, 'wb') as file:
            file.write(image_data)
        print(f'Image for word "{word}" saved as {image_path}')
        return image_path
    else:
        print(f'Error fetching image for word "{word}": {response.status_code}')
        return None


# def add_first_word_card_to_video(video_path, english_words_to_learn, output_folder, duration=3):
#     if not english_words_to_learn:
#         print("No words to learn provided.")
#         return video_path, english_words_to_learn, None  # No word card to add

#     first_word_info = english_words_to_learn[0]
#     english_words_to_learn = english_words_to_learn[1:]  # Exclude the first word for further processing

#     try:
#         word_card_image_path = get_word_card_image(first_word_info["word"], output_folder)
#     except:
#         print("Failed to request word: ", first_word_info["word"])
#         word_card_image_path = get_word_card_image("hello", output_folder)

#     # filename, file_extension = os.path.splitext(os.path.basename(video_path))
#     # output_path = os.path.join(self.output_dir, f"{filename}_with_words_card{file_extension}")

#     if word_card_image_path:
#         video_add_words_card = VideoAddWordsCard(video_path, word_card_image_path, duration=duration)
#         try:
#             video_with_first_word_card_path, _ = video_add_words_card.add_image_to_video()
#             return video_with_first_word_card_path, english_words_to_learn, word_card_image_path
#         except Exception as e:
#             print("Error in adding cover word: ", str(e))
#             # shutil.copy2(video_path, video_with_first_word_card_path)
#             # return video_with_first_word_card_path, english_words_to_learn, word_card_image_path
#             return video_path, english_words_to_learn, word_card_image_path
#     else:
#         print(f"Failed to obtain word card for '{first_word_info['word']}'. Proceeding without adding word card.")
#         # shutil.copy2(video_path, video_with_first_word_card_path)
#         # return video_with_first_word_card_path, english_words_to_learn, None
#         return video_path, english_words_to_learn, None

#     # return video_path, english_words_to_learn, None

def add_first_word_card_to_video(video_path, english_words_to_learn, output_folder, duration=3):
    if not english_words_to_learn:
        print("No words to learn provided.")
        return video_path, english_words_to_learn, None  # No word card to add if the list is empty.

    remaining_words = english_words_to_learn[:]  # Make a copy of the word list to modify it without affecting the original.
    used_word = None  # Initialize to track which word was successfully used to create a word card.
    fallback_word = "Lazying Art"  # Define a fallback word in case all words in the list fail.

    # Try each word in the list until one succeeds in creating a word card and adding it to the video.
    for first_word_info in remaining_words:
        try:
            # Attempt to get a word card image for the current word.
            word_card_image_path = get_word_card_image(first_word_info["word"], output_folder)
            # Create a video adder object and add the word card to the video.
            video_add_words_card = VideoAddWordsCard(video_path, word_card_image_path, duration=duration)
            # Process the video to add the word card, capturing the new video path.
            video_with_first_word_card_path, _ = video_add_words_card.add_image_to_video()
            used_word = first_word_info  # Update the used word on success.
            break  # Exit loop on successful video processing.
        except Exception as e:
            traceback.print_exc()
            print("Failed to request word or add to video: ", first_word_info["word"], "Error:", str(e))
            continue  # Skip to the next word on failure.

    # If a word card was successfully added, update the remaining words list by removing the used word.
    if used_word:
        remaining_words.remove(used_word)
        return video_with_first_word_card_path, remaining_words, word_card_image_path

    # If no word from the list leads to a successful word card, try the fallback word.
    try:
        word_card_image_path = get_word_card_image(fallback_word, output_folder)
        video_add_words_card = VideoAddWordsCard(video_path, word_card_image_path, duration=duration)
        video_with_first_word_card_path, _ = video_add_words_card.add_image_to_video()
        # On fallback success, return the path of the modified video, the unchanged word list, and the fallback image path.
        return video_with_first_word_card_path, remaining_words, word_card_image_path
    except Exception as e:
        traceback.print_exc()
        print("Failed to use fallback word 'lazying art':", str(e))
        # If even the fallback fails, return the original video path, the unchanged word list, and no image path.
        return video_path, remaining_words, None





# def highlight_words(video_path, english_words_to_learn, output_path, delay=3):
#     # Get the length of the video
#     video_length = get_video_length(video_path)
#     video_width, video_height = get_video_resolution(video_path)

#     # is_video_landscape = video_width > video_height

#     # rescale = 4  # Scaling factor

#     # # Adjust base font sizes
#     # base_font_size = 24 * rescale if is_video_landscape else 20 * rescale  # Larger for landscape
#     # furigana_font_size = 20 * rescale if is_video_landscape else 18 * rescale
#     # arabic_font_size = 26 * rescale if is_video_landscape else 22 * rescale  # Specific for Arabic



#     # Sort english_words_to_learn by start time
#     english_words_to_learn.sort(key=lambda x: get_time_range(x['timestamp_range'])[0])

#     # Initialize variables
#     temp_output_path = output_path + ".temp.mp4"
#     final_output_path = output_path
#     current_input_path = video_path
#     successful = False
#     last_end_time = delay  # Initialize last end time with the optional delay parameter

#     font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

#     # Process each word
#     for i, word_info in enumerate(english_words_to_learn):
#         try:
#             # Get time range
#             start_seconds, end_seconds = get_time_range(word_info['timestamp_range'])

#             # Ignore words that start beyond the video length or before the last end time
#             if start_seconds >= video_length or start_seconds < last_end_time:
#                 continue

#             # Ensure end time is at least 1 second after the start time and does not exceed video length
#             end_seconds = min(max(end_seconds, start_seconds + 1), video_length)

#             # Update last end time for the next iteration
#             last_end_time = end_seconds

#             word_text = word_info['word']
#             font_size = find_font_size(word_text, font_path, video_width * 0.5, video_height * 0.5)

#             # drawtext_filter = (
#             #     f"drawtext=text='{word_text}':"
#             #     f"x=(w-text_w)/2:y=(h-text_h)/2:"
#             #     f"fontsize={font_size}:fontcolor=white:box=1:boxcolor=black@0.5:boxborderw=5:"
#             #     f"enable='between(t,{start_seconds},{end_seconds})'"
#             # )

#             drawtext_filter = (
#                 f"drawtext=text='{word_text}':"
#                 f"x=(w-text_w)/2:y=text_h/2:"
#                 # f"fontsize={font_size}:fontcolor=white:box=1:boxcolor=black@0.5:boxborderw=5:"
#                 f"fontsize={font_size}:fontcolor=white:box=1:boxcolor=crimson@0.5:boxborderw=5:"
#                 f"enable='between(t,{start_seconds},{end_seconds})'"
#             )

#             # command = (
#             #     f"ffmpeg -y -i \"{current_input_path}\" -vf \"{drawtext_filter}\" "
#             #     f"-c:a copy \"{temp_output_path}\""
#             # )
#             command = (
#                 f"ffmpeg -y -i \"{current_input_path}\" -vf \"{drawtext_filter}\" "
#                 f"-c:a copy -movflags +faststart \"{temp_output_path}\""  # Add here
#             )

#             subprocess.run(command, shell=True, check=True)

#             # Prepare for next iteration
#             if i < len(english_words_to_learn) - 1 or current_input_path != final_output_path:
#                 os.rename(temp_output_path, final_output_path)
#                 current_input_path = final_output_path
#             successful = True
#         except subprocess.CalledProcessError as e:
#             print(f"Error processing word '{word_text}': {e}")
#             continue

#     # Check if any word was successfully processed
#     if not successful:
#         # Check if output_path already exists, remove it before creating a new link
#         if os.path.exists(output_path):
#             os.remove(output_path)
#         try:
#             os.link(video_path, output_path)  # Attempt to create a hard link again
#         except Exception as e:
#             print(f"Error linking files: {e}")
#             traceback.print_exc()  # Print detailed traceback
#             # If os.link fails, consider using shutil.copy as a fallback
#             # import shutil
#             # shutil.copy(video_path, output_path)

#     return None  # Since word_card_image_path logic was removed


def highlight_words(video_path, english_words_to_learn, output_path, delay=3):
    # Get the length of the video
    video_length = get_video_length(video_path)
    video_width, video_height = get_video_resolution(video_path)

    # Sort english_words_to_learn by start time
    english_words_to_learn.sort(key=lambda x: get_time_range(x['timestamp_range'])[0])

    # Initialize variables
    temp_output_path = output_path + ".temp.mp4"
    final_output_path = output_path
    current_input_path = video_path
    successful = False
    last_end_time = delay  # Initialize last end time with the optional delay parameter

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

    # Process each word
    for i, word_info in enumerate(english_words_to_learn):
        try:
            # Get time range - now handles both old and new format
            start_seconds, end_seconds = get_time_range(word_info['timestamp_range'])

            # Ignore words that start beyond the video length or before the last end time
            if start_seconds >= video_length or start_seconds < last_end_time:
                continue

            # Ensure end time is at least 1 second after the start time and does not exceed video length
            end_seconds = min(max(end_seconds, start_seconds + 1), video_length)

            # Update last end time for the next iteration
            last_end_time = end_seconds

            word_text = word_info['word']
            font_size = find_font_size(word_text, font_path, video_width * 0.5, video_height * 0.5)

            drawtext_filter = (
                f"drawtext=text='{word_text}':"
                f"x=(w-text_w)/2:y=text_h/2:"
                f"fontsize={font_size}:fontcolor=white:box=1:boxcolor=crimson@0.5:boxborderw=5:"
                f"enable='between(t,{start_seconds},{end_seconds})'"
            )

            command = (
                f"ffmpeg -y -i \"{current_input_path}\" -vf \"{drawtext_filter}\" "
                f"-c:a copy -movflags +faststart \"{temp_output_path}\""
            )

            subprocess.run(command, shell=True, check=True)

            # Prepare for next iteration
            if i < len(english_words_to_learn) - 1 or current_input_path != final_output_path:
                os.rename(temp_output_path, final_output_path)
                current_input_path = final_output_path
            successful = True
        except subprocess.CalledProcessError as e:
            print(f"Error processing word '{word_text}': {e}")
            continue

    # Check if any word was successfully processed
    if not successful:
        # Check if output_path already exists, remove it before creating a new link
        if os.path.exists(output_path):
            os.remove(output_path)
        try:
            os.link(video_path, output_path)  # Attempt to create a hard link again
        except Exception as e:
            print(f"Error linking files: {e}")
            traceback.print_exc()  # Print detailed traceback

    return None  # Since word_card_image_path logic was removed



def highlight_words_dummy(video_path, english_words_to_learn, output_path, delay=3):
    """
    Dummy implementation of highlight_words that simply copies the input video to output path.
    This function skips the word highlighting process to avoid system freezes.
    
    Args:
        video_path (str): Path to the input video file
        english_words_to_learn (list): List of words to highlight (ignored in this implementation)
        output_path (str): Path where the output video will be saved
        delay (int, optional): Delay parameter (ignored in this implementation). Defaults to 3.
    
    Returns:
        None
    """
    print("Using dummy highlight_words function - skipping word highlighting")
    
    # Simply copy the input video to the output path to maintain workflow
    try:
        # Check if output_path already exists, remove it before creating a new link
        if os.path.exists(output_path):
            os.remove(output_path)
        
        # Try to create a hard link (fast, doesn't duplicate file data)
        try:
            os.link(video_path, output_path)
            print(f"Created hard link from {video_path} to {output_path}")
        except OSError:
            # If hard link fails (e.g., different filesystems), copy the file
            import shutil
            shutil.copy2(video_path, output_path)
            print(f"Copied {video_path} to {output_path}")
    
    except Exception as e:
        print(f"Error in dummy highlight_words function: {e}")
        traceback.print_exc()
    
    return None

def select_font_path(detected_language):
    """
    Selects the font path based on the detected language's ISO 639-1 code.
    Adjust paths as necessary based on the actual installation paths of the fonts.
    """
    noto_base = "/usr/share/fonts/truetype/noto/"
    language_font_map = {
        'zh': "NotoSansCJK-Regular.ttc",  # Chinese; adjust for Simplified/Traditional as needed
        'ja': "NotoSansCJK-Regular.ttc",  # Japanese
        'ko': "NotoSansCJK-Regular.ttc",  # Korean
        'ar': "NotoSansArabic-Regular.ttf",  # Arabic
        'hi': "NotoSansDevanagari-Regular.ttf",  # Hindi
        'es': "NotoSans-Regular.ttf",  # Spanish
        'en': "NotoSans-Regular.ttf",  # English
        'pt': "NotoSans-Regular.ttf",  # Portuguese
        'ru': "NotoSansCyrillic-Regular.ttf",  # Russian
        'bn': "NotoSansBengali-Regular.ttf",  # Bengali
        'fr': "NotoSans-Regular.ttf",  # French
        'ms': "NotoSans-Regular.ttf",  # Malay
        'de': "NotoSans-Regular.ttf",  # German
        'it': "NotoSans-Regular.ttf",  # Italian
        'tr': "NotoSans-Regular.ttf",  # Turkish
        'fa': "NotoSansArabic-Regular.ttf",  # Persian (Farsi), using Arabic script
        'pl': "NotoSans-Regular.ttf",  # Polish
        'uk': "NotoSansCyrillic-Regular.ttf",  # Ukrainian
        'ro': "NotoSans-Regular.ttf",  # Romanian
        'nl': "NotoSans-Regular.ttf",  # Dutch
        'el': "NotoSansGreek-Regular.ttf",  # Greek
        'sv': "NotoSans-Regular.ttf",  # Swedish
        'da': "NotoSans-Regular.ttf",  # Danish
        'he': "NotoSansHebrew-Regular.ttf",  # Hebrew
        'th': "NotoSansThai-Regular.ttf",  # Thai
        'id': "NotoSans-Regular.ttf",  # Indonesian
        # Add more mappings as needed
    }

    # Default font for languages not explicitly mapped above
    default_font = "NotoSans-Regular.ttf"

    # Select font based on detected language, defaulting to NotoSans-Regular if not mapped
    font_name = language_font_map.get(detected_language, default_font)
    font_path = os.path.join(noto_base, font_name)

    return font_path


# def highlight_words(video_path, english_words_to_learn, output_path, delay=3):
#     # Assuming get_video_length, get_video_resolution, get_time_range, find_font_size are defined elsewhere
#     video_length = get_video_length(video_path)
#     video_width, video_height = get_video_resolution(video_path)

#     english_words_to_learn.sort(key=lambda x: get_time_range(x['timestamp_range'])[0])

#     temp_output_path = output_path + ".temp.mp4"
#     final_output_path = output_path
#     current_input_path = video_path
#     successful = False
#     last_end_time = delay

#     # Initialize the language detector
#     detector = LanguageDetectorBuilder.from_all_languages().build()

#     for i, word_info in enumerate(english_words_to_learn):
#         try:
#             start_seconds, end_seconds = get_time_range(word_info['timestamp_range'])
#             if start_seconds >= video_length or start_seconds < last_end_time:
#                 continue
#             end_seconds = min(max(end_seconds, start_seconds + 1), video_length)
#             last_end_time = end_seconds

#             word_text = word_info['word']
#             detected_language = detect_language_with_lingua(word_text, detector)

#             # Select font based on detected language
#             font_path = select_font_path(detected_language)

#             font_size = find_font_size(word_text, font_path, video_width * 0.8, video_height * 0.8)
#             drawtext_filter = (
#                 f"drawtext=text='{word_text}':"
#                 f"x=(w-text_w)/2:y=(h-text_h)/2:"
#                 f"fontsize={font_size}:fontcolor=white:box=1:boxcolor=black@0.5:boxborderw=5:"
#                 f"fontfile='{font_path}':"
#                 f"enable='between(t,{start_seconds},{end_seconds})'"
#             )
#             command = (
#                 f"ffmpeg -y -i \"{current_input_path}\" -vf \"{drawtext_filter}\" "
#                 f"-c:a copy \"{temp_output_path}\""
#             )
#             subprocess.run(command, shell=True, check=True)

#             if i < len(english_words_to_learn) - 1 or current_input_path != final_output_path:
#                 os.rename(temp_output_path, final_output_path)
#                 current_input_path = final_output_path
#             successful = True
#         except subprocess.CalledProcessError as e:
#             print(f"Error processing word '{word_text}': {e}")
#             continue

#     if not successful:
#         if os.path.exists(output_path):
#             os.remove(output_path)
#         try:
#             os.link(video_path, output_path)
#         except Exception as e:
#             print(f"Error linking files: {e}")
#             traceback.print_exc()




# def highlight_words(video_path, english_words_to_learn, output_path):
#     # Get the length of the video
#     video_length = get_video_length(video_path)
#     video_width, video_height = get_video_resolution(video_path)

#     # Sort english_words_to_learn by start time
#     first_word_info = english_words_to_learn[0]
#     english_words_to_learn = english_words_to_learn[1:]
#     english_words_to_learn.sort(key=lambda x: get_time_range(x['timestamp_range'])[0])

#     # Initialize variables
#     temp_output_path = output_path + ".temp.mp4"
#     final_output_path = output_path
#     current_input_path = video_path
#     successful = False
#     last_end_time = 3  # Initialize last end time

#     word_card_image_path = None
#     # Fetch the image for the first word and add to video
#     if english_words_to_learn:
        
#         first_word = first_word_info["word"]  # Get the first word from the first dictionary
#         output_folder = os.path.dirname(video_path)
#         word_card_image_path = get_word_card_image(first_word, output_folder)  # Function to fetch and save the word card image
#         if word_card_image_path:
#             video_add_words_card = VideoAddWordsCard(video_path, word_card_image_path)
#             video_with_first_word_card_path, _ = video_add_words_card.add_image_to_video()
#             current_input_path = video_with_first_word_card_path
#         else:
#             print(f"Failed to obtain word card for '{first_word}'. Proceeding without adding word card.")
#             current_input_path = video_path
#     else:
#         current_input_path = video_path


#     # font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"  # Update this to the actual path of your font file
#     font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

#     # Process each word
#     for i, word_info in enumerate(english_words_to_learn):
#         try:
#             # Get time range
#             start_seconds, end_seconds = get_time_range(word_info['timestamp_range'])

#             # Ignore words that start beyond the video length
#             if start_seconds >= video_length:
#                 break



#             # Update start time if it overlaps with the end time of the previous word
#             start_seconds = max(start_seconds, last_end_time)

#             # Ensure end time is at least 1 second after the start time and does not exceed video length
#             end_seconds = min(max(end_seconds, start_seconds + 1), video_length)



#             # Update last end time for the next iteration
#             last_end_time = end_seconds


#             word_text = word_info['word']

#             # Find the optimal font size using the find_font_size method for the video resolution
#             font_size = find_font_size(word_text, font_path, video_width*0.8, video_height*0.8)

#             # Set box width dynamically based on the actual video width and the length of the text
#             max_box_width = int(video_width * 0.8)  # The box can occupy up to 80% of the video width
#             box_width = min(max_box_width, font_size * len(word_text) / 2)
#             box_width += font_size / 2


#             drawtext_filter = (
#                 f"drawtext=text='{word_text}':"
#                 f"x=(w-text_w)/2: "
#                 f"y=(h-text_h)/2: "
#                 f"fontsize={font_size}: "
#                 f"fontcolor=white@1.0: "
#                 f"box=1: "
#                 f"boxcolor=black@0.5: "
#                 f"boxborderw=5: "
#                 # f"boxw={box_width}: "
#                 f"enable='between(t,{start_seconds},{end_seconds})'"
#             )

#             # Construct ffmpeg command
#             command = (
#                 f"ffmpeg -y -i \"{current_input_path}\" -vf \"{drawtext_filter}\" "
#                 f"-c:a copy \"{temp_output_path}\""
#             )

#             # Execute ffmpeg command
#             subprocess.run(command, shell=True, check=True)

#             # If successful, prepare for next iteration
#             if i < len(english_words_to_learn) - 1:
#                 os.rename(temp_output_path, final_output_path)
#                 current_input_path = final_output_path
#             successful = True
#         except subprocess.CalledProcessError as e:
#             # Log error and skip to the next word
#             print(f"Error processing word '{word_info['word']}': {e}")
#             continue

#     # Finalize output
#     if not successful:
#         # If no text was successfully drawn, copy the original video to the output
#         os.link(video_path, final_output_path)
#     else:
#         if current_input_path != final_output_path:
#             os.rename(current_input_path, final_output_path)

#     return word_card_image_path




def parse_subtitles(file_path):
    with open(file_path, 'r', encoding='utf-8') as file:
        lines = file.readlines()
    
    subtitles = []
    i = 0
    while i < len(lines):
        if '-->' in lines[i]:
            start, end = lines[i].strip().split(' --> ')
            text = lines[i + 1].strip()
            subtitles.append({'start': start, 'end': end, 'text': text})
            i += 2  # Skip the next line as it's part of the current subtitle
        i += 1
    return subtitles




def merge_subtitles(subtitles_en, subtitles_zh, output_path):
    merged_subtitles = []
    used_zh_subs = set()  # Keep track of used Chinese subtitles to avoid duplicates

    # Iterate through English subtitles
    for sub_en in subtitles_en:
        # Find overlapping Chinese subtitles
        overlaps = [sub_zh for sub_zh in subtitles_zh if sub_zh['start'] <= sub_en['end'] and sub_zh['end'] >= sub_en['start']]
        
        # Combine overlapping subtitles or keep English subtitle as is
        if overlaps:
            combined_text = f"{overlaps[0]['text']}\n{sub_en['text']}"  # Assuming maximum one overlap
            used_zh_subs.add(overlaps[0]['start'])  # Mark this Chinese subtitle as used
        else:
            combined_text = sub_en['text']

        merged_subtitles.append({'start': sub_en['start'], 'end': sub_en['end'], 'text': combined_text})

    # Add remaining Chinese subtitles that didn't overlap with any English subtitle
    for sub_zh in subtitles_zh:
        if sub_zh['start'] not in used_zh_subs:
            merged_subtitles.append({'start': sub_zh['start'], 'end': sub_zh['end'], 'text': sub_zh['text']})

    # Sort by start time and re-index
    merged_subtitles.sort(key=lambda sub: sub['start'])
    with open(output_path, 'w', encoding='utf-8') as file:
        for index, sub in enumerate(merged_subtitles, 1):
            file.write(f"{index}\n{sub['start']} --> {sub['end']}\n{sub['text']}\n\n")

    print("Subtitles merged and re-indexed successfully.")



# def burn_subtitles(video_path, srt_path, output_path):
#         command = f"ffmpeg -y -i \"{video_path}\" -vf \"subtitles={srt_path}\" \"{output_path}\""
#         subprocess.run(command, shell=True, check=True)

def wrap_text(text, width, is_cjk):
    if is_cjk:
        # Use cjkwrap for CJK text
        return cjkwrap.wrap(text, width)
    else:
        # Use cjkwrap for non-CJK text as well, as it should handle both appropriately
        return cjkwrap.wrap(text, width)

# def get_video_dimensions(video_file):
#     video = VideoFileClip(video_file)
#     return video.size  # (width, height)

def get_video_dimensions(video_file):
        video = cv2.VideoCapture(video_file)
        width = int(video.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
        video.release()
        print("width: ", width, "height: ", height)
        return width, height

# def wrap_subtitles(video_file, input_subtitle_file, output_subtitle_file, max_width):
#     video_width, video_height = get_video_dimensions(video_file)
#     is_landscape = video_width > video_height

#     # if portrait
#     if not is_landscape:
#         max_width = int(max_width * 0.4)

#     with open(input_subtitle_file, 'r', encoding='utf-8') as f:
#         lines = f.readlines()

#     with open(output_subtitle_file, 'w', encoding='utf-8') as f:
#         for line in lines:
#             if '-->' in line:
#                 f.write(line)
#             else:
#                 is_cjk = any('\u4e00' <= char <= '\u9fff' for char in line)
#                 wrapped_lines = wrap_text(line, max_width, is_cjk=is_cjk)
#                 for wrapped_line in wrapped_lines:
#                     f.write(wrapped_line + '\n')

def wrap_subtitles(video_file, input_subtitle_file, output_subtitle_file, max_width):
    video_width, video_height = get_video_dimensions(video_file)
    is_landscape = video_width > video_height

    # Adjust max_width for portrait videos
    if not is_landscape:
        max_width = int(max_width * 0.5)

    with open(input_subtitle_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    subtitle_block = ""
    index = 1  # Initialize subtitle index
    with open(output_subtitle_file, 'w', encoding='utf-8') as f:
        for line in lines:
            if line.strip().isdigit() and subtitle_block:  # Check if the line is a subtitle ID and a block exists
                # Write out the existing block and reset for the next
                f.write(f"{subtitle_block.strip()}\n\n")  # Ensure it's stripped and followed by two newlines
                subtitle_block = f"{index}\n"  # Start a new block with the next index
                index += 1  # Increment the subtitle index for the next block
            elif '-->' in line:
                subtitle_block += f"{line}"  # Add the time range line to the current block
            else:
                is_cjk = any('\u4e00' <= char <= '\u9fff' for char in line)
                wrapped_lines = wrap_text(line.strip(), max_width, is_cjk=is_cjk)
                for wrapped_line in wrapped_lines:
                    subtitle_block += f"{wrapped_line}\n"  # Add wrapped lines to the current block

        # Write out the last subtitle block, if it exists
        if subtitle_block:
            f.write(f"{subtitle_block.strip()}\n")  # Ensure the last block is stripped and followed by a newline


# def burn_subtitles(video_path, sub_path, output_path):
#     # # Determine the name for the processed subtitles
#     # wrapped_sub_path = sub_path.rsplit('.', 1)[0] + '_wrapped.srt'
#     wrapped_sub_path = sub_path
    
#     # # Adjust 'max_width' as needed
#     # max_width = 50  # You may want to dynamically set this based on the video dimensions
#     # wrap_subtitles(video_path, srt_path, wrapped_sub_path, max_width)
    
#     # Construct the FFmpeg command to burn the processed subtitles
#     # command = f"ffmpeg -y -i \"{video_path}\" -vf \"subtitles={wrapped_sub_path}\" \"{output_path}\""
#     command = f"ffmpeg -y -i \"{video_path}\" -vf \"ass={wrapped_sub_path}\" -c:a copy \"{output_path}\""
#     subprocess.run(command, shell=True, check=True)

def get_audio_bitrate(video_path):
    # Use ffprobe to get the audio bitrate of the original video
    command = f"ffprobe -v error -select_streams a:0 -show_entries stream=bit_rate -of default=noprint_wrappers=1:nokey=1 \"{video_path}\""
    result = subprocess.run(command, shell=True, text=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE, check=False)

    # Extract the bitrate from ffprobe output
    bitrate = result.stdout.strip()
    
    # Return the bitrate in kbps if found, else default to 192k
    return f"{int(bitrate)//1000}k" if bitrate.isdigit() else "192k"

# def burn_subtitles(video_path, sub_path, output_path):
#     # Determine the subtitle file extension
#     sub_extension = os.path.splitext(sub_path)[1].lower()
    
#     # Determine the appropriate subtitle filter based on the extension
#     if sub_extension in [".ass", ".ssa"]:
#         subtitle_filter = f"ass={sub_path}"
#     elif sub_extension == ".srt":
#         subtitle_filter = f"subtitles={sub_path}"
#     else:
#         raise ValueError(f"Unsupported subtitle format: {sub_extension}")
    
#     # Extract the original audio bitrate for use in conversion
#     audio_bitrate = get_audio_bitrate(video_path)
    
#     # Construct the FFmpeg command
#     command = f'ffmpeg -y -i "{video_path}" -vf "{subtitle_filter}" -c:a aac -b:a {audio_bitrate} "{output_path}"'
    
#     try:
#         subprocess.run(command, shell=True, check=True)
#     except subprocess.CalledProcessError as e:
#         print(f"Error executing FFmpeg command: {e}")


def burn_subtitles(video_path, sub_path, output_path):
    # Determine the subtitle file extension
    sub_extension = os.path.splitext(sub_path)[1].lower()
    
    # Choose the appropriate subtitle filter based on the extension.
    # ASS/SSA files use the ASS filter; SRT files use the subtitles filter.
    if sub_extension in [".ass", ".ssa"]:
        subtitle_filter = f"ass={sub_path}"
    elif sub_extension == ".srt":
        subtitle_filter = f"subtitles={sub_path}"
    else:
        raise ValueError(f"Unsupported subtitle format: {sub_extension}")
    
    # Extract the original audio bitrate from the input video.
    audio_bitrate = get_audio_bitrate(video_path)
    
    # Construct the FFmpeg command:
    # - The -y flag forces overwriting output if it exists.
    # - -vf applies the subtitle filter.
    # - -c:a aac and -b:a specify that AAC audio encoding with the extracted bitrate will be used.
    command = (
        f'ffmpeg -y -i "{video_path}" '
        f'-vf "{subtitle_filter}" '
        f'-c:a aac -b:a {audio_bitrate} -movflags +faststart '
        f'"{output_path}"'
    )
    
    print("Executing command:", command)
    try:
        subprocess.run(command, shell=True, check=True)
    except subprocess.CalledProcessError as e:
        print(f"Error executing FFmpeg command: {e}")


def mux_audio(rendered_video_path: str, source_video_path: str, output_path: str):
    audio_bitrate = get_audio_bitrate(source_video_path)
    command = (
        f'ffmpeg -y -i "{rendered_video_path}" -i "{source_video_path}" '
        f'-c:v libx264 -pix_fmt yuv420p -crf 18 -preset medium '
        f'-c:a aac -b:a {audio_bitrate} '
        f'-map 0:v:0 -map 1:a:0? -shortest '
        f'"{output_path}"'
    )
    print("Executing command:", command)
    subprocess.run(command, shell=True, check=True)


# def burn_subtitles(video_path, sub_path, output_path):
#     """
#     Burns subtitles into a video using MoviePy and FFmpeg.
#     This implementation uses a hybrid approach for maximum reliability.
#     """
#     from moviepy.editor import VideoFileClip
#     from moviepy.config import change_settings
#     import tempfile
#     import os
#     import subprocess
#     import shutil
#     import traceback
    
#     # Determine subtitle filter
#     sub_extension = os.path.splitext(sub_path)[1].lower()
#     if sub_extension in [".ass", ".ssa"]:
#         subtitle_filter = f"ass={sub_path}"
#     elif sub_extension == ".srt":
#         subtitle_filter = f"subtitles={sub_path}"
#     else:
#         raise ValueError(f"Unsupported subtitle format: {sub_extension}")
    
#     # Create temporary directory for processing
#     with tempfile.TemporaryDirectory() as temp_dir:
#         # Set MoviePy's temp directory to our controlled location
#         original_temp = change_settings({"TEMP_DIR": temp_dir})
        
#         try:
#             print(f"Processing video: {video_path}")
#             print(f"Using subtitle file: {sub_path}")
            
#             # Step 1: Analyze the video with MoviePy to get properties
#             video = VideoFileClip(video_path)
#             fps = video.fps if video.fps else 24
#             duration = video.duration
#             video.close()
            
#             # Step 2: Extract audio bitrate using ffprobe
#             audio_bitrate = "192k"  # Default
#             try:
#                 cmd = f"ffprobe -v error -select_streams a:0 -show_entries stream=bit_rate -of default=noprint_wrappers=1:nokey=1 \"{video_path}\""
#                 result = subprocess.run(cmd, shell=True, text=True, stderr=subprocess.PIPE, stdout=subprocess.PIPE, check=False)
#                 bitrate = result.stdout.strip()
#                 if bitrate and bitrate.isdigit():
#                     audio_bitrate = f"{int(bitrate)//1000}k"
#             except Exception as e:
#                 print(f"Error getting audio bitrate: {e}")
            
#             # Step 3: Create intermediate file with subtitles
#             temp_subs = os.path.join(temp_dir, "with_subs.mp4")
            
#             # Use FFmpeg for subtitle burning (which MoviePy doesn't directly support)
#             subs_cmd = (
#                 f'ffmpeg -y -i "{video_path}" '
#                 f'-vf "{subtitle_filter}" '
#                 f'-c:v libx264 -preset medium -crf 23 '
#                 f'-c:a aac -b:a {audio_bitrate} '
#                 f'"{temp_subs}"'
#             )
            
#             print("Adding subtitles...")
#             subprocess.run(subs_cmd, shell=True, check=True)
            
#             # Step 4: Use MoviePy to process the final output with proper metadata
#             print("Finalizing video...")
#             final_video = VideoFileClip(temp_subs)
            
#             # Create the final output with movflags faststart
#             final_video.write_videofile(
#                 output_path,
#                 codec="libx264",
#                 audio_codec="aac",
#                 bitrate="0",  # Use CRF instead of bitrate control
#                 ffmpeg_params=[
#                     "-crf", "23",
#                     "-movflags", "+faststart",
#                     "-preset", "medium"
#                 ],
#                 fps=fps
#             )
            
#             final_video.close()
#             print(f"Successfully created {output_path}")
            
#         except Exception as e:
#             print(f"Error in MoviePy processing: {e}")
#             traceback.print_exc()
            
#             # Fallback to direct FFmpeg with a reliable two-step process
#             try:
#                 print("Using FFmpeg fallback method...")
                
#                 # Step 1: Create with subtitles
#                 temp_fallback = os.path.join(temp_dir, "fallback.mp4")
                
#                 step1_cmd = (
#                     f'ffmpeg -y -i "{video_path}" '
#                     f'-vf "{subtitle_filter}" '
#                     f'-c:v libx264 -preset fast -crf 23 '
#                     f'-c:a aac -b:a {audio_bitrate} '
#                     f'"{temp_fallback}"'
#                 )
                
#                 subprocess.run(step1_cmd, shell=True, check=True)
                
#                 # Step 2: Remux with faststart
#                 step2_cmd = (
#                     f'ffmpeg -y -i "{temp_fallback}" '
#                     f'-c copy -movflags +faststart '
#                     f'"{output_path}"'
#                 )
                
#                 subprocess.run(step2_cmd, shell=True, check=True)
#                 print("Fallback method successful")
                
#             except Exception as e2:
#                 print(f"All methods failed: {e2}")
#                 # Last resort - copy the original file
#                 print("Copying original video as last resort (without subtitles)")
#                 shutil.copy2(video_path, output_path)
        
#         finally:
#             # Restore original MoviePy settings
#             change_settings({"TEMP_DIR": original_temp})

# def validate_timestamp(timestamp):
#     try:
#         # Split the timestamp and check if it has the correct format
#         h, m, s = timestamp.split(':')
#         s, ms = s.split('.')
#         # Convert to integers to check if they are within the correct range
#         h, m, s, ms = int(h), int(m), int(s), int(ms)
#         seconds = h*3600 + m * 60 + s + ms/1000
#         # Check if hours, minutes, seconds, and milliseconds are in the correct range
#         if h >= 0 and m >= 0 and m < 60 and s >= 0 and s < 60 and ms >= 0 and ms < 1000:
#             return timestamp, seconds  # The timestamp is valid
#     except ValueError:
#         # Catch ValueError if the timestamp is not in the correct format
#         print("Format unrecognized for timestamp of cover: ", timestamp)
#         pass
#     # Return the default value if the timestamp is not valid
#     return '00:00:01,000', seconds

def validate_timestamp(timestamp):
    """
    Updated to handle new timestamp format and validate properly
    """
    try:
        # Handle both comma and dot as decimal separators
        if ',' in timestamp:
            timestamp = timestamp.replace(',', '.')
        
        # Split the timestamp and check if it has the correct format
        h, m, s = timestamp.split(':')
        s, ms = s.split('.')
        # Convert to integers to check if they are within the correct range
        h, m, s, ms = int(h), int(m), int(s), int(ms)
        seconds = h*3600 + m * 60 + s + ms/1000
        # Check if hours, minutes, seconds, and milliseconds are in the correct range
        if h >= 0 and m >= 0 and m < 60 and s >= 0 and s < 60 and ms >= 0 and ms < 1000:
            return timestamp.replace('.', ','), seconds  # Return in original format with comma
    except ValueError:
        # Catch ValueError if the timestamp is not in the correct format
        print("Format unrecognized for timestamp of cover: ", timestamp)
        pass
    # Return the default value if the timestamp is not valid
    return '00:00:01,000', 1.0


# Function to copy a folder to a new location with a new name
def copy_folder(output_folder, new_folder_name):
    # Copy the folder to the new location with the new name
    shutil.copytree(output_folder, new_folder_name)
    print(f"Folder '{output_folder}' was copied to '{new_folder_name}'")

def media_url_for_path(file_path: str | None) -> str | None:
    if not file_path:
        return None
    if isinstance(file_path, str):
        trimmed = file_path.strip()
        if trimmed.startswith("http://") or trimmed.startswith("https://"):
            return trimmed
    try:
        upload_root = Path(UPLOAD_FOLDER).resolve()
        resolved = Path(file_path).resolve()
        relative = resolved.relative_to(upload_root)
    except Exception:
        return None
    return f"/media/{quote(relative.as_posix())}"


def _is_remote_url(file_path: str | None) -> bool:
    if not file_path:
        return False
    try:
        parsed = urlparse(str(file_path))
    except Exception:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_remote_video_path(file_path: str | None) -> bool:
    return _is_remote_url(file_path)


def _remote_video_cache_path(video_id: int, remote_url: str) -> str:
    parsed = urlparse(remote_url)
    ext = os.path.splitext(parsed.path)[1].lower()
    if not ext or len(ext) > 8:
        ext = ".mp4"
    digest = hashlib.sha1(remote_url.encode("utf-8")).hexdigest()[:12]
    cache_dir = os.path.join(UPLOAD_FOLDER, "remote_cache")
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, f"video_{video_id}_{digest}{ext}")


def _artifact_ext_from_url(url: str, fallback: str, allowed_exts: tuple[str, ...]) -> str:
    try:
        parsed = urlparse(url)
        ext = os.path.splitext(parsed.path)[1].lower()
    except Exception:
        ext = ""
    if not ext or ext not in allowed_exts:
        return fallback
    return ext


def _download_media_url(url: str, output_path: str) -> tuple[str | None, str | None]:
    if not url:
        return None, "missing url"
    try:
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return output_path, None
    except Exception:
        pass
    temp_path = f"{output_path}.part"
    try:
        response = requests.get(url, stream=True, timeout=(10, 300))
        if not response.ok:
            return None, f"download failed ({response.status_code}): {response.text[:200]}"
        with open(temp_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=4 * 1024 * 1024):
                if chunk:
                    handle.write(chunk)
        os.replace(temp_path, output_path)
        return output_path, None
    except Exception as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        return None, str(exc)


def _venice_a2e_artifact_dir(step: str, idea: str | None) -> str:
    base_dir = os.path.join(UPLOAD_FOLDER, "venice_a2e")
    os.makedirs(base_dir, exist_ok=True)
    stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    token = hashlib.sha1(f"{idea or ''}|{step}|{stamp}".encode("utf-8")).hexdigest()[:8]
    folder_name = f"{stamp}_{step}_{token}"
    output_dir = os.path.join(base_dir, folder_name)
    os.makedirs(output_dir, exist_ok=True)
    return output_dir


def _mux_audio_to_video(video_path: str, audio_path: str, output_path: str) -> tuple[str | None, str | None]:
    if not video_path or not os.path.exists(video_path):
        return None, "video file missing"
    if not audio_path or not os.path.exists(audio_path):
        return None, "audio file missing"
    try:
        if os.path.exists(output_path):
            output_mtime = os.path.getmtime(output_path)
            if output_mtime >= max(os.path.getmtime(video_path), os.path.getmtime(audio_path)):
                return output_path, None
    except Exception:
        pass
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-i",
        audio_path,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        output_path,
    ]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return output_path, None
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else str(exc)
        return None, err
    except Exception as exc:
        return None, str(exc)


def _has_audio_stream(video_path: str) -> bool:
    if not video_path or not os.path.exists(video_path):
        return False
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "csv=p=0",
        video_path,
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    except FileNotFoundError:
        return False
    except Exception:
        return False
    if result.returncode != 0:
        return False
    output = result.stdout.decode("utf-8", errors="replace").strip().lower()
    return "audio" in output


def _ensure_audio_on_talking_video(talking_path: str, audio_path: str) -> tuple[str | None, str | None]:
    if not talking_path or not audio_path:
        return None, "missing talking or audio path"
    if _has_audio_stream(talking_path):
        return talking_path, None
    digest = hashlib.sha1(f"{talking_path}|{audio_path}".encode("utf-8")).hexdigest()[:12]
    output_path = os.path.join(os.path.dirname(talking_path), f"talking_audio_{digest}.mp4")
    if os.path.exists(output_path):
        try:
            output_mtime = os.path.getmtime(output_path)
            if output_mtime >= max(os.path.getmtime(talking_path), os.path.getmtime(audio_path)):
                return output_path, None
        except Exception:
            pass
    return _mux_audio_to_video(talking_path, audio_path, output_path)


def _cache_venice_a2e_url(
    url: str | None,
    output_dir: str,
    prefix: str,
    fallback_ext: str,
    allowed_exts: tuple[str, ...],
) -> str | None:
    if not url:
        return None
    if not _is_remote_url(url):
        return url
    ext = _artifact_ext_from_url(url, fallback_ext, allowed_exts)
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    filename = f"{prefix}_{digest}{ext}"
    output_path = os.path.join(output_dir, filename)
    cached_path, error = _download_media_url(url, output_path)
    if not cached_path:
        print(f"[V+A2E] cache failed for {prefix}: {error}")
        return url
    return cached_path


def _cache_venice_a2e_artifacts(step: str, data: dict, result: dict) -> str | None:
    if not isinstance(result, dict):
        return None
    output_dir = _venice_a2e_artifact_dir(step, result.get("idea") or data.get("idea") or data.get("prompt"))
    events = result.get("events") if isinstance(result.get("events"), list) else None
    image_url = _cache_venice_a2e_url(
        result.get("image_url"),
        output_dir,
        "image",
        ".jpg",
        IMAGE_EXTENSIONS,
    )
    source_image_url = result.get("image_url")
    if source_image_url and _is_remote_url(source_image_url):
        result["image_source_url"] = source_image_url
    if image_url:
        result["image_url"] = image_url
    video_url = _cache_venice_a2e_url(
        result.get("video_url"),
        output_dir,
        "video",
        ".mp4",
        VIDEO_EXTENSIONS,
    )
    source_video_url = result.get("video_url")
    if source_video_url and _is_remote_url(source_video_url):
        result["video_source_url"] = source_video_url
    if video_url:
        result["video_url"] = video_url
    audio_url = _cache_venice_a2e_url(
        result.get("audio_url"),
        output_dir,
        "audio",
        ".mp3",
        AUDIO_EXTENSIONS,
    )
    source_audio_url = result.get("audio_url")
    if source_audio_url and _is_remote_url(source_audio_url):
        result["audio_source_url"] = source_audio_url
    if audio_url:
        result["audio_url"] = audio_url
    talking_url = _cache_venice_a2e_url(
        result.get("talking_video_url"),
        output_dir,
        "talking",
        ".mp4",
        VIDEO_EXTENSIONS,
    )
    source_talking_url = result.get("talking_video_url")
    if source_talking_url and _is_remote_url(source_talking_url):
        result["talking_source_url"] = source_talking_url
    if talking_url:
        result["talking_video_url"] = talking_url
    if talking_url and audio_url and os.path.exists(talking_url) and os.path.exists(audio_url):
        merged, error = _ensure_audio_on_talking_video(talking_url, audio_url)
        if merged and merged != talking_url:
            result["talking_video_url"] = merged
            talking_url = merged
        elif error:
            print(f"[V+A2E] talking audio mux failed: {error}")
    if events is not None:
        cache_data: dict[str, Any] = {}
        if source_image_url:
            cache_data["image_source_url"] = source_image_url
        if source_video_url:
            cache_data["video_source_url"] = source_video_url
        if source_audio_url:
            cache_data["audio_source_url"] = source_audio_url
        if source_talking_url:
            cache_data["talking_source_url"] = source_talking_url
        if image_url:
            cache_data["image_cached_path"] = image_url
        if video_url:
            cache_data["video_cached_path"] = video_url
        if audio_url:
            cache_data["audio_cached_path"] = audio_url
        if talking_url:
            cache_data["talking_cached_path"] = talking_url
        if cache_data:
            events.append({
                "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "stage": "cache",
                "message": "Cached artifacts.",
                "data": cache_data,
            })
    muxed_path = None
    if video_url and audio_url and os.path.exists(video_url) and os.path.exists(audio_url):
        digest = hashlib.sha1(f"{video_url}|{audio_url}".encode("utf-8")).hexdigest()[:12]
        muxed_path = os.path.join(output_dir, f"muxed_{digest}.mp4")
        merged, error = _mux_audio_to_video(video_url, audio_url, muxed_path)
        if merged:
            result["muxed_video_url"] = merged
            muxed_path = merged
        else:
            print(f"[V+A2E] audio mux failed: {error}")
    return muxed_path


def _backfill_venice_a2e_history_urls(entry: dict) -> dict:
    history_id = entry.get("id")
    if not history_id:
        return entry
    url_specs = {
        "image_url": ("image", ".jpg", IMAGE_EXTENSIONS),
        "video_url": ("video", ".mp4", VIDEO_EXTENSIONS),
        "audio_url": ("audio", ".mp3", AUDIO_EXTENSIONS),
        "talking_video_url": ("talking", ".mp4", VIDEO_EXTENSIONS),
    }
    output_dir = None
    updates: dict[str, str] = {}
    for field, (prefix, fallback_ext, exts) in url_specs.items():
        url = entry.get(field)
        if not url or not _is_remote_url(url):
            continue
        if output_dir is None:
            output_dir = os.path.join(UPLOAD_FOLDER, "venice_a2e", f"history_{history_id}")
            os.makedirs(output_dir, exist_ok=True)
        cached = _cache_venice_a2e_url(url, output_dir, prefix, fallback_ext, exts)
        if cached and cached != url:
            entry[field] = cached
            updates[field] = cached
    talking_url = entry.get("talking_video_url")
    audio_url = entry.get("audio_url")
    if talking_url and audio_url and os.path.exists(talking_url) and os.path.exists(audio_url):
        merged, error = _ensure_audio_on_talking_video(talking_url, audio_url)
        if merged and merged != talking_url:
            entry["talking_video_url"] = merged
            updates["talking_video_url"] = merged
        elif error:
            print(f"[V+A2E] talking audio mux failed: {error}")
    if updates:
        try:
            ldb.update_venice_a2e_history_media(int(history_id), updates)
        except Exception as exc:
            print(f"[V+A2E] history update failed: {exc}")
    return entry


def _update_video_file_path(video_id: int, new_path: str) -> None:
    ldb.ensure_schema()
    with ldb.get_cursor(commit=True) as cur:
        cur.execute(
            "UPDATE videos SET file_path = %s, created_at = NOW() WHERE id = %s",
            (new_path, video_id),
        )


def _replace_venice_a2e_video_record(original_path: str | None, replacement_path: str | None, title: str | None) -> bool:
    if not original_path or not replacement_path or original_path == replacement_path:
        return False
    ldb.ensure_schema()
    with ldb.get_cursor(commit=True) as cur:
        cur.execute(
            "SELECT id, title, file_path FROM videos WHERE file_path = %s ORDER BY id DESC LIMIT 1",
            (original_path,),
        )
        row = cur.fetchone()
        if not row and _is_remote_url(original_path):
            digest = hashlib.sha1(original_path.encode("utf-8")).hexdigest()[:12]
            cur.execute(
                "SELECT id, title, file_path FROM videos WHERE file_path LIKE %s ORDER BY created_at DESC, id DESC LIMIT 5",
                (f"%{digest}%",),
            )
            candidates = cur.fetchall()
            if candidates:
                preferred = None
                for candidate in candidates:
                    candidate_path = (candidate[2] or "").replace("\\", "/")
                    if "/remote_cache/" in candidate_path:
                        preferred = candidate
                        break
                row = preferred or candidates[0]
        if not row:
            return False
        video_id, existing_title, existing_path = row
        if existing_path and existing_path == replacement_path:
            return False
        cleaned_title = _sanitize_title(title) if title else None
        cur.execute(
            """
            UPDATE videos
            SET file_path = %s,
                title = COALESCE(%s, title)
            WHERE id = %s
            """,
            (replacement_path, cleaned_title, video_id),
        )
    return True


def _sync_venice_a2e_audio_replacements(limit: int = 200) -> None:
    now = time.time()
    if now - _VENICE_A2E_REPLACE_CACHE["checked"] < _VENICE_A2E_REPLACE_TTL:
        return
    _VENICE_A2E_REPLACE_CACHE["checked"] = now
    try:
        rows = ldb.list_venice_a2e_history(limit)
    except Exception:
        return
    ldb.ensure_schema()
    for row in rows:
        entry = _serialize_venice_a2e_history_row(row)
        previous_talking_url = entry.get("talking_video_url")
        entry = _backfill_venice_a2e_history_urls(entry)
        video_url = entry.get("video_url")
        talking_url = entry.get("talking_video_url")
        if not talking_url:
            continue
        title = entry.get("title") or entry.get("idea")
        replaced = False
        try:
            clean_title = _sanitize_title(title) if title else None
            replaced = _replace_venice_a2e_video_record(video_url, talking_url, clean_title)
            if not replaced:
                ldb.add_video(talking_url, clean_title, "venice_a2e", update_created_at=False)
        except Exception:
            replaced = False
        if previous_talking_url and previous_talking_url != talking_url:
            try:
                _replace_venice_a2e_video_record(previous_talking_url, talking_url, title)
            except Exception:
                pass
        if not video_url or video_url == talking_url or replaced:
            continue
        try:
            _replace_venice_a2e_video_record(video_url, talking_url, title)
        except Exception:
            continue


def _ensure_local_video_path(video_id: int, file_path: str | None, allow_download: bool = True) -> tuple[str | None, str | None]:
    if not file_path:
        return None, "video file missing"
    if os.path.exists(file_path):
        return file_path, None
    if not _is_remote_video_path(file_path):
        return None, "video file missing"
    cache_path = _remote_video_cache_path(video_id, file_path)
    if os.path.exists(cache_path):
        try:
            if os.path.getsize(cache_path) > 0:
                _update_video_file_path(video_id, cache_path)
                return cache_path, None
        except Exception:
            pass
    if not allow_download:
        return None, "cached video not found"
    temp_path = f"{cache_path}.part"
    try:
        print(f"[LazyEdit] Downloading remote video {file_path} -> {cache_path}")
        response = requests.get(file_path, stream=True, timeout=(10, 300))
        if not response.ok:
            return None, f"remote download failed ({response.status_code}): {response.text[:200]}"
        with open(temp_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=4 * 1024 * 1024):
                if chunk:
                    handle.write(chunk)
        os.replace(temp_path, cache_path)
        _update_video_file_path(video_id, cache_path)
        return cache_path, None
    except Exception as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        return None, f"remote download failed: {exc}"


def _serialize_venice_a2e_history_row(row: tuple) -> dict:
    entry = {
        "id": row[0],
        "step": row[1],
        "idea": row[2],
        "title": row[3],
        "image_prompt": row[4],
        "video_prompt": row[5],
        "audio_text": row[6],
        "negative_prompt": row[7],
        "aspect_ratio": row[8],
        "video_time": row[9],
        "audio_language": row[10],
        "venice_model": row[11],
        "image_url": row[12],
        "video_url": row[13],
        "audio_url": row[14],
        "talking_video_url": row[15],
        "queue_id": row[16],
        "events": row[17],
        "created_at": row[18].isoformat() if row[18] else None,
    }
    prompts = {}
    sources = {}
    if isinstance(entry.get("events"), list):
        for item in entry["events"]:
            if not isinstance(item, dict):
                continue
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            for key in ("image_prompt", "video_prompt", "audio_text"):
                if key not in prompts and data.get(key):
                    prompts[key] = data.get(key)
            for key in ("image_source_url", "video_source_url", "audio_source_url", "talking_source_url"):
                if key not in sources and data.get(key):
                    sources[key] = data.get(key)
    if not entry.get("image_prompt") and prompts.get("image_prompt"):
        entry["image_prompt"] = prompts["image_prompt"]
    if not entry.get("video_prompt") and prompts.get("video_prompt"):
        entry["video_prompt"] = prompts["video_prompt"]
    if not entry.get("audio_text") and prompts.get("audio_text"):
        entry["audio_text"] = prompts["audio_text"]
    if sources.get("image_source_url"):
        entry["image_source_url"] = sources["image_source_url"]
    if sources.get("video_source_url"):
        entry["video_source_url"] = sources["video_source_url"]
    if sources.get("audio_source_url"):
        entry["audio_source_url"] = sources["audio_source_url"]
    if sources.get("talking_source_url"):
        entry["talking_source_url"] = sources["talking_source_url"]

    def _preview_url(value: str | None) -> str | None:
        if not value:
            return None
        if _is_remote_url(value):
            return value
        return media_url_for_path(value)

    entry["image_media_url"] = _preview_url(entry.get("image_url"))
    entry["video_media_url"] = _preview_url(entry.get("video_url"))
    entry["audio_media_url"] = _preview_url(entry.get("audio_url"))
    entry["talking_media_url"] = _preview_url(entry.get("talking_video_url"))
    return entry


def _store_venice_a2e_history(step: str, data: dict, result: dict, extras: dict | None = None) -> None:
    prompts = result.get("prompts") if isinstance(result, dict) else {}
    if not isinstance(prompts, dict):
        prompts = {}
    record = {
        "step": step,
        "idea": data.get("idea") or data.get("prompt") or result.get("idea"),
        "title": data.get("title")
        or data.get("video_title")
        or data.get("videoTitle")
        or result.get("title")
        or prompts.get("title"),
        "image_prompt": result.get("image_prompt")
        or data.get("image_prompt")
        or data.get("imagePrompt")
        or prompts.get("image_prompt"),
        "video_prompt": result.get("video_prompt")
        or data.get("video_prompt")
        or data.get("videoPrompt")
        or prompts.get("video_prompt"),
        "audio_text": result.get("audio_text")
        or data.get("audio_text")
        or data.get("audioText")
        or prompts.get("audio_text"),
        "negative_prompt": data.get("negative_prompt") or data.get("negativePrompt"),
        "aspect_ratio": data.get("aspect_ratio") or data.get("aspectRatio"),
        "audio_language": data.get("audio_language") or data.get("audioLanguage"),
        "venice_model": data.get("venice_model") or data.get("veniceModel") or data.get("model"),
        "image_url": result.get("image_url"),
        "video_url": result.get("video_url"),
        "audio_url": result.get("audio_url"),
        "talking_video_url": result.get("talking_video_url"),
        "queue_id": data.get("queue_id") or data.get("queueId") or result.get("queue_id"),
        "events": result.get("events") or [],
    }
    if extras:
        record.update(extras)
    try:
        ldb.ensure_schema()
        ldb.add_venice_a2e_history(record)
    except Exception as exc:
        print(f"[V+A2E] history save failed: {exc}")


def _load_json_payload(path: str | None) -> dict | None:
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return None


def _get_video_row(video_id: int) -> tuple | None:
    ldb.ensure_schema()
    with ldb.get_cursor() as cur:
        cur.execute("SELECT id, file_path, title, created_at FROM videos WHERE id = %s", (video_id,))
        return cur.fetchone()


def _resolve_portrait_blurfill_for_video(
    video_id: int,
    burn_layout: Any,
) -> tuple[Any, str | None]:
    if not isinstance(burn_layout, dict):
        return burn_layout, None
    portrait_payload = burn_layout.get("portraitBlurFill")
    portrait_config = sanitize_portrait_blurfill(portrait_payload)
    if not portrait_config.get("enabled"):
        burn_layout["portraitBlurFill"] = portrait_config
        return burn_layout, None

    row = _get_video_row(video_id)
    video_path = row[1] if row else None
    if video_path:
        video_path, _error = _ensure_local_video_path(video_id, video_path)
    if not video_path:
        burn_layout["portraitBlurFill"] = portrait_config
        return burn_layout, None

    resolved_config, reason = resolve_portrait_blurfill_for_source(video_path, portrait_config)
    burn_layout["portraitBlurFill"] = resolved_config
    if reason:
        burn_layout["portraitBlurFillSkipReason"] = reason
        print(reason)
    return burn_layout, reason


def _serialize_publication_session_row(row: tuple | None) -> dict | None:
    if not row:
        return None
    config = row[5]
    if not isinstance(config, dict):
        try:
            config = json.loads(config or "{}")
        except Exception:
            config = {}
    burn_payload = None
    try:
        burn_row = ldb.get_latest_subtitle_burn(int(row[1]), publication_session_id=int(row[0]))
        if burn_row:
            _burn_id, burn_status, burn_output_path, burn_progress, _burn_config, burn_error, burn_created_at = burn_row
            burn_payload = {
                "status": burn_status,
                "output_url": media_url_for_path(burn_output_path) if burn_output_path else None,
                "progress": burn_progress,
                "error": burn_error,
                "created_at": burn_created_at.isoformat() if burn_created_at else None,
            }
    except Exception:
        burn_payload = None
    return {
        "id": row[0],
        "video_id": row[1],
        "title": row[2],
        "mode": row[3],
        "status": row[4],
        "config": config,
        "burn": burn_payload,
        "burn_output_url": burn_payload.get("output_url") if burn_payload else None,
        "burn_status": burn_payload.get("status") if burn_payload else None,
        "created_at": row[6].isoformat() if row[6] else None,
        "updated_at": row[7].isoformat() if row[7] else None,
        "deleted_at": row[8].isoformat() if row[8] else None,
    }


def _validate_publication_session(video_id: int, publication_session_id: int | None) -> int | None:
    if not publication_session_id:
        return None
    row = ldb.get_publication_session(publication_session_id)
    if not row or int(row[1]) != int(video_id) or row[8] is not None:
        raise ValueError("publication session not found")
    return publication_session_id


def _ensure_publication_session_for_options(video_id: int, options: dict, *, title: str | None = None) -> int | None:
    session_id = _parse_int_value(options.get("publicationSessionId"))
    if session_id:
        return _validate_publication_session(video_id, session_id)
    mode = str(options.get("publicationMode") or "override").strip().lower()
    if mode != "new":
        return None
    session_title = title or f"Publication {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    session_id = ldb.add_publication_session(video_id, session_title, mode="new", config=options)
    options["publicationSessionId"] = session_id
    return session_id


def _get_latest_metadata_payload(
    video_id: int,
    lang: str,
    publication_session_id: int | None = None,
) -> tuple[dict | None, str | None]:
    row = ldb.get_latest_video_metadata(video_id, lang, publication_session_id=publication_session_id)
    if not row:
        return None, None
    _, _, status, output_json_path, _, _ = row
    if status != "completed":
        return None, None
    payload = _load_json_payload(output_json_path)
    return payload, output_json_path


def _get_publish_dir(video_path: str) -> str:
    base_dir = os.path.dirname(video_path)
    publish_dir = os.path.join(base_dir, "publish")
    os.makedirs(publish_dir, exist_ok=True)
    return publish_dir


def _pick_publish_video_path(video_id: int, fallback_path: str, publication_session_id: int | None = None) -> str:
    latest_burn = ldb.get_latest_subtitle_burn(video_id, publication_session_id=publication_session_id)
    if latest_burn:
        _, status, output_path, _, _, _, _ = latest_burn
        if status == "completed" and output_path and os.path.exists(output_path):
            return output_path
    return fallback_path


def _probe_publish_video(path: str) -> dict[str, Any]:
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                (
                    "format=format_name,duration:stream=index,codec_type,"
                    "codec_name,codec_tag_string,pix_fmt,width,height"
                ),
                "-of",
                "json",
                path,
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=45,
        )
        return json.loads(result.stdout or "{}")
    except Exception as exc:
        print(f"Publish video probe failed for {path}: {exc}")
        return {}


def _publish_video_is_browser_safe(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    payload = _probe_publish_video(path)
    streams = payload.get("streams") if isinstance(payload, dict) else None
    if not isinstance(streams, list):
        return False
    video_stream = next(
        (stream for stream in streams if stream.get("codec_type") == "video"),
        None,
    )
    if not video_stream:
        return False
    video_codec = str(video_stream.get("codec_name") or "").lower()
    pixel_format = str(video_stream.get("pix_fmt") or "").lower()
    if video_codec != "h264":
        return False
    if pixel_format not in {"yuv420p", "yuvj420p"}:
        return False
    for stream in streams:
        if stream.get("codec_type") != "audio":
            continue
        audio_codec = str(stream.get("codec_name") or "").lower()
        if audio_codec and audio_codec != "aac":
            return False
    return True


def _ensure_browser_safe_publish_video(video_path: str, publish_dir: str, bundle_stem: str) -> str:
    """Return an MP4 that browser upload controls can read reliably."""
    if _publish_video_is_browser_safe(video_path):
        return video_path

    os.makedirs(publish_dir, exist_ok=True)
    output_path = os.path.join(publish_dir, f"{bundle_stem}_browser_upload.mp4")
    try:
        if (
            os.path.exists(output_path)
            and os.path.getmtime(output_path) >= os.path.getmtime(video_path)
            and _publish_video_is_browser_safe(output_path)
        ):
            return output_path
    except Exception:
        pass

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path,
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-sn",
        "-dn",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        output_path,
    ]
    try:
        subprocess.run(
            cmd,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=PUBLISH_PROCESS_TIMEOUT,
        )
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"browser-safe publish transcode failed: {details[-1000:]}") from exc

    if not _publish_video_is_browser_safe(output_path):
        raise RuntimeError("browser-safe publish transcode produced an incompatible MP4")
    return output_path


def _cover_path_for_video(file_path: str, publication_session_id: int | None = None) -> tuple[str, str, str, str]:
    base_name = os.path.splitext(os.path.basename(file_path))[0]
    publish_dir = _publication_session_publish_dir(file_path, publication_session_id)
    cover_filename = f"{base_name}_cover.jpg"
    cover_path = os.path.join(publish_dir, cover_filename)
    return base_name, publish_dir, cover_filename, cover_path


def _existing_cover_payload(
    video_id_i: int,
    file_path: str,
    publication_session_id: int | None = None,
) -> tuple[int, dict]:
    _base_name, _publish_dir, _cover_filename, cover_path = _cover_path_for_video(file_path, publication_session_id)
    if not publication_session_id:
        legacy_cover_path = os.path.join(os.path.dirname(file_path), os.path.basename(cover_path))
        if not os.path.exists(cover_path) and os.path.exists(legacy_cover_path):
            shutil.copy2(legacy_cover_path, cover_path)

    if not os.path.exists(cover_path):
        return 404, {"error": "cover not found", "publication_session_id": publication_session_id}

    return 200, {
        "status": "completed",
        "video_id": video_id_i,
        "publication_session_id": publication_session_id,
        "cover_path": cover_path,
        "cover_url": media_url_for_path(cover_path),
    }


def _extract_cover_for_video(
    video_id_i: int,
    *,
    lang: str = "zh",
    publication_session_id: int | None = None,
    force: bool = True,
) -> tuple[int, dict]:
    row = _get_video_row(video_id_i)
    if not row:
        return 404, {"error": "video not found"}
    _, file_path, _, _ = row
    file_path, error = _ensure_local_video_path(video_id_i, file_path)
    if not file_path:
        return 404, {"error": error or "video file missing"}

    if not force:
        existing_status, existing_payload = _existing_cover_payload(video_id_i, file_path, publication_session_id)
        if existing_status == 200:
            return existing_status, existing_payload

    metadata_payload, _ = _get_latest_metadata_payload(
        video_id_i,
        lang,
        publication_session_id=publication_session_id,
    )
    if not metadata_payload and lang != "en":
        metadata_payload, _ = _get_latest_metadata_payload(
            video_id_i,
            "en",
            publication_session_id=publication_session_id,
        )
    if not metadata_payload:
        return 400, {
            "error": "metadata missing; generate metadata first",
            "publication_session_id": publication_session_id,
        }

    cover_timestamp_raw = metadata_payload.get("cover")
    if not cover_timestamp_raw:
        return 400, {
            "error": "cover timestamp missing in metadata",
            "publication_session_id": publication_session_id,
        }

    _base_name, _publish_dir, _cover_filename, cover_path = _cover_path_for_video(file_path, publication_session_id)
    cover_timestamp, _ = validate_timestamp(str(cover_timestamp_raw))
    video_for_cover = _pick_publish_video_path(
        video_id_i,
        file_path,
        publication_session_id=publication_session_id,
    )

    try:
        extract_cover(video_for_cover, cover_path, cover_timestamp)
    except Exception as exc:
        return 500, {
            "error": "cover extraction failed",
            "details": str(exc),
            "publication_session_id": publication_session_id,
        }

    return 200, {
        "status": "completed",
        "video_id": video_id_i,
        "publication_session_id": publication_session_id,
        "cover_path": cover_path,
        "cover_url": media_url_for_path(cover_path),
        "timestamp": cover_timestamp,
    }


def _simplify_metadata_payload(metadata: dict) -> dict:
    simplified = dict(metadata or {})
    for key in ("title", "brief_description", "middle_description", "long_description"):
        if isinstance(simplified.get(key), str):
            simplified[key] = convert_traditional_to_simplified(simplified[key])
    tags = simplified.get("tags")
    if isinstance(tags, list):
        simplified["tags"] = [
            convert_traditional_to_simplified(tag) if isinstance(tag, str) else tag for tag in tags
        ]
    return simplified


def _build_placeholder_metadata(title: str | None) -> dict:
    fallback_title = title or "Untitled video"
    return {
        "title": fallback_title,
        "brief_description": "No transcription available.",
        "middle_description": "No transcription available.",
        "long_description": "No transcription available.",
        "tags": [],
        "english_words_to_learn": [],
        "teaser": {"start": "00:00:00,000", "end": "00:00:00,000"},
        "cover": "00:00:00,000",
    }


_AUTOPUBLISH_URL_CACHE = {"url": None, "checked": 0.0}
_AUTOPUBLISH_URL_TTL = 30.0

_VENICE_A2E_REPLACE_CACHE = {"checked": 0.0}
_VENICE_A2E_REPLACE_TTL = 30.0


def _iter_autopublish_candidates() -> list[str]:
    env_url = os.getenv("LAZYEDIT_AUTOPUBLISH_URL") or os.getenv("AUTOPUBLISH_URL")
    candidates = []
    if env_url:
        candidates.append(env_url)

    host_env = os.getenv("LAZYEDIT_AUTOPUBLISH_HOST") or os.getenv("AUTOPUBLISH_HOST")
    port_env = os.getenv("LAZYEDIT_AUTOPUBLISH_PORT") or os.getenv("AUTOPUBLISH_PORT")
    if host_env:
        if port_env:
            candidates.append(f"http://{host_env}:{port_env}/publish")
        else:
            candidates.append(f"http://{host_env}/publish")

    if AUTOPUBLISH_URL:
        candidates.append(AUTOPUBLISH_URL)

    # Known defaults in this environment.
    candidates.append("http://localhost:8081/publish")
    candidates.append("http://lazyingart:8081/publish")

    seen = set()
    ordered = []
    for item in candidates:
        if not item or item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def _is_host_reachable(url: str, timeout: float = 1.0) -> bool:
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            return False
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _resolve_autopublish_url() -> str | None:
    now = time.time()
    cached = _AUTOPUBLISH_URL_CACHE
    if cached["checked"] and now - cached["checked"] < _AUTOPUBLISH_URL_TTL:
        return cached["url"]
    for candidate in _iter_autopublish_candidates():
        if _is_host_reachable(candidate):
            cached["url"] = candidate
            cached["checked"] = now
            return candidate
    cached["url"] = None
    cached["checked"] = now
    return None


def _autopublish_queue_url(publish_url: str) -> str:
    parsed = urlparse(publish_url)
    path = parsed.path or ""
    if path.endswith("/publish"):
        queue_path = f"{path}/queue"
    else:
        queue_path = "/publish/queue"
    return parsed._replace(path=queue_path, query="").geturl()


def _normalize_publish_platform_flags(data: dict) -> dict[str, bool]:
    platforms_raw = data.get("platforms") or data.get("publish") or {}
    platform_flags: dict[str, bool] = {}
    if isinstance(platforms_raw, list):
        platform_flags = {str(item): True for item in platforms_raw}
    elif isinstance(platforms_raw, dict):
        platform_flags = {str(key): bool(value) for key, value in platforms_raw.items()}

    if not platform_flags:
        platform_flags = {
            "xiaohongshu": bool(data.get("publish_xhs")),
            "douyin": bool(data.get("publish_douyin")),
            "bilibili": bool(data.get("publish_bilibili")),
            "shipinhao": bool(data.get("publish_shipinhao")),
            "youtube": bool(data.get("publish_youtube")),
            "instagram": bool(data.get("publish_instagram")),
        }

    allowed = {"xiaohongshu", "douyin", "bilibili", "shipinhao", "youtube", "instagram"}
    return {key: bool(value) for key, value in platform_flags.items() if key in allowed}


def _selected_platforms(platform_flags: dict[str, bool]) -> list[str]:
    ordered = ["xiaohongshu", "douyin", "bilibili", "shipinhao", "youtube", "instagram"]
    return [key for key in ordered if platform_flags.get(key)]


def _normalize_publish_status(raw_status: str | None) -> str:
    value = str(raw_status or "").strip().lower()
    if value in {"done", "completed", "published", "success"}:
        return "done"
    if value in {"failed", "error"}:
        return "failed"
    if value in {"running", "processing", "working", "uploading", "submitted"}:
        return "running"
    return "queued"


def _prepare_publish_bundle(
    video_id_i: int,
    platform_flags: dict[str, bool],
    *,
    burn_subtitles: bool = True,
    use_processed_output: bool | None = None,
    publication_session_id: int | None = None,
    publish_category: str | None = None,
    youtube_playlist: str | None = None,
    shipinhao_collection: str | None = None,
) -> tuple[int, dict]:
    row = _get_video_row(video_id_i)
    if not row:
        return 404, {"error": "video not found"}
    _, file_path, _, _ = row
    file_path, error = _ensure_local_video_path(video_id_i, file_path)
    if not file_path:
        return 404, {"error": error or "video file missing"}

    metadata_zh, _ = _get_latest_metadata_payload(video_id_i, "zh", publication_session_id=publication_session_id)
    if not metadata_zh:
        return 400, {"error": "Chinese metadata missing; generate metadata first"}

    metadata_en, _ = _get_latest_metadata_payload(video_id_i, "en", publication_session_id=publication_session_id)
    if not metadata_en:
        metadata_en = metadata_zh

    metadata_payload = _simplify_metadata_payload(metadata_zh)
    metadata_payload = apply_publish_category(
        metadata_payload,
        media_kind="video",
        source_path=file_path,
        publish_category=publish_category,
        youtube_playlist=youtube_playlist,
        shipinhao_collection=shipinhao_collection,
    )
    metadata_en = apply_publish_category(
        metadata_en,
        media_kind="video",
        source_path=file_path,
        publish_category=metadata_payload.get("publish_category"),
        youtube_playlist=metadata_payload.get("youtube_playlist"),
        shipinhao_collection=metadata_payload.get("shipinhao_collection"),
    )
    metadata_payload["english_version"] = metadata_en
    metadata_ja, _ = _get_latest_metadata_payload(
        video_id_i, "ja", publication_session_id=publication_session_id
    )
    if metadata_ja:
        metadata_payload["japanese_version"] = metadata_ja
    metadata_payload["source_video_path"] = file_path

    base_name = os.path.splitext(os.path.basename(file_path))[0]
    publish_dir = _publication_session_publish_dir(file_path, publication_session_id)
    session_suffix = f"_session_{publication_session_id}" if publication_session_id else ""
    video_filename = f"{base_name}{session_suffix}_highlighted.mp4"
    cover_filename = f"{base_name}_cover.jpg"
    bundle_stem = f"{base_name}{session_suffix}"
    metadata_filename = f"{bundle_stem}_metadata.json"

    metadata_payload["video_filename"] = video_filename
    metadata_payload["cover_filename"] = cover_filename

    if use_processed_output is None:
        use_processed_output = burn_subtitles

    selected_video_path = (
        _pick_publish_video_path(video_id_i, file_path, publication_session_id=publication_session_id)
        if use_processed_output
        else preprocess_if_needed(file_path)
    )
    try:
        video_to_publish = _ensure_browser_safe_publish_video(
            selected_video_path,
            publish_dir,
            bundle_stem,
        )
    except Exception as exc:
        return 500, {"error": "publish video compatibility failed", "details": str(exc)}
    _base_name, _cover_publish_dir, _cover_filename, cover_path = _cover_path_for_video(
        file_path,
        publication_session_id,
    )
    if not os.path.exists(cover_path):
        cover_timestamp_raw = metadata_payload.get("cover") or "00:00:01,000"
        cover_timestamp, _ = validate_timestamp(str(cover_timestamp_raw))
        try:
            extract_cover(video_to_publish, cover_path, cover_timestamp)
        except Exception as exc:
            return 500, {"error": "cover extraction failed", "details": str(exc)}

    metadata_path = os.path.join(publish_dir, metadata_filename)
    with open(metadata_path, "w", encoding="utf-8") as handle:
        json.dump(metadata_payload, handle, ensure_ascii=False, indent=2)

    zip_path = os.path.join(publish_dir, f"{bundle_stem}.zip")
    input_json, input_srt = find_latest_transcription_outputs(
        os.path.dirname(file_path),
        base_name,
        use_polished=True,
        publication_session_id=publication_session_id,
    )
    extra_files = [path for path in (input_json, input_srt) if path]
    with zipfile.ZipFile(zip_path, "w") as zipf:
        zipf.write(video_to_publish, arcname=video_filename)
        if os.path.exists(cover_path):
            zipf.write(cover_path, arcname=cover_filename)
        zipf.write(metadata_path, arcname=metadata_filename)
        for extra in extra_files:
            if os.path.exists(extra):
                zipf.write(extra, arcname=os.path.basename(extra))

    zip_url = media_url_for_path(zip_path)
    return 200, {
        "status": "ready",
        "zip_path": zip_path,
        "zip_url": zip_url,
        "metadata_path": metadata_path,
        "cover_path": cover_path if os.path.exists(cover_path) else None,
        "video_path": video_to_publish,
        "selected_video_path": selected_video_path,
        "browser_safe_publish_video": video_to_publish,
        "browser_safe_transcoded": video_to_publish != selected_video_path,
        "platforms": platform_flags,
        "burn_subtitles": burn_subtitles,
        "use_processed_output": bool(use_processed_output),
        "publication_session_id": publication_session_id,
    }


def _post_publish_zip(zip_path: str, platform_flags: dict[str, bool], test_mode: bool) -> tuple[str | None, Any, Any]:
    autopublish_url = _resolve_autopublish_url()
    if not autopublish_url:
        return None, None, {"warning": "autopublish service not reachable"}

    params = {
        "filename": os.path.basename(zip_path),
        "publish_xhs": str(platform_flags.get("xiaohongshu", False)).lower(),
        "publish_douyin": str(platform_flags.get("douyin", False)).lower(),
        "publish_bilibili": str(platform_flags.get("bilibili", False)).lower(),
        "publish_shipinhao": str(platform_flags.get("shipinhao", False)).lower(),
        "publish_y2b": str(platform_flags.get("youtube", False)).lower(),
        "publish_instagram": str(platform_flags.get("instagram", False)).lower(),
        "test": str(test_mode).lower(),
    }

    local_delivery = local_package_params(zip_path, autopublish_url)
    if local_delivery:
        response = requests.post(
            autopublish_url, params={**params, **local_delivery},
            data=b'', timeout=(10, AUTOPUBLISH_TIMEOUT),
        )
    else:
        with open(zip_path, "rb") as handle:
            response = requests.post(
                autopublish_url,
                params=params,
                data=handle,
                headers={"Content-Type": "application/octet-stream"},
                timeout=(10, AUTOPUBLISH_TIMEOUT),
            )
    try:
        payload = response.json()
    except Exception:
        payload = None
    return autopublish_url, response, payload


def _local_api_json_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    timeout: int = 120,
) -> tuple[int, dict, str]:
    response = requests.request(
        method.upper(),
        f"http://127.0.0.1:{PORT}{path}",
        json=payload,
        timeout=(10, timeout),
    )
    try:
        parsed = response.json()
    except Exception:
        parsed = {}
    return response.status_code, parsed, response.text


def _extract_process_error(payload: dict | None) -> str:
    if not isinstance(payload, dict):
        return "process failed"
    if payload.get("error"):
        return str(payload.get("error"))
    steps = payload.get("steps")
    if isinstance(steps, dict):
        for step_name, step in steps.items():
            if not isinstance(step, dict):
                continue
            status = str(step.get("status") or "").lower()
            if status in {"error", "failed"}:
                return str(step.get("detail") or step_name)
    return "process failed"


def _ready_for_publish_with_options(
    payload: dict | None,
    *,
    burn_subtitles: bool,
    require_burn: bool | None = None,
    require_transcription: bool = True,
) -> bool:
    if not isinstance(payload, dict):
        return False
    steps = payload.get("steps")
    if not isinstance(steps, dict):
        return bool(payload.get("ready_for_publish"))

    if require_burn is None:
        require_burn = burn_subtitles

    # Frame captions enrich metadata, but transcription and creator notes are
    # sufficient publication inputs. A caption backend outage must not block an
    # otherwise complete video package.
    required_steps = ["keyframes", "metadata_zh", "metadata_en", "cover"]
    if require_transcription:
        required_steps.insert(0, "transcribe")
    if burn_subtitles:
        required_steps.append("translate")
    if require_burn:
        required_steps.append("burn")

    if (steps.get("metadata_zh") or {}).get("status") != "done":
        return False
    if (steps.get("cover") or {}).get("status") != "done":
        return False

    for name in required_steps:
        status = (steps.get(name) or {}).get("status")
        if burn_subtitles and name == "translate":
            if status != "done":
                return False
        elif require_burn and name == "burn":
            if status != "done":
                return False
        elif status not in {"done", "skipped"}:
            return False
    return True


def _publish_requires_processing(status_payload, config, logo_settings):
    """Shared publish/hosted-meter decision; a completed run is free to reuse."""
    burn = bool(config.get("burnSubtitles", True))
    auto_correct = bool(config.get("autoCorrectSubtitles", False)) and bool(
        str(config.get("autoCorrectPrompt") or "").strip()
    )
    metadata_prompt = str(config.get("metadataPrompt") or "").strip() if bool(
        config.get("useCorrectionPromptForMetadata", True)
    ) else ""
    require_burn = burn or _logo_overlay_enabled(logo_settings) or is_portrait_blurfill_enabled(
        (config.get("burnLayout") or {}).get("portraitBlurFill")
    )
    return bool(auto_correct or metadata_prompt or not _ready_for_publish_with_options(
        status_payload, burn_subtitles=burn, require_burn=require_burn,
        require_transcription=not bool(config.get("authoritativeSubtitles", False)),
    ))


def _serialize_publish_job_row(row: tuple) -> dict:
    platforms_raw = row[3]
    if isinstance(platforms_raw, dict):
        platform_flags = platforms_raw
    else:
        try:
            platform_flags = json.loads(platforms_raw or "{}")
        except Exception:
            platform_flags = {}
    zip_path = row[6]
    zip_url = media_url_for_path(zip_path) if zip_path and os.path.exists(zip_path) else None
    filename = row[11] or (os.path.basename(zip_path) if zip_path else None)
    title = row[18] or (filename.replace(".zip", "") if filename else None)
    config = row[20] if len(row) > 20 and isinstance(row[20], dict) else {}
    publication_session_id = row[21] if len(row) > 21 else None
    return {
        "id": row[0],
        "video_id": row[1],
        "status": _normalize_publish_status(row[2]),
        "internal_status": row[2],
        "platforms": _selected_platforms(platform_flags),
        "detail": row[5],
        "zip_url": zip_url,
        "zip_path": zip_path,
        "filename": filename,
        "remote_job_id": row[10],
        "remote_status": row[12],
        "error": row[13],
        "created_at": row[14].isoformat() if row[14] else None,
        "updated_at": row[15].isoformat() if row[15] else None,
        "started_at": row[16].isoformat() if row[16] else None,
        "finished_at": row[17].isoformat() if row[17] else None,
        "title": title,
        "file_path": row[19],
        "config": _sanitize_publish_options(config),
        "publication_session_id": publication_session_id,
        "source": "local",
    }


def _serialize_remote_publish_job(job: dict) -> dict:
    remote_job_id = job.get("job_id") or job.get("id")
    payload = {
        "id": remote_job_id or job.get("filename"),
        "video_id": None,
        "status": _normalize_publish_status(job.get("status")),
        "internal_status": job.get("status"),
        "platforms": list(job.get("platforms") or []),
        "detail": job.get("detail") or job.get("message"),
        "zip_url": None,
        "zip_path": None,
        "filename": job.get("filename"),
        "remote_job_id": remote_job_id,
        "remote_status": job.get("status"),
        "error": job.get("error"),
        "created_at": job.get("created_at"),
        "updated_at": job.get("updated_at"),
        "started_at": None,
        "finished_at": None,
        "title": None,
        "file_path": None,
        "source": "remote",
    }
    attention = sanitize_remote_attention(
        str(remote_job_id) if remote_job_id else None,
        job.get("attention"),
    )
    if attention:
        payload["attention"] = attention
    return payload


def _parse_job_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except Exception:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone().replace(tzinfo=None)
    return parsed


def _seconds_since_job_timestamp(job: dict) -> float | None:
    for key in ("updated_at", "started_at", "created_at"):
        parsed = _parse_job_datetime(job.get(key))
        if parsed:
            return max(0.0, (datetime.now() - parsed).total_seconds())
    return None


def _mark_stale_remote_publish_job(job: dict) -> dict:
    error = (
        "Remote AutoPublish job is no longer present in the reachable remote queue; "
        "LazyEdit marked this old local row stale so the publish pool can continue."
    )
    merged_job = dict(job)
    merged_job["status"] = "failed"
    merged_job["remote_status"] = "stale_remote_missing"
    merged_job["error"] = job.get("error") or error
    merged_job["detail"] = job.get("detail") or error
    try:
        ldb.update_publish_job(
            int(job["id"]),
            status="failed",
            detail=merged_job["detail"],
            remote_status="stale_remote_missing",
            error=merged_job["error"],
            finished=True,
        )
    except Exception as exc:
        print(f"Failed to mark stale publish job {job.get('id')}: {exc}")
    return merged_job


def _merge_publish_queue_jobs(
    local_jobs: list[dict],
    remote_jobs: list[dict],
    *,
    remote_queue_available: bool = False,
) -> list[dict]:
    remote_by_id = {}
    remote_by_filename = {}
    for job in remote_jobs:
        key = str(job.get("remote_job_id") or "")
        if key:
            remote_by_id[key] = job
        filename = str(job.get("filename") or "")
        remote_status = str(job.get("status") or "").lower()
        if filename and remote_status in {"queued", "running"}:
            remote_by_filename[filename] = job

    merged: list[dict] = []
    used_remote_keys: set[str] = set()

    for job in local_jobs:
        merged_job = dict(job)
        matched_remote = None
        remote_job_id = str(job.get("remote_job_id") or "")
        local_status = str(job.get("status") or "").lower()
        if remote_job_id:
            matched_remote = remote_by_id.get(remote_job_id)
        if not matched_remote:
            matched_remote = find_uncertain_dispatch_receipt(job, remote_jobs)
        if (
            not matched_remote
            and not remote_job_id
            and local_status in {"queued", "running"}
            and job.get("remote_status") != "dispatch_unknown"
            and job.get("filename")
        ):
            matched_remote = remote_by_filename.get(str(job.get("filename")))

        if matched_remote:
            remote_key = str(matched_remote.get("remote_job_id") or matched_remote.get("filename") or "")
            if remote_key:
                used_remote_keys.add(remote_key)
            merged_job["remote_job_id"] = matched_remote.get("remote_job_id") or merged_job.get("remote_job_id")
            merged_job["remote_status"] = matched_remote.get("remote_status")
            receipt_status = matched_remote.get("status")
            local_receipt_status = (
                "running" if receipt_status in {"queued", "running"} else receipt_status
            )
            if job.get("source") == "local" and (
                not remote_job_id
                or (receipt_status in {"queued", "running"} and local_status != "running")
            ):
                ldb.update_publish_job(
                    int(job["id"]),
                    remote_job_id=matched_remote.get("remote_job_id"),
                    status=local_receipt_status,
                    remote_status=matched_remote.get("remote_status"),
                    error=matched_remote.get("error"),
                    detail="AutoPublish receipt reconciled",
                )
                merged_job["internal_status"] = local_receipt_status
                merged_job["error"] = matched_remote.get("error")
                merged_job["detail"] = "AutoPublish receipt reconciled"
            if receipt_status in {"queued", "running"}:
                merged_job["error"] = matched_remote.get("error")
            if matched_remote.get("platforms"):
                merged_job["platforms"] = matched_remote.get("platforms")
            if matched_remote.get("updated_at"):
                merged_job["updated_at"] = matched_remote.get("updated_at")
            if matched_remote.get("error"):
                merged_job["error"] = matched_remote.get("error")
            if matched_remote.get("attention"):
                merged_job["attention"] = matched_remote.get("attention")
            remote_status = matched_remote.get("status")
            if remote_status:
                merged_job["status"] = remote_status
                if remote_status == "done":
                    merged_job["error"] = None
            if matched_remote.get("detail") and merged_job.get("status") in {"queued", "running"}:
                merged_job["detail"] = merged_job.get("detail") or matched_remote.get("detail")

            final_status = merged_job.get("status")
            if job.get("source") == "local" and final_status in {"done", "failed"} and job.get("id"):
                ldb.update_publish_job(
                    int(job["id"]),
                    status=final_status,
                    detail=merged_job.get("detail"),
                    remote_status=matched_remote.get("remote_status"),
                    error=None if final_status == "done" else merged_job.get("error"),
                    finished=True,
                )
        elif (
            remote_queue_available
            and job.get("source") == "local"
            and local_status in {"queued", "running"}
            and remote_job_id
            and _seconds_since_job_timestamp(job) is not None
            and _seconds_since_job_timestamp(job) >= PUBLISH_REMOTE_STALE_SECONDS
        ):
            merged_job = _mark_stale_remote_publish_job(job)

        merged.append(merged_job)

    for remote_job in remote_jobs:
        remote_key = str(remote_job.get("remote_job_id") or remote_job.get("filename") or "")
        if remote_key and remote_key in used_remote_keys:
            continue
        merged.append(remote_job)

    active_jobs = sorted(
        [job for job in merged if job.get("status") in {"queued", "running"}],
        key=lambda job: ((job.get("created_at") or ""), str(job.get("id") or job.get("filename") or "")),
    )
    history_jobs = sorted(
        [job for job in merged if job.get("status") not in {"queued", "running"}],
        key=lambda job: ((job.get("updated_at") or job.get("created_at") or ""), str(job.get("id") or job.get("filename") or "")),
        reverse=True,
    )
    return active_jobs + history_jobs[:max(0, PUBLISH_QUEUE_HISTORY_LIMIT - len(active_jobs))]


def _load_publish_queue_payload() -> dict:
    local_jobs = [_serialize_publish_job_row(row) for row in ldb.list_publish_jobs(PUBLISH_QUEUE_HISTORY_LIMIT)]
    autopublish_url = _resolve_autopublish_url()
    remote_jobs: list[dict] = []
    warning = None
    remote_queue_available = False

    if autopublish_url:
        queue_url = _autopublish_queue_url(autopublish_url)
        try:
            resp = requests.get(queue_url, timeout=(5, AUTOPUBLISH_TIMEOUT))
            if resp.ok:
                payload = resp.json()
                remote_jobs = [_serialize_remote_publish_job(job) for job in (payload.get("jobs") or []) if isinstance(job, dict)]
                remote_queue_available = True
            else:
                warning = f"autopublish queue failed ({resp.status_code})"
        except Exception as exc:
            warning = f"autopublish queue failed: {exc}"

    merged_jobs = _merge_publish_queue_jobs(
        local_jobs,
        remote_jobs,
        remote_queue_available=remote_queue_available,
    )
    status = "ok"
    if warning and not remote_jobs and not local_jobs:
        status = "unavailable"
    elif warning:
        status = "degraded"

    payload = {
        "status": status,
        "jobs": merged_jobs,
        "queue_size": sum(1 for job in merged_jobs if job.get("status") in {"queued", "running"}),
        "is_publishing": any(job.get("status") == "running" for job in merged_jobs),
    }
    if warning:
        payload["warning"] = warning
    return payload


def _wake_publish_worker() -> None:
    _ensure_publish_worker_started()
    PUBLISH_WORKER_WAKE_EVENT.set()


def _process_publish_job(job_row: tuple) -> None:
    job_id = int(job_row[0])
    video_id = int(job_row[1])
    platforms_raw = job_row[3]
    if isinstance(platforms_raw, dict):
        platform_flags = platforms_raw
    else:
        try:
            platform_flags = json.loads(platforms_raw or "{}")
        except Exception:
            platform_flags = {}
    test_mode = bool(job_row[4])
    job_config = _sanitize_publish_options(job_row[18] if len(job_row) > 18 else {})
    publication_session_id = _parse_int_value(job_row[19] if len(job_row) > 19 else None)
    if not publication_session_id:
        publication_session_id = _parse_int_value(job_config.get("publicationSessionId"))
    burn_subtitles = bool(job_config.get("burnSubtitles", True))
    auto_correct_subtitles = bool(job_config.get("autoCorrectSubtitles", False))
    authoritative_subtitles = bool(job_config.get("authoritativeSubtitles", False))
    auto_correct_prompt = str(job_config.get("autoCorrectPrompt") or "").strip()
    if auto_correct_subtitles and not auto_correct_prompt:
        auto_correct_subtitles = False
    metadata_prompt = ""
    if bool(job_config.get("useCorrectionPromptForMetadata", True)):
        metadata_prompt = str(job_config.get("metadataPrompt") or "").strip()
    use_polished = bool(job_config.get("usePolishedSubtitles", False)) or auto_correct_subtitles
    translation_languages = job_config.get("translationLanguages") or _load_translation_languages_setting()
    job_logo_settings = job_config.get("logo")
    logo_settings = (
        _sanitize_logo_settings(job_logo_settings)
        if isinstance(job_logo_settings, dict)
        else _load_logo_settings_setting()
    )
    logo_overlay_required = _logo_overlay_enabled(logo_settings)
    if isinstance(job_config.get("burnLayout"), dict):
        resolved_burn_layout, _portrait_skip_reason = _resolve_portrait_blurfill_for_video(
            video_id,
            dict(job_config["burnLayout"]),
        )
        job_config["burnLayout"] = resolved_burn_layout
    portrait_blurfill_required = is_portrait_blurfill_enabled(
        (job_config.get("burnLayout") or {}).get("portraitBlurFill")
    )
    processed_output_required = burn_subtitles or logo_overlay_required or portrait_blurfill_required

    ldb.update_publish_job(job_id, detail="Checking publish prerequisites")
    status_code, status_payload, _status_text = _local_api_json_request(
        "GET",
        f"/api/videos/{video_id}/process-status"
        + "?" + urlencode({
            "translationLanguages": ",".join(translation_languages),
            **({"publicationSessionId": publication_session_id} if publication_session_id else {}),
        }),
        timeout=30,
    )
    if status_code >= 400:
        raise RuntimeError(status_payload.get("error") or "process status check failed")

    if _publish_requires_processing(status_payload, job_config, logo_settings):
        ldb.update_publish_job(job_id, detail="Processing video before publish")
        process_steps = [
            "keyframes",
            "metadata_zh",
            "metadata_en",
            "metadata_ja",
            "cover",
        ]
        if not authoritative_subtitles:
            process_steps.insert(1, "transcribe")
        insert_at = 3
        if burn_subtitles:
            process_steps.insert(insert_at, "translate")
            insert_at += 1
        if processed_output_required:
            process_steps.insert(insert_at, "burn")
        if auto_correct_subtitles:
            process_steps.insert(3, "polish")
        process_payload: dict[str, Any] = {
            "async": False,
            "steps": process_steps,
            "burnSubtitles": burn_subtitles,
            "translation_languages": translation_languages,
            "usePolishedSubtitles": use_polished,
            "autoCorrectSubtitles": auto_correct_subtitles,
            "autoCorrectPrompt": auto_correct_prompt,
            "polish_notes": auto_correct_prompt,
            "notes": metadata_prompt,
            "publicationSessionId": publication_session_id,
            "publicationMode": "override",
        }
        if job_config.get("burnLayout"):
            process_payload["burnLayout"] = job_config["burnLayout"]
        if job_config.get("publishCategory"):
            process_payload["publishCategory"] = job_config["publishCategory"]
        if logo_settings.get("enabled") and logo_settings.get("logoPath"):
            process_payload["logo"] = logo_settings
        process_code, process_payload_out, _process_text = _local_api_json_request(
            "POST",
            f"/api/videos/{video_id}/process",
            process_payload,
            timeout=PUBLISH_PROCESS_TIMEOUT,
        )
        if process_code >= 400:
            raise RuntimeError(_extract_process_error(process_payload_out))

    ldb.update_publish_job(job_id, detail="Preparing publish bundle")
    bundle_status, bundle_payload = _prepare_publish_bundle(
        video_id,
        platform_flags,
        burn_subtitles=burn_subtitles,
        use_processed_output=processed_output_required,
        publication_session_id=publication_session_id,
        publish_category=job_config.get("publishCategory") or job_config.get("publish_category"),
        youtube_playlist=job_config.get("youtubePlaylist") or job_config.get("youtube_playlist"),
        shipinhao_collection=job_config.get("shipinhaoCollection") or job_config.get("shipinhao_collection"),
    )
    if bundle_status >= 400:
        raise RuntimeError(bundle_payload.get("error") or bundle_payload.get("details") or "publish bundle failed")

    zip_path = bundle_payload.get("zip_path")
    zip_filename = os.path.basename(zip_path) if zip_path else None
    ldb.update_publish_job(
        job_id,
        detail="Sending ZIP to AutoPublish",
        zip_path=bundle_payload.get("zip_path"),
        metadata_path=bundle_payload.get("metadata_path"),
        cover_path=bundle_payload.get("cover_path"),
        video_path=bundle_payload.get("video_path"),
        remote_filename=zip_filename,
    )

    try:
        autopublish_url, response, response_payload = _post_publish_zip(zip_path, platform_flags, test_mode)
    except requests.RequestException as exc:
        # The server may have accepted the ZIP before its response was lost.
        # Keep this intent; queue polling reconciles it without reposting.
        ldb.update_publish_job(
            job_id, status="running", remote_status="dispatch_unknown",
            detail="Awaiting AutoPublish receipt; do not resubmit",
            error=str(exc),
        )
        return
    if not autopublish_url or response is None:
        raise RuntimeError("autopublish service not reachable")
    if not response.ok:
        error_body = ""
        if isinstance(response_payload, dict):
            error_body = str(response_payload.get("error") or response_payload.get("message") or "")
        if not error_body:
            error_body = response.text[:500]
        raise RuntimeError(error_body or f"autopublish failed ({response.status_code})")

    remote_job_id = None
    remote_status = "queued"
    detail = "Queued in AutoPublish"
    if isinstance(response_payload, dict):
        remote_job_id = response_payload.get("job_id") or response_payload.get("id")
        remote_status = str(response_payload.get("status") or remote_status)
        detail = str(response_payload.get("message") or response_payload.get("detail") or detail)

    final_status = _normalize_publish_status(remote_status)
    if final_status in {"done", "failed"}:
        ldb.update_publish_job(
            job_id,
            status=final_status,
            detail=detail,
            remote_job_id=str(remote_job_id) if remote_job_id else None,
            remote_filename=zip_filename,
            remote_status=remote_status,
            error=None if final_status == "done" else detail,
            finished=True,
        )
        return

    ldb.update_publish_job(
        job_id,
        status="running",
        detail=detail,
        remote_job_id=str(remote_job_id) if remote_job_id else None,
        remote_filename=zip_filename,
        remote_status=remote_status,
    )


def _publish_worker_loop() -> None:
    while True:
        try:
            job_row = ldb.claim_next_publish_job()
            if not job_row:
                PUBLISH_WORKER_WAKE_EVENT.wait(5)
                PUBLISH_WORKER_WAKE_EVENT.clear()
                continue
            try:
                _process_publish_job(job_row)
            except Exception as exc:
                job_id = int(job_row[0])
                ldb.update_publish_job(
                    job_id,
                    status="failed",
                    detail="Publish failed",
                    error=str(exc),
                    finished=True,
                )
                print(f"Publish job {job_id} failed: {exc}")
        except Exception as exc:
            print(f"Publish worker loop error: {exc}")
            time.sleep(2)


def _ensure_publish_worker_started() -> None:
    global PUBLISH_WORKER_STARTED
    with PUBLISH_WORKER_LOCK:
        if PUBLISH_WORKER_STARTED:
            return
        PUBLISH_WORKER_STARTED = True
    recovered = ldb.recover_incomplete_publish_jobs()
    if recovered:
        print(f"Recovered {recovered} unfinished local publish jobs")
    threading.Thread(target=_publish_worker_loop, daemon=True, name="lazyedit-publish-worker").start()


class CorsMixin:
    def write_error(self, status_code, **kwargs):
        error = kwargs.get("exc_info", (None, None, None))[1]
        if isinstance(error, SubtitleLanguageError):
            self.set_status(400)
            return self.finish({"error": str(error), "code": "unsupported_subtitle_language"})
        return super().write_error(status_code, **kwargs)

    def set_default_headers(self):
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS,PUT,DELETE")
        self.set_header("Access-Control-Allow-Headers", "content-type")

    def options(self, *args, **kwargs):
        self.set_status(204)
        self.finish()


class MediaHandler(tornado.web.StaticFileHandler):
    def set_default_headers(self):
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Methods", "GET,HEAD,OPTIONS")
        self.set_header("Access-Control-Allow-Headers", "content-type, range")

    def set_extra_headers(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext in {".json", ".srt", ".md", ".ass", ".vtt", ".txt"}:
            self.set_header("Cache-Control", "no-store")

    def options(self, *args, **kwargs):
        self.set_status(204)
        self.finish()


class FileUploaderHandler(CorsMixin, tornado.web.RequestHandler):
    def initialize(self, upload_folder):
        self.upload_folder = upload_folder

    @gen.coroutine
    def post(self):
        # Extract video file from the request
        video_files = self.request.files.get('video') or self.request.files.get('file')
        if not video_files:
            self.set_status(400)
            return self.write({"error": "video file missing"})
        video_file = video_files[0]
        original_fname = video_file['filename']
        requested_name = self.get_argument('filename', default=None) or original_fname
        safe_name = os.path.basename(requested_name) or original_fname
        print("Filename: ", safe_name)

        # Determine the basename (without extension) and create a subfolder
        base_name, _ = os.path.splitext(safe_name)
        output_folder = os.path.join(self.upload_folder, base_name)

        # Check if the folder already exists
        if os.path.exists(output_folder) and os.path.isdir(output_folder):
            # Get the folder creation time
            creation_time = os.path.getctime(output_folder)
            # Convert creation time to a readable format
            creation_time_formatted = datetime.fromtimestamp(creation_time).strftime('%Y-%m-%d_%H-%M-%S')
            # Define the new folder name with creation datetime appended
            new_folder_name = f"{output_folder}_{creation_time_formatted}"
            # Rename the existing folder
            # os.rename(output_folder, new_folder_name)
            copy_folder(output_folder, new_folder_name)
            print(f"Existing folder renamed to: {new_folder_name}")

        os.makedirs(output_folder, exist_ok=True)

        # Define the full path for the incoming video
        input_file = os.path.join(output_folder, safe_name)

        # Write the incoming video to the file system
        with open(input_file, 'wb') as f:
            f.write(video_file['body'])

        # Save a row in the database for the uploaded video
        title = self.get_argument("title", default=None) or base_name
        source = _normalize_video_source(self.get_argument("source", default=None)) or "upload"
        try:
            ldb.ensure_schema()
            video_id = ldb.add_video(input_file, title, source)
        except Exception as e:
            self.set_status(500)
            return self.write({
                "error": "failed to save video in database",
                "details": str(e),
            })

        proxy_path, poster_path = _ensure_preview_assets_for_upload(video_id, input_file)
        preview_media_url = media_url_for_path(proxy_path) if proxy_path and os.path.exists(proxy_path) else media_url_for_path(input_file)
        preview_image_url = media_url_for_path(poster_path) if poster_path and os.path.exists(poster_path) else None
        if not proxy_path or not poster_path:
            _enqueue_preview_proxy(video_id, input_file)

        # Respond with the path of the saved file
        self.write({
            'status': 'success',
            'message': f'File {safe_name} uploaded successfully.',
            'file_path': input_file,
            'media_url': media_url_for_path(input_file),
            'preview_media_url': preview_media_url,
            'preview_image_url': preview_image_url,
            'video_id': video_id,
        })


class ImageUploadHandler(CorsMixin, tornado.web.RequestHandler):
    def initialize(self, upload_folder):
        self.upload_folder = upload_folder

    def post(self):
        image_files = self.request.files.get("image") or self.request.files.get("file")
        if not image_files:
            self.set_status(400)
            return self.write({"error": "image file missing"})
        image_file = image_files[0]
        original_fname = image_file["filename"]
        requested_name = self.get_argument("filename", default=None) or original_fname
        safe_name = os.path.basename(requested_name) or original_fname
        base_name, ext = os.path.splitext(safe_name)
        if not ext:
            ext = ".png"
        output_folder = os.path.join(self.upload_folder, "image_inputs")
        os.makedirs(output_folder, exist_ok=True)
        output_path = os.path.join(output_folder, f"{base_name}{ext}")
        if os.path.exists(output_path):
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = os.path.join(output_folder, f"{base_name}_{timestamp}{ext}")

        with open(output_path, "wb") as f:
            f.write(image_file["body"])

        self.write({
            "status": "success",
            "message": f"Image {os.path.basename(output_path)} uploaded successfully.",
            "file_path": output_path,
            "media_url": media_url_for_path(output_path),
        })


class LogoUploadHandler(CorsMixin, tornado.web.RequestHandler):
    def initialize(self, upload_folder):
        self.upload_folder = upload_folder

    def post(self):
        image_files = self.request.files.get("image") or self.request.files.get("file")
        if not image_files:
            self.set_status(400)
            return self.write({"error": "image file missing"})
        image_file = image_files[0]
        original_fname = image_file["filename"]
        requested_name = self.get_argument("filename", default=None) or original_fname
        safe_name = os.path.basename(requested_name) or original_fname
        base_name, ext = os.path.splitext(safe_name)
        if not ext:
            ext = ".png"
        output_folder = os.path.join(self.upload_folder, "ui_assets", "logos")
        os.makedirs(output_folder, exist_ok=True)
        output_path = os.path.join(output_folder, f"{base_name}{ext}")
        if os.path.exists(output_path):
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = os.path.join(output_folder, f"{base_name}_{timestamp}{ext}")

        with open(output_path, "wb") as f:
            f.write(image_file["body"])

        self.write({
            "status": "success",
            "message": f"Logo {os.path.basename(output_path)} uploaded successfully.",
            "file_path": output_path,
            "media_url": media_url_for_path(output_path),
        })


class LanguagesHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self):
        self.write({"languages": list_languages()})

    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except (ValueError, TypeError):
            self.set_status(400)
            return self.write({"error": "Expected JSON with an ordered languages list"})
        if (not isinstance(data, dict) or set(data) != {"languages"}
                or not isinstance(data["languages"], list)):
            raise SubtitleLanguageError("Expected only an ordered languages list")
        codes = _sanitize_translation_languages(data["languages"])
        self.write({"codes": codes, "languages": [subtitle_language(code) for code in codes]})


class GrammarPaletteHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, lang):
        palette = load_grammar_palette(lang)
        if not palette:
            self.set_status(404)
            return self.write({"error": "palette not found"})
        self.write(palette)


class UISettingsHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, key):
        ldb.ensure_schema()
        if key not in {
            "translation_style",
            "translation_languages",
            "burn_layout",
            "subtitle_polish",
            "video_prompt",
            "video_prompt_history",
            "video_spec_history",
            "video_prompt_text_history",
            "video_prompt_result_history",
            "video_idea_history",
            "wan_prompt_history",
            "venice_a2e_settings",
            "venice_wan_settings",
            "publish_platforms",
            "publish_options",
            "logo_settings",
            "ai_model_settings",
        }:
            self.set_status(404)
            return self.write({"error": "unknown settings key"})
        saved = ldb.get_ui_preference(key)
        if key == "translation_style":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_TRANSLATION_STYLE})
            return self.write({"key": key, "value": _sanitize_translation_style(saved)})
        if key == "burn_layout":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_BURN_LAYOUT})
            return self.write({"key": key, "value": _sanitize_burn_layout(saved)})
        if key == "subtitle_polish":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_SUBTITLE_POLISH})
            return self.write({"key": key, "value": _sanitize_subtitle_polish(saved)})
        if key == "ai_model_settings":
            if not saved:
                return self.write({"key": key, "value": _load_ai_model_settings()})
            return self.write({"key": key, "value": _sanitize_ai_model_settings(saved)})
        if key == "logo_settings":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_LOGO_SETTINGS})
            return self.write({"key": key, "value": _sanitize_logo_settings(saved)})
        if key == "video_prompt":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_VIDEO_PROMPT_SPEC})
            return self.write({"key": key, "value": _sanitize_video_prompt_spec(saved)})
        if key == "video_prompt_history":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_VIDEO_PROMPT_HISTORY})
            return self.write({"key": key, "value": _sanitize_video_prompt_history(saved)})
        if key == "venice_a2e_settings":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_VENICE_A2E_SETTINGS})
            return self.write({"key": key, "value": _sanitize_venice_a2e_settings(saved)})
        if key == "venice_wan_settings":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_VENICE_WAN_SETTINGS})
            return self.write({"key": key, "value": _sanitize_venice_wan_settings(saved)})
        if key == "publish_platforms":
            if not saved:
                return self.write({"key": key, "value": DEFAULT_PUBLISH_PLATFORMS})
            return self.write({"key": key, "value": _sanitize_publish_platforms(saved)})
        if key == "publish_options":
            if not saved:
                return self.write({"key": key, "value": _load_publish_options_setting()})
            return self.write({"key": key, "value": _sanitize_publish_options(saved)})
        if key in {
            "video_spec_history",
            "video_prompt_text_history",
            "video_prompt_result_history",
            "video_idea_history",
            "wan_prompt_history",
        }:
            return self.write({"key": key, "value": _sanitize_history_list(saved)})
        if saved is None:
            return self.write({"key": key, "value": DEFAULT_TRANSLATION_LANGUAGES})
        return self.write({"key": key, "value": _sanitize_translation_languages(saved)})

    def post(self, key):
        ldb.ensure_schema()
        if key not in {
            "translation_style",
            "translation_languages",
            "burn_layout",
            "subtitle_polish",
            "video_prompt",
            "video_prompt_history",
            "video_spec_history",
            "video_prompt_text_history",
            "video_prompt_result_history",
            "video_idea_history",
            "wan_prompt_history",
            "venice_a2e_settings",
            "venice_wan_settings",
            "publish_platforms",
            "publish_options",
            "logo_settings",
            "ai_model_settings",
        }:
            self.set_status(404)
            return self.write({"error": "unknown settings key"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        if key == "translation_style":
            cleaned = _sanitize_translation_style(data)
        elif key == "burn_layout":
            cleaned = _sanitize_burn_layout(data)
        elif key == "subtitle_polish":
            cleaned = _sanitize_subtitle_polish(data)
        elif key == "ai_model_settings":
            cleaned = _sanitize_ai_model_settings(data)
            _apply_ai_model_settings_to_env(cleaned)
        elif key == "logo_settings":
            cleaned = _sanitize_logo_settings(data)
        elif key == "video_prompt":
            cleaned = _sanitize_video_prompt_spec(data)
        elif key == "video_prompt_history":
            cleaned = _sanitize_video_prompt_history(data)
        elif key == "venice_a2e_settings":
            cleaned = _sanitize_venice_a2e_settings(data)
        elif key == "venice_wan_settings":
            cleaned = _sanitize_venice_wan_settings(data)
        elif key == "publish_platforms":
            cleaned = _sanitize_publish_platforms(data)
        elif key == "publish_options":
            cleaned = _persistable_publish_options(_sanitize_publish_options(data))
            ldb.set_ui_preference("translation_languages", cleaned["translationLanguages"])
        elif key in {
            "video_spec_history",
            "video_prompt_text_history",
            "video_prompt_result_history",
            "video_idea_history",
            "wan_prompt_history",
        }:
            cleaned = _sanitize_history_list(data)
        else:
            if not isinstance(data, list):
                raise SubtitleLanguageError("Subtitle languages must be an ordered list")
            cleaned = _sanitize_translation_languages(data)
        ldb.set_ui_preference(key, cleaned)
        self.write({"key": key, "value": cleaned})


class VideosHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self):
        # Return recent videos from DB
        ldb.ensure_schema()
        _schedule_preview_backfill()
        _sync_venice_a2e_audio_replacements()
        with ldb.get_cursor() as cur:
            cur.execute(
                """
                SELECT id, file_path, title, created_at, source
                FROM (
                    SELECT DISTINCT ON (file_path)
                        id, file_path, title, created_at, source
                    FROM videos
                    ORDER BY file_path, created_at DESC, id DESC
                ) latest
                ORDER BY created_at DESC
                LIMIT 100
                """
            )
            rows = cur.fetchall()

        videos = [
            (
                lambda preview_info: {
                    "id": r[0],
                    "file_path": r[1],
                    "media_url": media_url_for_path(r[1]),
                    "preview_media_url": preview_info["preview_media_url"],
                    "preview_image_url": preview_info["preview_image_url"],
                    "needs_preview_proxy": preview_info["needs_preview_proxy"],
                    "has_preview_proxy": preview_info["has_preview_proxy"],
                    "has_preview_image": preview_info["has_preview_image"],
                    "title": r[2],
                    "created_at": r[3].isoformat() if r[3] else None,
                    "source": r[4],
                }
            )(_preview_info_for_video(r[0], r[1], auto_enqueue=True))
            for r in rows
        ]
        self.write({"videos": videos})

    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid json"})
        file_path = data.get("file_path")
        title = data.get("title")
        source = _normalize_video_source(data.get("source"))
        if not file_path:
            self.set_status(400)
            return self.write({"error": "file_path required"})
        ldb.ensure_schema()
        vid = ldb.add_video(file_path, title, source)
        proxy_path, poster_path = _ensure_preview_assets_for_upload(vid, file_path)
        if not proxy_path or not poster_path:
            _enqueue_preview_proxy(vid, file_path)
        self.write({
            "id": vid,
            "media_url": media_url_for_path(file_path),
            "preview_media_url": media_url_for_path(proxy_path) if proxy_path and os.path.exists(proxy_path) else media_url_for_path(file_path),
            "preview_image_url": media_url_for_path(poster_path) if poster_path and os.path.exists(poster_path) else None,
        })


class VideoDetailHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        with ldb.get_cursor() as cur:
            cur.execute(
                "SELECT id, file_path, title, created_at, source FROM videos WHERE id = %s",
                (video_id_i,),
            )
            row = cur.fetchone()
        if not row:
            self.set_status(404)
            return self.write({"error": "not found"})
        preview_info = _preview_info_for_video(row[0], row[1], auto_enqueue=True)
        self.write({
            "id": row[0],
            "file_path": row[1],
            "media_url": media_url_for_path(row[1]),
            "preview_media_url": preview_info["preview_media_url"],
            "preview_image_url": preview_info["preview_image_url"],
            "needs_preview_proxy": preview_info["needs_preview_proxy"],
            "has_preview_proxy": preview_info["has_preview_proxy"],
            "has_preview_image": preview_info["has_preview_image"],
            "title": row[2],
            "created_at": row[3].isoformat() if row[3] else None,
            "source": row[4],
        })

    def delete(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        row = ldb.get_video_by_id(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "not found"})
        _, file_path, _, _, _ = row
        deleted_count = ldb.delete_videos_by_file_path(file_path)
        self.write({"deleted": deleted_count, "file_path": file_path})


class VideoProxyHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}

            input_path = row[0]
            input_path, error = _ensure_local_video_path(video_id_i, input_path)
            if not input_path:
                return 404, {"error": error or "video file missing"}
            if not _should_create_preview_proxy(input_path):
                poster_path = None
                try:
                    poster_path = _create_preview_poster(video_id_i, input_path)
                except Exception as exc:
                    print(f"Preview poster creation failed for video {video_id_i}: {exc}")
                    _enqueue_preview_proxy(video_id_i, input_path, needs_proxy=False)
                return 200, {
                    "video_id": video_id_i,
                    "file_path": input_path,
                    "media_url": media_url_for_path(input_path),
                    "preview_image_url": media_url_for_path(poster_path) if poster_path and os.path.exists(poster_path) else None,
                    "needs_preview_proxy": False,
                    "has_preview_proxy": False,
                    "has_preview_image": bool(poster_path and os.path.exists(poster_path)),
                    "skipped": True,
                }

            proxies_dir = os.path.join(UPLOAD_FOLDER, "proxy_previews")
            os.makedirs(proxies_dir, exist_ok=True)
            output_path = os.path.join(proxies_dir, f"video_{video_id_i}_proxy.mp4")

            try:
                if os.path.exists(output_path) and os.path.getmtime(output_path) >= os.path.getmtime(input_path):
                    poster_path = _preview_poster_path(video_id_i)
                    return 200, {
                        "video_id": video_id_i,
                        "file_path": output_path,
                        "media_url": media_url_for_path(output_path),
                        "preview_image_url": media_url_for_path(poster_path) if os.path.exists(poster_path) else None,
                        "needs_preview_proxy": False,
                        "has_preview_proxy": True,
                        "has_preview_image": os.path.exists(poster_path),
                    }
            except Exception:
                # If mtime checks fail, just regenerate.
                pass

            try:
                proxy_result = _create_preview_proxy(video_id_i, input_path)
                poster_path = _create_preview_poster(video_id_i, proxy_result or input_path)
            except subprocess.CalledProcessError as exc:
                err = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else str(exc)
                return 500, {"error": "proxy transcode failed", "details": err}
            except Exception as exc:
                return 500, {"error": "proxy transcode failed", "details": str(exc)}

            return 200, {
                "video_id": video_id_i,
                "file_path": output_path,
                "media_url": media_url_for_path(output_path),
                "preview_image_url": media_url_for_path(poster_path) if poster_path and os.path.exists(poster_path) else None,
                "needs_preview_proxy": False,
                "has_preview_proxy": True,
                "has_preview_image": bool(poster_path and os.path.exists(poster_path)),
            }

        status, payload = await run_blocking(_run)
        if status >= 400:
            self.set_status(status)
        self.write(payload)


def _run_transcription_video(video_id_i: int) -> tuple[int, dict]:
    ldb.ensure_schema()
    with ldb.get_cursor() as cur:
        cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
        row = cur.fetchone()
    if not row:
        return 404, {"error": "video not found"}
    file_path = row[0]
    file_path, error = _ensure_local_video_path(video_id_i, file_path)
    if not file_path:
        return 404, {"error": error or "video file missing"}

    input_file = preprocess_if_needed(file_path)
    base_name, extension = os.path.splitext(os.path.basename(input_file))
    output_folder = os.path.dirname(input_file)
    output_json_mixed = f"{output_folder}/{base_name}_mixed.json"
    output_srt_mixed = f"{output_folder}/{base_name}_mixed.srt"
    output_md_mixed = f"{output_folder}/{base_name}_mixed.md"

    if not has_audio_stream(input_file):
        message = "No audio stream detected in video."
        write_empty_transcription_files(output_json_mixed, output_srt_mixed, output_md_mixed, message)
        transcription_id = ldb.add_transcription(
            video_id_i,
            "mixed",
            "no_audio",
            output_json_mixed,
            output_srt_mixed,
            output_md_mixed,
            message,
        )
        _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
        primary_lang, language_summary = _summarize_transcription_languages(output_json_mixed)
        return 200, {
            "id": transcription_id,
            "video_id": video_id_i,
            "status": "no_audio",
            "error": message,
            "output_json_path": output_json_mixed,
            "output_srt_path": output_srt_mixed,
            "output_md_path": output_md_mixed,
            "json_url": media_url_for_path(output_json_mixed),
            "srt_url": media_url_for_path(output_srt_mixed),
            "md_url": media_url_for_path(output_md_mixed),
            "preview_text": build_transcription_preview(output_md_mixed, output_srt_mixed),
            "primary_language": primary_lang,
            "language_summary": language_summary,
        }

    for path in (output_json_mixed, output_srt_mixed, output_md_mixed):
        if os.path.exists(path):
            os.remove(path)

    try:
        autocut_processor = AutocutProcessor(input_file, output_folder, base_name, extension)
        autocut_processor.run_autocut("mixed", _resolve_autocut_gpu_id())

        if not os.path.exists(output_json_mixed) or not os.path.exists(output_srt_mixed):
            message = "Transcription completed but output files were not found."
            transcription_id = ldb.add_transcription(
                video_id_i,
                "mixed",
                "failed",
                None,
                None,
                None,
                message,
            )
            return 500, {"error": message, "id": transcription_id}

        write_markdown_from_srt(output_srt_mixed, output_md_mixed)
        transcription_id = ldb.add_transcription(
            video_id_i,
            "mixed",
            "completed",
            output_json_mixed,
            output_srt_mixed,
            output_md_mixed,
            None,
        )
        _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
        primary_lang, language_summary = _summarize_transcription_languages(output_json_mixed)
        return 200, {
            "id": transcription_id,
            "video_id": video_id_i,
            "status": "completed",
            "output_json_path": output_json_mixed,
            "output_srt_path": output_srt_mixed,
            "output_md_path": output_md_mixed,
            "json_url": media_url_for_path(output_json_mixed),
            "srt_url": media_url_for_path(output_srt_mixed),
            "md_url": media_url_for_path(output_md_mixed),
            "preview_text": build_transcription_preview(output_md_mixed, output_srt_mixed),
            "primary_language": primary_lang,
            "language_summary": language_summary,
        }
    except Exception as e:
        transcription_id = ldb.add_transcription(
            video_id_i,
            "mixed",
            "failed",
            None,
            None,
            None,
            str(e),
        )
        return 500, {"error": "transcription failed", "details": str(e), "id": transcription_id}


class VideoTranscribeHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        def _run():
            return _run_transcription_video(video_id_i)

        status, payload = await run_blocking(_run)
        if status >= 400:
            self.set_status(status)
        self.write(payload)


class VideoTranscriptionHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        row = ldb.get_latest_transcription(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "transcription not found"})
        (
            transcription_id,
            language_code,
            status,
            output_json_path,
            output_srt_path,
            output_md_path,
            error,
            created_at,
        ) = row
        primary_lang, language_summary = _summarize_transcription_languages(output_json_path)
        self.write({
            "id": transcription_id,
            "video_id": video_id_i,
            "language_code": language_code,
            "status": status,
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_md_path": output_md_path,
            "json_url": media_url_for_path(output_json_path),
            "srt_url": media_url_for_path(output_srt_path),
            "md_url": media_url_for_path(output_md_path),
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
            "preview_text": build_transcription_preview(output_md_path, output_srt_path),
            "primary_language": primary_lang,
            "language_summary": language_summary,
        })

    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        index_raw = data.get("index")
        text_raw = data.get("text")
        if index_raw is None or text_raw is None:
            self.set_status(400)
            return self.write({"error": "index and text required"})
        try:
            index = int(index_raw)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid index"})
        ldb.ensure_schema()
        row = ldb.get_latest_transcription(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "transcription not found"})
        (
            _transcription_id,
            _language_code,
            _status,
            output_json_path,
            output_srt_path,
            output_md_path,
            _error,
            _created_at,
        ) = row
        payload, items, container_key = _load_subtitle_payload(output_json_path)
        if index < 0 or index >= len(items):
            self.set_status(400)
            return self.write({"error": "index out of range"})
        item = items[index]
        item["text"] = str(text_raw)
        _write_subtitle_payload(output_json_path, payload, items, container_key)
        if output_srt_path:
            _write_srt_from_items(items, output_srt_path, text_key="text")
        if output_md_path and output_srt_path:
            write_markdown_from_srt(output_srt_path, output_md_path)
        self.write({"status": "ok", "index": index, "text": item.get("text", "")})


def _load_correction_sources(video_id: int, publication_session_id: int | None = None) -> tuple[int, str, str, str, str]:
    row = _get_video_row(video_id)
    if not row:
        raise FileNotFoundError("video not found")
    _, file_path, _, _ = row
    file_path, error = _ensure_local_video_path(video_id, file_path)
    if not file_path:
        raise FileNotFoundError(error or "video file missing")
    input_file = preprocess_if_needed(file_path)
    base_name, _ = os.path.splitext(os.path.basename(input_file))
    output_folder = os.path.dirname(input_file)
    return video_id, file_path, input_file, base_name, output_folder


def _get_latest_global_transcription(video_id: int, language_code: str | None = None) -> tuple | None:
    filters = ["video_id = %s", "publication_session_id IS NULL"]
    values: list[object] = [video_id]
    if language_code is not None:
        filters.append("language_code = %s")
        values.append(language_code)
    with ldb.get_cursor() as cur:
        cur.execute(
            f"""
            SELECT id, language_code, status, output_json_path, output_srt_path, output_md_path, error, created_at
            FROM transcriptions
            WHERE {" AND ".join(filters)}
            ORDER BY id DESC
            LIMIT 1
            """,
            tuple(values),
        )
        return cur.fetchone()


def _ensure_global_polished_subtitles(video_id: int, output_folder: str, base_name: str) -> dict | None:
    output_json_path, output_srt_path, output_md_path = _transcription_variant_paths(
        output_folder,
        base_name,
        "polished",
        create=True,
    )
    if os.path.exists(output_json_path) and os.path.exists(output_srt_path):
        if not os.path.exists(output_md_path):
            write_markdown_from_srt(output_srt_path, output_md_path)
        if not _get_latest_global_transcription(video_id, "polished"):
            payload, items, _container_key = _load_subtitle_payload(output_json_path)
            ldb.add_transcription(
                video_id,
                "polished",
                "completed" if items else "empty",
                output_json_path,
                output_srt_path,
                output_md_path if os.path.exists(output_md_path) else None,
                None if items else "No subtitles found to polish.",
            )
        return {
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_md_path": output_md_path if os.path.exists(output_md_path) else None,
        }

    source_json = None
    source_srt = None
    legacy_row = ldb.get_latest_transcription(video_id, language_code="polished")
    if legacy_row and legacy_row[3] and os.path.exists(legacy_row[3]):
        source_json = legacy_row[3]
        source_srt = legacy_row[4]
    if not source_json:
        source_json, source_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=None,
        )
    if not source_json or not os.path.exists(source_json):
        return None

    payload, items, container_key = _load_subtitle_payload(source_json)
    payload_to_write = dict(payload) if isinstance(payload, dict) else payload
    _write_subtitle_payload(output_json_path, payload_to_write, items, container_key)
    _write_srt_from_items(items, output_srt_path, text_key="text")
    write_markdown_from_srt(output_srt_path, output_md_path)
    ldb.add_transcription(
        video_id,
        "polished",
        "completed" if items else "empty",
        output_json_path,
        output_srt_path,
        output_md_path,
        None if items else "No subtitles found to polish.",
    )
    return {
        "output_json_path": output_json_path,
        "output_srt_path": output_srt_path,
        "output_md_path": output_md_path,
        "source_json_path": source_json,
        "source_srt_path": source_srt,
    }


def _normalize_subtitle_source_variant(value: object | None) -> str:
    source = str(value or "").strip().lower().replace("-", "_")
    if source in {"original", "raw", "mixed"}:
        return "original"
    return "polished"


def _subtitle_variant_payload(
    video_id: int,
    variant: str,
    publication_session_id: int | None = None,
    *,
    ensure_transcription: bool = False,
) -> dict | None:
    _video_id, _file_path, _input_file, base_name, output_folder = _load_correction_sources(
        video_id,
        publication_session_id,
    )
    if ensure_transcription:
        raw_json, raw_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=publication_session_id,
        )
        if not (raw_json and raw_srt and os.path.exists(raw_json) and os.path.exists(raw_srt)):
            transcribe_status, transcribe_payload = _run_transcription_video(video_id)
            if transcribe_status >= 400:
                raise RuntimeError(transcribe_payload.get("error") or "transcription failed")
            raw_json, raw_srt = find_latest_transcription_outputs(
                output_folder,
                base_name,
                use_polished=False,
                publication_session_id=publication_session_id,
            )
            if not (raw_json and raw_srt and os.path.exists(raw_json) and os.path.exists(raw_srt)):
                raise RuntimeError("transcription generated no subtitle files")
    if variant == "polished":
        _ensure_global_polished_subtitles(video_id, output_folder, base_name)
        json_path, srt_path = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=True,
            publication_session_id=None,
        )
        raw_json, raw_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=None,
        )
        if json_path == raw_json and srt_path == raw_srt:
            return None
    else:
        json_path, srt_path = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=None,
        )
    if not json_path or not os.path.exists(json_path):
        return None
    _payload, items, _container_key = _load_subtitle_payload(json_path)
    md_path = os.path.splitext(json_path)[0] + ".md"
    return {
        "json_path": json_path,
        "srt_path": srt_path if srt_path and os.path.exists(srt_path) else None,
        "md_path": md_path if os.path.exists(md_path) else None,
        "items": items,
        "text": _items_to_srt_text(items),
        "preview_text": build_srt_preview_with_timestamps(srt_path),
    }


def _subtitle_correction_payload(video_id: int, publication_session_id: int | None = None) -> dict:
    original = _subtitle_variant_payload(
        video_id,
        "original",
        publication_session_id,
        ensure_transcription=True,
    )
    polished = _subtitle_variant_payload(
        video_id,
        "polished",
        publication_session_id,
        ensure_transcription=True,
    )
    return {
        "video_id": video_id,
        "publication_session_id": publication_session_id,
        "original": original,
        "polished": polished,
    }


def _save_subtitle_variant_text(
    video_id: int,
    variant: str,
    edit_text: str,
    publication_session_id: int | None = None,
    replace_timing: bool = False,
) -> dict:
    publication_session_id = None
    _video_id, _file_path, _input_file, base_name, output_folder = _load_correction_sources(
        video_id,
        publication_session_id,
    )
    source_json, _source_srt = find_latest_transcription_outputs(
        output_folder,
        base_name,
        use_polished=(variant == "polished"),
        publication_session_id=publication_session_id,
    )
    if variant == "polished":
        raw_json, _raw_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=publication_session_id,
        )
        if not source_json or source_json == raw_json:
            source_json = raw_json
    if not source_json or not os.path.exists(source_json):
        raise FileNotFoundError("transcription missing; run Transcribe first")
    payload, source_items, container_key = _load_subtitle_payload(source_json)
    edited_items = _parse_srt_edit_text(edit_text)
    if not edited_items:
        raise ValueError("subtitle text did not contain valid SRT blocks")
    if replace_timing:
        duration = get_video_length(_input_file)
        items = _validated_resegmented_subtitle_items(
            source_items,
            edited_items,
            max_end_seconds=duration if duration and duration > 0 else None,
            enforce_original_span=False,
        )
        if not items:
            raise ValueError("replacement subtitle timing is invalid or outside the video duration")
    else:
        items = _merge_edited_subtitle_items(source_items, edited_items)

    output_json_path, output_srt_path, output_md_path = _transcription_variant_paths(
        output_folder,
        base_name,
        "polished" if variant == "polished" else "mixed",
        publication_session_id,
        create=True,
    )
    if source_json != output_json_path and payload is None:
        payload_to_write = None
    elif source_json != output_json_path and isinstance(payload, dict):
        payload_to_write = dict(payload)
    else:
        payload_to_write = payload
    _write_subtitle_payload(output_json_path, payload_to_write, items, container_key)
    _write_srt_from_items(items, output_srt_path, text_key="text")
    write_markdown_from_srt(output_srt_path, output_md_path)
    transcription_id = ldb.add_transcription(
        video_id,
        "polished" if variant == "polished" else "mixed",
        "completed",
        output_json_path,
        output_srt_path,
        output_md_path,
        None,
        publication_session_id=publication_session_id,
    )
    return {
        "id": transcription_id,
        "output_json_path": output_json_path,
        "output_srt_path": output_srt_path,
        "output_md_path": output_md_path,
        "json_url": media_url_for_path(output_json_path),
        "srt_url": media_url_for_path(output_srt_path),
        "md_url": media_url_for_path(output_md_path),
    }


class VideoSubtitleCorrectionHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
            payload = _subtitle_correction_payload(video_id_i, None)
        except FileNotFoundError as exc:
            self.set_status(404)
            return self.write({"error": str(exc)})
        except RuntimeError as exc:
            self.set_status(500)
            return self.write({"error": str(exc)})
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        except Exception as exc:
            self.set_status(500)
            return self.write({"error": str(exc)})
        self.write(payload)

    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        try:
            # Ensure subtitles exist so correction works even if user hasn't run any pipeline stage yet.
            _subtitle_correction_payload(video_id_i, None)
            action = str(data.get("action") or "").strip().lower()
            replace_timing = _parse_bool(data.get("replace_timing"), default=False)
            if action in {"save_original", "save-original", "original"}:
                _save_subtitle_variant_text(
                    video_id_i,
                    "original",
                    str(data.get("text") or ""),
                    None,
                    replace_timing=replace_timing,
                )
            elif action in {"save_polished", "save-polished", "polished", "save"}:
                _save_subtitle_variant_text(
                    video_id_i,
                    "polished",
                    str(data.get("text") or ""),
                    None,
                    replace_timing=replace_timing,
                )
            elif action in {"ai", "ai_correct", "ai-correct", "correct"}:
                notes = data.get("prompt") or data.get("notes") or data.get("message") or ""
                use_cache = _parse_bool(data.get("use_cache"), default=True)
                source_variant = _normalize_subtitle_source_variant(
                    data.get("sourceVariant")
                    or data.get("source_variant")
                    or data.get("source")
                )
                status, payload = await run_blocking(
                    lambda: _polish_subtitles_for_video(
                        video_id_i,
                        str(notes),
                        use_cache,
                        None,
                        source_variant,
                    )
                )
                if status >= 400:
                    self.set_status(status)
                    return self.write(payload)
            else:
                self.set_status(400)
                return self.write({"error": "unsupported correction action"})
            self.write(_subtitle_correction_payload(video_id_i, None))
        except FileNotFoundError as exc:
            self.set_status(404)
            self.write({"error": str(exc)})
        except RuntimeError as exc:
            self.set_status(500)
            self.write({"error": str(exc)})
        except ValueError as exc:
            self.set_status(400)
            self.write({"error": str(exc)})
        except Exception as exc:
            self.set_status(500)
            self.write({"error": str(exc)})


class VideoSubtitleImportHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid json"})

        subtitle_text = str(data.get("text") or "")
        language_code = str(data.get("languageCode") or data.get("language_code") or "mixed")
        set_polished = _parse_bool(
            data.get("setPolished") if "setPolished" in data else data.get("set_polished"),
            default=True,
        )
        try:
            _video_id, _file_path, input_file, base_name, output_folder = _load_correction_sources(
                video_id_i,
                None,
            )
            parsed_items = _parse_srt_edit_text(subtitle_text)
            duration = get_video_length(input_file)
            items = _validated_imported_subtitle_items(
                parsed_items,
                language_code=language_code,
                max_end_seconds=duration if duration and duration > 0 else None,
            )
            if not items:
                raise ValueError("subtitle file has invalid, empty, overlapping, or out-of-range cues")

            variants = [("mixed", "mixed")]
            if set_polished:
                variants.append(("polished", "polished"))
            imported = []
            for language_variant, path_variant in variants:
                output_json_path, output_srt_path, output_md_path = _transcription_variant_paths(
                    output_folder,
                    base_name,
                    path_variant,
                    create=True,
                )
                _write_subtitle_payload(output_json_path, None, items, None)
                _write_srt_from_items(items, output_srt_path, text_key="text")
                write_markdown_from_srt(output_srt_path, output_md_path)
                transcription_id = ldb.add_transcription(
                    video_id_i,
                    language_variant,
                    "completed",
                    output_json_path,
                    output_srt_path,
                    output_md_path,
                    None,
                )
                imported.append(
                    {
                        "id": transcription_id,
                        "variant": language_variant,
                        "output_json_path": output_json_path,
                        "output_srt_path": output_srt_path,
                        "output_md_path": output_md_path,
                    }
                )
            self.write(
                {
                    "video_id": video_id_i,
                    "status": "completed",
                    "cue_count": len(items),
                    "language_code": _normalize_transcription_language(language_code) or "mixed",
                    "set_polished": set_polished,
                    "skipped_whisper": True,
                    "imported": imported,
                }
            )
        except FileNotFoundError as exc:
            self.set_status(404)
            self.write({"error": str(exc)})
        except ValueError as exc:
            self.set_status(400)
            self.write({"error": str(exc)})
        except Exception as exc:
            self.set_status(500)
            self.write({"error": str(exc)})


class VideoPublicationSessionsHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        if not _get_video_row(video_id_i):
            self.set_status(404)
            return self.write({"error": "video not found"})
        rows = ldb.list_publication_sessions(video_id_i)
        self.write({"sessions": [_serialize_publication_session_row(row) for row in rows]})

    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        if not _get_video_row(video_id_i):
            self.set_status(404)
            return self.write({"error": "video not found"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        options = _sanitize_publish_options(data.get("config") if isinstance(data.get("config"), dict) else data)
        title = data.get("title")
        if title is not None and not isinstance(title, str):
            title = str(title)
        session_id = ldb.add_publication_session(
            video_id_i,
            title or f"Publication {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            mode=str(data.get("mode") or "new"),
            config=options,
        )
        self.write({"session": _serialize_publication_session_row(ldb.get_publication_session(session_id))})


class VideoPublicationSessionHandler(CorsMixin, tornado.web.RequestHandler):
    def delete(self, video_id, session_id):
        try:
            video_id_i = int(video_id)
            session_id_i = int(session_id)
            _validate_publication_session(video_id_i, session_id_i)
        except Exception:
            self.set_status(404)
            return self.write({"error": "publication session not found"})
        row = _get_video_row(video_id_i)
        if row:
            _, file_path, _, _ = row
            session_dir = _publication_session_dir(os.path.dirname(file_path), session_id_i)
            if os.path.exists(session_dir):
                shutil.rmtree(session_dir, ignore_errors=True)
        deleted = ldb.delete_publication_session(session_id_i)
        self.write({"deleted": deleted, "publication_session_id": session_id_i})


def _polish_subtitles_for_video(
    video_id_i: int,
    notes: str,
    use_cache: bool = True,
    publication_session_id: int | None = None,
    source_variant: str = "polished",
) -> tuple[int, dict]:
    ldb.ensure_schema()
    with ldb.get_cursor() as cur:
        cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
        row = cur.fetchone()
    if not row:
        return 404, {"error": "video not found"}
    file_path = row[0]
    file_path, error = _ensure_local_video_path(video_id_i, file_path)
    if not file_path:
        return 404, {"error": error or "video file missing"}

    input_file = preprocess_if_needed(file_path)
    base_name, _ = os.path.splitext(os.path.basename(input_file))
    output_folder = os.path.dirname(input_file)
    source_variant = _normalize_subtitle_source_variant(source_variant)
    if source_variant == "polished":
        _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
    input_json, input_srt = find_latest_transcription_outputs(
        output_folder,
        base_name,
        use_polished=(source_variant == "polished"),
        publication_session_id=None,
    )
    if source_variant == "polished":
        raw_json, raw_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=False,
            publication_session_id=None,
        )
        if input_json == raw_json and input_srt == raw_srt:
            input_json, input_srt = raw_json, raw_srt
    if not input_json or not os.path.exists(input_json):
        return 400, {"error": "transcription missing; run Transcribe first"}

    output_json_path, output_srt_path, output_md_path = _transcription_variant_paths(
        output_folder,
        base_name,
        "polished",
        None,
        create=True,
    )
    try:
        video_length_seconds = float(get_video_length(input_file))
    except Exception:
        video_length_seconds = None

    payload, items, container_key = _load_subtitle_payload(input_json)
    if not items:
        payload_to_write = dict(payload) if isinstance(payload, dict) else payload
        _write_subtitle_payload(output_json_path, payload_to_write, items, container_key)
        _write_srt_from_items(items, output_srt_path, text_key="text")
        write_markdown_from_srt(output_srt_path, output_md_path)
        transcription_id = ldb.add_transcription(
            video_id_i,
            "polished",
            "empty",
            output_json_path,
            output_srt_path,
            output_md_path,
            "No subtitles found to polish.",
        )
        primary_lang, language_summary = _summarize_transcription_languages(output_json_path)
        return 200, {
            "id": transcription_id,
            "video_id": video_id_i,
            "publication_session_id": None,
            "language_code": "polished",
            "status": "empty",
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_md_path": output_md_path,
            "json_url": media_url_for_path(output_json_path),
            "srt_url": media_url_for_path(output_srt_path),
            "md_url": media_url_for_path(output_md_path),
            "preview_text": build_transcription_preview(output_md_path, output_srt_path),
            "primary_language": primary_lang,
            "language_summary": language_summary,
            "source_variant": source_variant,
            "error": "No subtitles found to polish.",
        }

    caption_text = ""
    caption_row = ldb.get_latest_frame_caption(video_id_i)
    if caption_row:
        _, caption_status, _, caption_srt_path, caption_md_path, _, _ = caption_row
        if caption_status != "failed":
            caption_text = _read_text_file(caption_md_path) or _read_text_file(caption_srt_path)

    prompt_template, schema_payload = _load_subtitle_polish_templates()
    prompt_text = prompt_template.get("user", "")
    system_text = prompt_template.get("system", "You are an expert subtitle editor.")
    subtitle_items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        end = item.get("end")
        if not start or not end:
            continue
        subtitle_items.append({
            "start": start,
            "end": end,
            "text": "" if item.get("text") is None else str(item.get("text")),
        })
    subtitles_json = json.dumps(subtitle_items, ensure_ascii=False, indent=2)
    prompt_text = (
        prompt_text.replace("{{CUSTOM_MESSAGE}}", notes or "")
        .replace("{{CAPTIONS}}", caption_text)
        .replace("{{SUBTITLES_JSON}}", subtitles_json)
    )
    if video_length_seconds:
        prompt_text = (
            f"{prompt_text}\n\n"
            f"Video duration: {format_timestamp(video_length_seconds)}."
        )
    if notes.strip():
        prompt_text = (
            f"{prompt_text}\n\n"
            "Background descriptions of actions, places or a story are not spoken dialogue. "
            "Only if the notes explicitly identify verified spoken lines that the ASR missed, "
            "recover them by splitting "
            "or adding subtitle items with valid timestamps inside the video duration. "
            "Otherwise keep the same number of subtitle items and preserve timestamps exactly."
        )
    else:
        prompt_text = (
            f"{prompt_text}\n\n"
            "Final requirement: return the same number of subtitle items in the same order. "
            "Preserve every original start and end timestamp exactly. Only change the text field."
        )
    prompt_text += (
        "\nIf the user identifies an ASR cue as hallucinated noise, silence or unspoken "
        "background context, keep that cue's timestamps and set text to an empty string. "
        "Never replace it with a description of what is visible."
    )

    status = "completed"
    error_message = None
    correction_model = None
    try:
        response, correction_model = _request_subtitle_correction(
            prompt_text,
            schema_payload,
            system_text,
            use_cache,
        )
        polished_items = response.get("items") if isinstance(response, dict) else None
        if not isinstance(polished_items, list):
            raise RuntimeError("subtitle polish response missing items")

        items, merge_mode = _merge_subtitle_polish_items(
            items,
            polished_items,
            allow_resegment=bool(notes.strip()),
            max_end_seconds=video_length_seconds,
        )
        if merge_mode == "resegmented":
            print(f"Subtitle polish accepted re-segmented output for video {video_id_i}.")

        payload_to_write = dict(payload) if isinstance(payload, dict) else payload
        _write_subtitle_payload(output_json_path, payload_to_write, items, container_key)
        _write_srt_from_items(items, output_srt_path, text_key="text")
        write_markdown_from_srt(output_srt_path, output_md_path)
    except Exception as exc:
        status = "failed"
        error_message = str(exc)
        print(f"Subtitle polish failed: {error_message}")
        traceback.print_exc()

    transcription_id = ldb.add_transcription(
        video_id_i,
        "polished",
        status,
        output_json_path if status == "completed" else None,
        output_srt_path if status == "completed" else None,
        output_md_path if status == "completed" else None,
        error_message,
    )
    if status != "completed":
        return 500, {"error": "subtitle polish failed", "details": error_message, "id": transcription_id}

    primary_lang, language_summary = _summarize_transcription_languages(output_json_path)
    return 200, {
        "id": transcription_id,
        "video_id": video_id_i,
        "publication_session_id": None,
        "language_code": "polished",
        "status": status,
        "output_json_path": output_json_path,
        "output_srt_path": output_srt_path,
        "output_md_path": output_md_path,
        "json_url": media_url_for_path(output_json_path),
        "srt_url": media_url_for_path(output_srt_path),
        "md_url": media_url_for_path(output_md_path),
        "preview_text": build_transcription_preview(output_md_path, output_srt_path),
        "primary_language": primary_lang,
        "language_summary": language_summary,
        "model": correction_model,
        "source_variant": source_variant,
        "error": error_message,
    }


class VideoSubtitlePolishHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        session_id = _parse_int_value(
            self.get_argument("publicationSessionId", default=None)
            or self.get_argument("session_id", default=None)
        )
        ldb.ensure_schema()
        try:
            if session_id:
                _validate_publication_session(video_id_i, session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        row = _get_latest_global_transcription(video_id_i, "polished")
        if not row:
            self.set_status(404)
            return self.write({"error": "polished subtitles not found"})
        (
            transcription_id,
            language_code,
            status,
            output_json_path,
            output_srt_path,
            output_md_path,
            error,
            created_at,
        ) = row
        primary_lang, language_summary = _summarize_transcription_languages(output_json_path)
        self.write({
            "id": transcription_id,
            "video_id": video_id_i,
            "language_code": language_code,
            "status": status,
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_md_path": output_md_path,
            "json_url": media_url_for_path(output_json_path),
            "srt_url": media_url_for_path(output_srt_path),
            "md_url": media_url_for_path(output_md_path),
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
            "preview_text": build_transcription_preview(output_md_path, output_srt_path),
            "primary_language": primary_lang,
            "language_summary": language_summary,
        })

    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        use_cache = _parse_bool(data.get("use_cache", None), default=True)
        notes_raw = data.get("notes") or data.get("custom_notes") or data.get("message")
        if notes_raw is None:
            notes_raw = _load_subtitle_polish_setting().get("notes", "")
        notes = _sanitize_subtitle_polish({"notes": notes_raw}).get("notes", "")
        source_variant = _normalize_subtitle_source_variant(
            data.get("sourceVariant")
            or data.get("source_variant")
            or data.get("source")
        )
        session_id = _parse_int_value(data.get("publicationSessionId") or data.get("session_id"))
        try:
            if session_id:
                _validate_publication_session(video_id_i, session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        status, payload = await run_blocking(
            lambda: _polish_subtitles_for_video(video_id_i, notes, use_cache, session_id, source_variant)
        )
        if status >= 400:
            self.set_status(status)
        return self.write(payload)

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}
            file_path = row[0]
            file_path, error = _ensure_local_video_path(video_id_i, file_path)
            if not file_path:
                return 404, {"error": error or "video file missing"}

            input_file = preprocess_if_needed(file_path)
            base_name, _ = os.path.splitext(os.path.basename(input_file))
            output_folder = os.path.dirname(input_file)
            input_json, input_srt = find_latest_transcription_outputs(output_folder, base_name)
            if not input_json or not os.path.exists(input_json):
                return 400, {"error": "transcription missing; run Transcribe first"}

            payload, items, container_key = _load_subtitle_payload(input_json)
            if not items:
                input_md = os.path.join(output_folder, f"{base_name}_mixed.md")
                output_md_path = input_md if os.path.exists(input_md) else None
                transcription_id = ldb.add_transcription(
                    video_id_i,
                    "polished",
                    "empty",
                    input_json,
                    input_srt if input_srt and os.path.exists(input_srt) else None,
                    output_md_path,
                    "No subtitles found to polish.",
                )
                primary_lang, language_summary = _summarize_transcription_languages(input_json)
                return 200, {
                    "id": transcription_id,
                    "video_id": video_id_i,
                    "language_code": "polished",
                    "status": "empty",
                    "output_json_path": input_json,
                    "output_srt_path": input_srt,
                    "output_md_path": output_md_path,
                    "json_url": media_url_for_path(input_json),
                    "srt_url": media_url_for_path(input_srt),
                    "md_url": media_url_for_path(output_md_path),
                    "preview_text": build_transcription_preview(output_md_path, input_srt),
                    "primary_language": primary_lang,
                    "language_summary": language_summary,
                    "error": "No subtitles found to polish.",
                }

            caption_text = ""
            caption_row = ldb.get_latest_frame_caption(video_id_i)
            if caption_row:
                _, caption_status, _, caption_srt_path, caption_md_path, _, _ = caption_row
                if caption_status != "failed":
                    caption_text = _read_text_file(caption_md_path) or _read_text_file(caption_srt_path)

            prompt_template, schema_payload = _load_subtitle_polish_templates()
            prompt_text = prompt_template.get("user", "")
            system_text = prompt_template.get("system", "You are an expert subtitle editor.")
            subtitle_items = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                start = item.get("start")
                end = item.get("end")
                if not start or not end:
                    continue
                subtitle_items.append({
                    "start": start,
                    "end": end,
                    "text": "" if item.get("text") is None else str(item.get("text")),
                })
            subtitles_json = json.dumps(subtitle_items, ensure_ascii=False, indent=2)
            prompt_text = (
                prompt_text.replace("{{CUSTOM_MESSAGE}}", notes)
                .replace("{{CAPTIONS}}", caption_text)
                .replace("{{SUBTITLES_JSON}}", subtitles_json)
            )

            output_json_path = os.path.join(output_folder, f"{base_name}_mixed_polished.json")
            output_srt_path = os.path.join(output_folder, f"{base_name}_mixed_polished.srt")
            output_md_path = os.path.join(output_folder, f"{base_name}_mixed_polished.md")
            for path in (output_json_path, output_srt_path, output_md_path):
                if path and os.path.exists(path):
                    os.remove(path)

            status = "completed"
            error_message = None
            correction_model = None
            try:
                response, correction_model = _request_subtitle_correction(
                    prompt_text,
                    schema_payload,
                    system_text,
                    use_cache,
                )
                polished_items = response.get("items") if isinstance(response, dict) else None
                if not isinstance(polished_items, list):
                    raise RuntimeError("subtitle polish response missing items")

                if len(polished_items) == len(items):
                    for idx, item in enumerate(items):
                        if not isinstance(item, dict):
                            continue
                        candidate = polished_items[idx]
                        if isinstance(candidate, dict) and candidate.get("text") is not None:
                            item["text"] = str(candidate.get("text"))
                else:
                    mapped = {}
                    for candidate in polished_items:
                        if not isinstance(candidate, dict):
                            continue
                        key = (candidate.get("start"), candidate.get("end"))
                        if key[0] and key[1]:
                            mapped[key] = candidate
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        key = (item.get("start"), item.get("end"))
                        if key in mapped and mapped[key].get("text") is not None:
                            item["text"] = str(mapped[key].get("text"))

                _write_subtitle_payload(output_json_path, payload, items, container_key)
                _write_srt_from_items(items, output_srt_path, text_key="text")
                write_markdown_from_srt(output_srt_path, output_md_path)
            except Exception as exc:
                status = "failed"
                error_message = str(exc)
                print(f"Subtitle polish failed: {error_message}")
                traceback.print_exc()

            transcription_id = ldb.add_transcription(
                video_id_i,
                "polished",
                status,
                output_json_path if status == "completed" else None,
                output_srt_path if status == "completed" else None,
                output_md_path if status == "completed" else None,
                error_message,
            )
            if status != "completed":
                return 500, {"error": "subtitle polish failed", "details": error_message, "id": transcription_id}

            primary_lang, language_summary = _summarize_transcription_languages(output_json_path)
            return 200, {
                "id": transcription_id,
                "video_id": video_id_i,
                "language_code": "polished",
                "status": status,
                "output_json_path": output_json_path,
                "output_srt_path": output_srt_path,
                "output_md_path": output_md_path,
                "json_url": media_url_for_path(output_json_path),
                "srt_url": media_url_for_path(output_srt_path),
                "md_url": media_url_for_path(output_md_path),
                "preview_text": build_transcription_preview(output_md_path, output_srt_path),
                "primary_language": primary_lang,
                "language_summary": language_summary,
                "model": correction_model,
                "error": error_message,
            }

        status, payload = await run_blocking(_run)
        if status >= 400:
            self.set_status(status)
        self.write(payload)


class VideoCaptionHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        num_frames_raw = self.get_argument("num_frames", default="7")
        try:
            num_frames = max(1, int(num_frames_raw))
        except Exception:
            num_frames = 7

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}
            file_path = row[0]
            file_path, error = _ensure_local_video_path(video_id_i, file_path)
            if not file_path:
                return 404, {"error": error or "video file missing"}

            input_file = preprocess_if_needed(file_path)
            base_name, _extension = os.path.splitext(os.path.basename(input_file))
            output_folder = os.path.dirname(input_file)
            output_json_caption = f"{output_folder}/{base_name}_caption.json"
            output_srt_caption = f"{output_folder}/{base_name}_caption.srt"
            output_md_caption = f"{output_folder}/{base_name}_caption.md"

            for path in (output_json_caption, output_srt_caption, output_md_caption):
                if os.path.exists(path):
                    os.remove(path)

            try:
                captioner = VideoCaptioner(input_file, output_folder, num_frames=num_frames)
                if not captioner.is_configured():
                    message = "Captioner not configured. Set LAZYEDIT_CAPTION_PYTHON and script paths."
                    caption_id = ldb.add_frame_caption(
                        video_id_i,
                        "not_configured",
                        None,
                        None,
                        None,
                        message,
                    )
                    return 200, {
                        "error": message,
                        "id": caption_id,
                        "status": "not_configured",
                        "preview_text": message,
                    }
                captioner.run_captioning()

                if not os.path.exists(output_json_caption) or not os.path.exists(output_srt_caption):
                    latest_srt, latest_json = find_latest_caption_outputs(output_folder, base_name)
                    if latest_srt and not os.path.exists(output_srt_caption):
                        shutil.copy2(latest_srt, output_srt_caption)
                    if latest_json and not os.path.exists(output_json_caption):
                        shutil.copy2(latest_json, output_json_caption)
                    if not os.path.exists(output_json_caption) or not os.path.exists(output_srt_caption):
                        message = "Captioning completed but output files were not found."
                        caption_id = ldb.add_frame_caption(
                            video_id_i,
                            "failed",
                            None,
                            None,
                            None,
                            message,
                        )
                        return 500, {"error": message, "id": caption_id}

                error_message = None
                if captioner.last_error:
                    error_message = captioner.last_error
                    with open(output_md_caption, "w", encoding="utf-8") as md_file:
                        md_file.write(f"Captioning failed: {error_message}\n")
                    status = "empty"
                else:
                    write_markdown_from_srt(
                        output_srt_caption,
                        output_md_caption,
                        empty_message="No captions generated for this video.",
                    )
                    status = "completed"
                    if os.path.getsize(output_srt_caption) == 0:
                        status = "empty"
                caption_id = ldb.add_frame_caption(
                    video_id_i,
                    status,
                    output_json_caption,
                    output_srt_caption,
                    output_md_caption,
                    error_message,
                )
                frames_payload = build_caption_frame_payload(
                    output_folder,
                    base_name,
                    output_json_caption,
                    output_srt_caption,
                )
                return 200, {
                    "id": caption_id,
                    "video_id": video_id_i,
                    "status": status,
                    "output_json_path": output_json_caption,
                    "output_srt_path": output_srt_caption,
                    "output_md_path": output_md_caption,
                    "json_url": media_url_for_path(output_json_caption),
                    "srt_url": media_url_for_path(output_srt_caption),
                    "md_url": media_url_for_path(output_md_caption),
                    "preview_text": build_transcription_preview(output_md_caption, output_srt_caption),
                    "error": error_message,
                    "method": captioner.last_method,
                    "frames": frames_payload,
                }
            except Exception as e:
                caption_id = ldb.add_frame_caption(
                    video_id_i,
                    "failed",
                    None,
                    None,
                    None,
                    str(e),
                )
                return 500, {"error": "captioning failed", "details": str(e), "id": caption_id}

        status, payload = await run_blocking(_run)
        if status >= 400:
            self.set_status(status)
        self.write(payload)

    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        row = ldb.get_latest_frame_caption(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "caption not found"})
        (
            caption_id,
            status,
            output_json_path,
            output_srt_path,
            output_md_path,
            error,
            created_at,
        ) = row
        output_folder = None
        base_name = None
        if output_srt_path:
            output_folder = os.path.dirname(output_srt_path)
            base_name = os.path.splitext(os.path.basename(output_srt_path))[0]
            if base_name.endswith("_caption"):
                base_name = base_name[: -len("_caption")]
        if not base_name:
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                video_row = cur.fetchone()
            if video_row and video_row[0]:
                output_folder = os.path.dirname(video_row[0])
                base_name = os.path.splitext(os.path.basename(video_row[0]))[0]
        frames_payload = build_caption_frame_payload(
            output_folder,
            base_name,
            output_json_path,
            output_srt_path,
        )
        self.write({
            "id": caption_id,
            "video_id": video_id_i,
            "status": status,
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_md_path": output_md_path,
            "json_url": media_url_for_path(output_json_path),
            "srt_url": media_url_for_path(output_srt_path),
            "md_url": media_url_for_path(output_md_path),
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
            "preview_text": build_transcription_preview(output_md_path, output_srt_path),
            "frames": frames_payload,
        })


class VideoMetadataHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        lang = _normalize_metadata_language(self.get_argument("lang", default=None))
        if not lang:
            self.set_status(400)
            return self.write({"error": "lang required"})
        publication_session_id = _parse_int_value(
            self.get_argument("publicationSessionId", default=None)
            or self.get_argument("session_id", default=None)
        )

        ldb.ensure_schema()
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        row = ldb.get_latest_video_metadata(video_id_i, lang, publication_session_id=publication_session_id)
        if not row:
            self.set_status(404)
            return self.write({"error": "metadata not found"})

        metadata_id, language_code, status, output_json_path, error, created_at = row
        metadata_payload = None
        if output_json_path and os.path.exists(output_json_path):
            try:
                with open(output_json_path, "r", encoding="utf-8") as handle:
                    metadata_payload = json.load(handle)
            except Exception:
                metadata_payload = None

        self.write({
            "id": metadata_id,
            "video_id": video_id_i,
            "language_code": language_code,
            "status": status,
            "output_json_path": output_json_path,
            "json_url": media_url_for_path(output_json_path),
            "metadata": metadata_payload,
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
        })

    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        raw_lang = data.get("lang") or data.get("language") or self.get_argument("lang", default=None)
        lang = _normalize_metadata_language(raw_lang)
        if not lang:
            self.set_status(400)
            return self.write({"error": f"language '{raw_lang}' not supported"})

        def parse_bool(value, default=True):
            if value is None:
                return default
            if isinstance(value, bool):
                return value
            value_str = str(value).strip().lower()
            if value_str in {"1", "true", "yes", "y", "on"}:
                return True
            if value_str in {"0", "false", "no", "n", "off"}:
                return False
            return default

        use_cache = parse_bool(data.get("use_cache", self.get_argument("use_cache", default=None)), default=True)
        use_polished_raw = data.get("usePolishedSubtitles")
        if use_polished_raw is None:
            use_polished_raw = data.get("use_polished_subtitles")
        use_polished = _parse_bool(
            use_polished_raw,
            default=DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"],
        )
        publication_session_id = _parse_int_value(data.get("publicationSessionId") or data.get("session_id"))
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        custom_notes = data.get("notes") or data.get("custom_notes") or ""
        if not isinstance(custom_notes, str):
            custom_notes = str(custom_notes)

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path, title FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}
            file_path, video_title = row
            file_path, error = _ensure_local_video_path(video_id_i, file_path)
            if not file_path:
                return 404, {"error": error or "video file missing"}

            input_file = preprocess_if_needed(file_path)
            base_name, _ = os.path.splitext(os.path.basename(input_file))
            output_folder = os.path.dirname(input_file)

            transcription_row = None
            if use_polished:
                _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
                transcription_row = _get_latest_global_transcription(video_id_i, "polished")
            if not transcription_row:
                transcription_row = ldb.get_latest_transcription(
                    video_id_i,
                    publication_session_id=publication_session_id,
                    language_code="mixed",
                )
            if not transcription_row and publication_session_id:
                transcription_row = ldb.get_latest_transcription(video_id_i, language_code="mixed")
            if not transcription_row:
                return 400, {"error": "transcription missing; run Transcribe first"}
            (
                _transcription_id,
                _language_code,
                transcription_status,
                _output_json_path,
                output_srt_path,
                output_md_path,
                _error,
                _created_at,
            ) = transcription_row
            if transcription_status == "failed":
                return 400, {"error": "transcription failed; run Transcribe again"}

            caption_text = ""
            caption_row = ldb.get_latest_frame_caption(video_id_i)
            if caption_row:
                _, caption_status, _, caption_srt_path, caption_md_path, _, _ = caption_row
                if caption_status != "failed":
                    caption_text = _read_text_file(caption_md_path) or _read_text_file(caption_srt_path)

            transcription_text = _read_text_file(output_md_path) or _read_text_file(output_srt_path)
            if str(transcription_status or "").lower() in {"no_audio", "empty"}:
                transcription_text = ""
            metadata_base_dir = _publication_session_dir(output_folder, publication_session_id, create=True)
            metadata_dir = os.path.join(metadata_base_dir, "metadata", lang)
            os.makedirs(metadata_dir, exist_ok=True)
            output_json_path = os.path.join(metadata_dir, f"{base_name}_metadata_{lang}.json")
            if os.path.exists(output_json_path):
                os.remove(output_json_path)

            if not transcription_text:
                if caption_text:
                    transcription_text = caption_text
                    caption_text = ""
                elif not custom_notes.strip():
                    # Silent clips can still have owner-supplied story/visual
                    # context. Let the normal generator use it when present.
                    metadata_payload = _build_placeholder_metadata(
                        _sanitize_title(video_title) if video_title else _sanitize_title(base_name)
                    )
                    with open(output_json_path, "w", encoding="utf-8") as handle:
                        json.dump(metadata_payload, handle, ensure_ascii=False, indent=2)
                    metadata_id = ldb.add_video_metadata(
                        video_id_i,
                        lang,
                        "completed",
                        output_json_path,
                        None,
                        publication_session_id=publication_session_id,
                    )
                    return 200, {
                        "id": metadata_id,
                        "video_id": video_id_i,
                        "language_code": lang,
                        "status": "completed",
                        "output_json_path": output_json_path,
                        "json_url": media_url_for_path(output_json_path),
                        "metadata": metadata_payload,
                        "error": None,
                    }

            status = "completed"
            error_message = None
            metadata_payload = None
            try:
                template_dir = os.path.join(METADATA_TEMPLATE_DIR, METADATA_TEMPLATE_MAP.get(lang, ""))
                generator = Subtitle2Metadata(
                    _metadata_openai_client(),
                    use_cache=use_cache,
                    cache_dir="cache/metadata",
                )
                metadata_payload = generator.generate_metadata_from_template(
                    template_dir=template_dir,
                    transcription_text=transcription_text,
                    caption_text=caption_text,
                    custom_notes=custom_notes,
                    output_path=output_json_path,
                )
                with open(output_json_path, "w", encoding="utf-8") as handle:
                    json.dump(metadata_payload, handle, ensure_ascii=False, indent=2)
            except Exception as exc:
                status = "failed"
                error_message = str(exc)
                print(f"Metadata generation failed for {lang}: {error_message}")
                traceback.print_exc()

            metadata_id = ldb.add_video_metadata(
                video_id_i,
                lang,
                status,
                output_json_path if status == "completed" else None,
                error_message,
                publication_session_id=publication_session_id,
            )

            if status != "completed":
                return 500, {"error": "metadata generation failed", "details": error_message, "id": metadata_id}

            return 200, {
                "id": metadata_id,
                "video_id": video_id_i,
                "publication_session_id": publication_session_id,
                "language_code": lang,
                "status": status,
                "output_json_path": output_json_path,
                "json_url": media_url_for_path(output_json_path),
                "metadata": metadata_payload,
                "error": error_message,
            }

        status, payload = await run_blocking(_run)
        if status != 200:
            self.set_status(status)
        self.write(payload)


class VideoCoverHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        publication_session_id = _parse_int_value(
            self.get_argument("publicationSessionId", default=None)
            or self.get_argument("session_id", default=None)
        )

        row = _get_video_row(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "video not found"})
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        _, file_path, _, _ = row
        file_path, error = _ensure_local_video_path(video_id_i, file_path, allow_download=False)
        if not file_path:
            self.set_status(404)
            return self.write({"error": error or "video file missing"})

        status, payload = _existing_cover_payload(video_id_i, file_path, publication_session_id)
        if status != 200:
            self.set_status(status)
        self.write(payload)

    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        lang = _normalize_metadata_language(data.get("lang") or data.get("language") or "zh") or "zh"
        publication_session_id = _parse_int_value(data.get("publicationSessionId") or data.get("session_id"))
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        def _run():
            return _extract_cover_for_video(
                video_id_i,
                lang=lang,
                publication_session_id=publication_session_id,
                force=True,
            )

        status, payload = await run_blocking(_run)
        if status != 200:
            self.set_status(status)
        self.write(payload)


class VideoProcessingQuoteHandler(CorsMixin, tornado.web.RequestHandler):
    """Read-only private-cell estimate; no session, processing or post is created."""
    async def post(self, video_id):
        if os.getenv("LAZYEDIT_HOSTED") != "1":
            self.set_status(404)
            return self.write({"error": "not found"})
        video_id_i = int(video_id)
        if not _get_video_row(video_id_i):
            self.set_status(404)
            return self.write({"error": "video not found"})
        data = json.loads(self.request.body or b"{}")
        request = data.get("request") or {}
        if data.get("action") != "publish":
            return self.write({"requiresProcessing": True})
        options = request.get("options") if isinstance(request.get("options"), dict) else request
        config = _sanitize_publish_options(options)
        if _parse_bool(request.get("wait"), default=False):
            return self.write({"requiresProcessing": False})
        if config.get("publicationMode") == "new":
            return self.write({"requiresProcessing": True})
        if ldb.find_active_publish_job(video_id_i):
            return self.write({"requiresProcessing": False})
        if isinstance(config.get("burnLayout"), dict):
            config["burnLayout"], _ = _resolve_portrait_blurfill_for_video(
                video_id_i, dict(config["burnLayout"]),
            )
        session_id = _parse_int_value(config.get("publicationSessionId"))
        query = urlencode({"translationLanguages": ",".join(config.get("translationLanguages") or _load_translation_languages_setting()),
            **({"publicationSessionId": session_id} if session_id else {})})
        response = await tornado.httpclient.AsyncHTTPClient().fetch(
            f"http://127.0.0.1:{PORT}/api/videos/{video_id_i}/process-status?{query}",
            request_timeout=30, raise_error=False,
        )
        if response.code >= 400:
            self.set_status(502)
            return self.write({"error": "processing estimate unavailable"})
        status = json.loads(response.body)
        logo = _sanitize_logo_settings(config["logo"]) if isinstance(config.get("logo"), dict) else _load_logo_settings_setting()
        self.write({"requiresProcessing": _publish_requires_processing(status, config, logo)})


class VideoPublishHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        platform_flags = _normalize_publish_platform_flags(data)
        if not any(platform_flags.values()):
            self.set_status(400)
            return self.write({"error": "no platforms selected"})

        test_mode = _parse_bool(data.get("test"), default=False)
        wait_for_result = _parse_bool(data.get("wait"), default=False)
        options_payload = data.get("options") if isinstance(data.get("options"), dict) else data
        publish_config = _sanitize_publish_options(options_payload)
        persist_settings_raw = data.get("persistSettings")
        if persist_settings_raw is None and isinstance(options_payload, dict):
            persist_settings_raw = options_payload.get("persistSettings")
        persist_settings = _parse_bool(persist_settings_raw, default=True)

        row = _get_video_row(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "video not found"})
        try:
            publication_session_id = _ensure_publication_session_for_options(
                video_id_i,
                publish_config,
                title=f"Publish {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            )
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        if isinstance(publish_config.get("burnLayout"), dict):
            resolved_burn_layout, _portrait_skip_reason = _resolve_portrait_blurfill_for_video(
                video_id_i,
                dict(publish_config["burnLayout"]),
            )
            publish_config["burnLayout"] = resolved_burn_layout
        if persist_settings:
            ldb.set_ui_preference("publish_options", _persistable_publish_options(publish_config))
            ldb.set_ui_preference("translation_languages", publish_config["translationLanguages"])

        if wait_for_result:
            logo_settings = _load_logo_settings_setting()
            processed_output_required = (
                bool(publish_config.get("burnSubtitles", True))
                or _logo_overlay_enabled(logo_settings)
                or is_portrait_blurfill_enabled(
                    (publish_config.get("burnLayout") or {}).get("portraitBlurFill")
                )
            )
            bundle_status, response_payload = _prepare_publish_bundle(
                video_id_i,
                platform_flags,
                burn_subtitles=bool(publish_config.get("burnSubtitles", True)),
                use_processed_output=processed_output_required,
                publication_session_id=publication_session_id,
                publish_category=publish_config.get("publishCategory") or publish_config.get("publish_category"),
                youtube_playlist=publish_config.get("youtubePlaylist") or publish_config.get("youtube_playlist"),
                shipinhao_collection=publish_config.get("shipinhaoCollection") or publish_config.get("shipinhao_collection"),
            )
            if bundle_status != 200:
                self.set_status(bundle_status)
                return self.write(response_payload)
            try:
                autopublish_url, resp, autopublish_payload = _post_publish_zip(
                    response_payload["zip_path"],
                    platform_flags,
                    test_mode,
                )
                if not autopublish_url or resp is None:
                    response_payload["warning"] = "autopublish service not reachable"
                    response_payload["status"] = "ready"
                    return self.write(response_payload)
                response_payload["autopublish_status"] = resp.status_code
                response_payload["autopublish_response"] = (
                    autopublish_payload if isinstance(autopublish_payload, dict) else resp.text
                )
                response_payload["status"] = "published" if resp.ok else "failed"
            except Exception as exc:
                response_payload["status"] = "failed"
                response_payload["autopublish_error"] = str(exc)
            return self.write(response_payload)

        _ensure_publish_worker_started()
        existing_job = None if publish_config.get("publicationMode") == "new" else ldb.find_active_publish_job(video_id_i)
        if existing_job:
            job_payload = _serialize_publish_job_row(existing_job)
            return self.write({
                "status": "queued",
                "job_id": job_payload["id"],
                "queue_size": ldb.count_pending_publish_jobs(),
                "detail": job_payload.get("detail") or "Already in publish queue",
                "job": job_payload,
                "zip_url": job_payload.get("zip_url"),
                "platforms": platform_flags,
            })

        job_id = ldb.add_publish_job(
            video_id_i,
            platform_flags,
            test_mode=test_mode,
            detail="Waiting for local publish worker",
            config=publish_config,
            publication_session_id=publication_session_id,
        )
        job_payload = _serialize_publish_job_row(ldb.get_publish_job(job_id))
        _wake_publish_worker()
        self.write({
            "status": "queued",
            "job_id": job_id,
            "queue_size": ldb.count_pending_publish_jobs(),
            "detail": job_payload.get("detail"),
            "job": job_payload,
            "zip_url": job_payload.get("zip_url"),
            "platforms": platform_flags,
            "publication_session_id": publication_session_id,
        })


class MusicPackageHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid json"})

        audio_path = data.get("audio") or data.get("audio_path") or data.get("music_path")
        title = str(data.get("title") or data.get("song_title") or "").strip()
        if not audio_path or not title:
            self.set_status(400)
            return self.write({"error": "audio and title are required"})

        cover_paths = data.get("covers")
        if cover_paths is None:
            cover_paths = data.get("cover_paths")
        if cover_paths is None:
            cover_paths = data.get("cover") or data.get("cover_path") or []
        if isinstance(cover_paths, str):
            cover_paths = [cover_paths]
        if not isinstance(cover_paths, list):
            cover_paths = []

        proof_paths = data.get("proof")
        if proof_paths is None:
            proof_paths = data.get("proof_paths")
        if proof_paths is None:
            proof_paths = data.get("proof_files") or []
        if isinstance(proof_paths, str):
            proof_paths = [proof_paths]
        if not isinstance(proof_paths, list):
            proof_paths = []

        try:
            cover_count = int(data.get("cover_count") or data.get("coverCount") or 9)
        except Exception:
            cover_count = 9
        cover_count = min(max(1, cover_count), 24)
        try:
            aginti_cover_count = int(data.get("aginti_cover_count") or data.get("agintiCoverCount") or 0)
        except Exception:
            aginti_cover_count = 0
        try:
            codex_cover_count = int(data.get("codex_cover_count") or data.get("codexCoverCount") or 0)
        except Exception:
            codex_cover_count = 0
        aginti_cover_count = max(0, min(24, aginti_cover_count))
        codex_cover_count = max(0, min(24, codex_cover_count))

        platforms_raw = data.get("platforms") or data.get("publish") or {}
        if isinstance(platforms_raw, list):
            music_platforms = {str(item).strip().lower(): True for item in platforms_raw}
        elif isinstance(platforms_raw, dict):
            music_platforms = {str(key).strip().lower(): bool(value) for key, value in platforms_raw.items()}
        else:
            music_platforms = {}
        publish_shipinhao_music = _parse_bool(
            data.get("publish_shipinhao_music") or data.get("publishShipinhaoMusic"),
            default=music_platforms.get("shipinhao_music", True),
        )
        publish_youtube_music = _parse_bool(
            data.get("publish_youtube_music") or data.get("publishYoutubeMusic") or data.get("publish_y2b_music"),
            default=music_platforms.get("youtube_music", False) or music_platforms.get("youtube", False),
        )
        publish_bandcamp_music = _parse_bool(
            data.get("publish_bandcamp_music") or data.get("publishBandcampMusic"),
            default=music_platforms.get("bandcamp_music", False) or music_platforms.get("bandcamp", False),
        )

        try:
            result = package_music_publish(
                audio_path=audio_path,
                bandcamp_audio_path=data.get("bandcamp_audio") or data.get("bandcampAudio") or data.get("bandcamp_audio_path"),
                title=title,
                output_root=os.path.join(UPLOAD_FOLDER, "music_publish"),
                output_slug=data.get("output_slug") or data.get("slug"),
                cover_paths=cover_paths,
                cover_video_path=data.get("cover_video") or data.get("coverVideo") or data.get("video_path"),
                cover_count=cover_count,
                cover_model=str(data.get("cover_model") or data.get("coverModel") or ""),
                aginti_cover_count=aginti_cover_count,
                codex_cover_count=codex_cover_count,
                proof_paths=proof_paths,
                website_screenshot_path=(
                    data.get("website_screenshot")
                    or data.get("websiteScreenshot")
                    or data.get("public_page_screenshot")
                    or data.get("publicPageScreenshot")
                ),
                webapp_screenshot_path=(
                    data.get("webapp_screenshot")
                    or data.get("webappScreenshot")
                    or data.get("generation_screenshot")
                    or data.get("generationScreenshot")
                ),
                lyrics_file=data.get("lyrics_file") or data.get("lyricsFile"),
                lyrics_json=data.get("lyrics_json") or data.get("lyricsJson"),
                lyrics_text=str(data.get("lyrics") or data.get("lyrics_text") or ""),
                metadata_json=data.get("metadata_json") or data.get("metadataJson"),
                source_url=str(data.get("source_url") or data.get("sourceUrl") or ""),
                author=str(data.get("author") or "Musia 慕莎"),
                artist=data.get("artist"),
                language=str(data.get("language") or "中文"),
                genre=str(data.get("genre") or ""),
                story=str(data.get("story") or data.get("music_story") or ""),
                description=str(data.get("description") or ""),
            )
        except Exception as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        result["zip_url"] = media_url_for_path(result["zip_path"])
        result["cover_urls"] = [media_url_for_path(path) for path in result.get("cover_paths") or []]
        music_item_id = None
        if not _parse_bool(data.get("no_record") or data.get("noRecord"), default=False):
            try:
                music_item_id = ldb.add_music_publish_item(
                    slug=Path(result["package_dir"]).name,
                    title=title,
                    artist=str(data.get("artist") or data.get("author") or "Musia 慕莎"),
                    language_code=str(data.get("language") or "中文"),
                    status="packaged",
                    audio_path=result.get("audio_path"),
                    zip_path=result.get("zip_path"),
                    metadata_path=result.get("metadata_path"),
                    manifest_path=result.get("manifest_path"),
                    cover_paths=result.get("cover_paths") or [],
                    proof_paths=(result.get("proof_paths") or []) + ([result["proof_zip_path"]] if result.get("proof_zip_path") else []),
                    source_url=str(data.get("source_url") or data.get("sourceUrl") or data.get("canonical_url") or ""),
                    metadata=result.get("metadata") or {},
                )
                result["music_publish_item_id"] = music_item_id
            except Exception as exc:
                result["record_error"] = str(exc)

        if _parse_bool(data.get("post"), default=False):
            autopublish_url = data.get("autopublish_url") or _resolve_autopublish_url()
            if not autopublish_url:
                result["autopublish_response"] = {"warning": "autopublish service not reachable"}
            else:
                try:
                    result["autopublish_response"] = post_music_package_to_autopublish(
                        result["zip_path"],
                        autopublish_url,
                        publish_shipinhao_music=publish_shipinhao_music,
                        publish_youtube_music=publish_youtube_music,
                        publish_bandcamp_music=publish_bandcamp_music,
                        test=_parse_bool(data.get("test"), default=False),
                    )
                    response_payload = result.get("autopublish_response")
                    if music_item_id:
                        remote_job_id = None
                        remote_status = "queued"
                        if isinstance(response_payload, dict):
                            remote_job_id = response_payload.get("job_id") or response_payload.get("id")
                            remote_status = str(response_payload.get("status") or remote_status)
                            job_payload = response_payload.get("job")
                            if not remote_job_id and isinstance(job_payload, dict):
                                remote_job_id = job_payload.get("id") or job_payload.get("job_id")
                        ldb.update_music_publish_item(
                            music_item_id,
                            status="queued",
                            remote_job_id=str(remote_job_id) if remote_job_id else None,
                            remote_filename=Path(result["zip_path"]).name,
                            remote_status=remote_status,
                            autopublish_response=response_payload if isinstance(response_payload, dict) else {"raw": response_payload},
                        )
                except Exception as exc:
                    result["autopublish_response"] = {"error": str(exc)}
                    if music_item_id:
                        ldb.update_music_publish_item(music_item_id, status="failed", error=str(exc))

        self.write(result)


class AutopublishQueueHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self):
        _ensure_publish_worker_started()
        self.write(_load_publish_queue_payload())


class AutopublishAttentionHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, remote_job_id: str, revision: str):
        try:
            revision_number = int(revision)
        except (TypeError, ValueError):
            self.set_status(400)
            return self.write({"error": "invalid attention revision"})
        if revision_number < 1:
            self.set_status(400)
            return self.write({"error": "invalid attention revision"})

        autopublish_url = _resolve_autopublish_url()
        if not autopublish_url:
            self.set_status(503)
            return self.write({"error": "autopublish service not reachable"})
        try:
            queue_response = requests.get(
                _autopublish_queue_url(autopublish_url),
                timeout=(5, AUTOPUBLISH_TIMEOUT),
            )
            queue_response.raise_for_status()
            queue_payload = queue_response.json()
        except Exception:
            self.set_status(502)
            return self.write({"error": "autopublish attention lookup failed"})

        jobs = queue_payload.get("jobs") if isinstance(queue_payload, dict) else []
        artifact_path = find_remote_attention_artifact(
            [job for job in (jobs or []) if isinstance(job, dict)],
            remote_job_id,
            revision_number,
        )
        artifact_url = (
            same_origin_attention_url(autopublish_url, artifact_path)
            if artifact_path
            else None
        )
        if not artifact_url:
            self.set_status(404)
            return self.write({"error": "attention artifact not found"})

        try:
            response = requests.get(
                artifact_url,
                timeout=(5, AUTOPUBLISH_TIMEOUT),
            )
            response.raise_for_status()
            content = response.content
        except Exception:
            self.set_status(502)
            return self.write({"error": "attention artifact fetch failed"})
        if (
            len(content) > 5 * 1024 * 1024
            or content[:8] != b"\x89PNG\r\n\x1a\n"
        ):
            self.set_status(502)
            return self.write({"error": "invalid attention artifact"})

        self.set_header("Content-Type", "image/png")
        self.set_header("Cache-Control", "no-store")
        self.write(content)


class VideoPromptHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        prompt_spec = data.get("prompt_spec") or data.get("spec") or data.get("input") or ""
        prompt_spec_obj = None
        if isinstance(prompt_spec, dict):
            prompt_spec_obj = prompt_spec
            prompt_spec_text = json.dumps(prompt_spec, ensure_ascii=False, indent=2)
        elif isinstance(prompt_spec, list):
            prompt_spec_text = json.dumps(prompt_spec, ensure_ascii=False, indent=2)
        else:
            prompt_spec_text = str(prompt_spec)
            try:
                parsed = json.loads(prompt_spec_text)
                if isinstance(parsed, dict):
                    prompt_spec_obj = parsed
            except Exception:
                prompt_spec_obj = None

        use_cache = _parse_bool(data.get("use_cache"), default=True)
        if not os.path.isdir(VIDEO_PROMPT_TEMPLATE_DIR):
            self.set_status(500)
            return self.write({"error": "video prompt template missing"})

        try:
            generator = VideoPromptGenerator(
                template_dir=VIDEO_PROMPT_TEMPLATE_DIR,
                use_cache=use_cache,
                cache_dir="cache/video_prompts",
            )
            result = generator.generate(prompt_spec_text)
        except Exception as exc:
            self.set_status(500)
            return self.write({"error": "prompt generation failed", "details": str(exc)})

        title = None
        if isinstance(prompt_spec_obj, dict):
            title = prompt_spec_obj.get("title") or prompt_spec_obj.get("name")

        self.write({
            "prompt_spec": prompt_spec_text,
            "title": result.get("title") or title,
            "prompt": result.get("prompt"),
            "negative_prompt": result.get("negative_prompt"),
            "model": result.get("model"),
            "size": result.get("size"),
            "seconds": result.get("seconds"),
            "result": result,
        })


class VideoSpecHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea_prompt = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea_prompt, str):
            idea_prompt = str(idea_prompt)
        idea_prompt = idea_prompt.strip() or "Create an evocative, cinematic short video spec."

        use_cache = _parse_bool(data.get("use_cache"), default=True)
        if not os.path.isdir(VIDEO_SPEC_TEMPLATE_DIR):
            self.set_status(500)
            return self.write({"error": "video spec template missing"})

        try:
            generator = VideoPromptGenerator(
                template_dir=VIDEO_SPEC_TEMPLATE_DIR,
                use_cache=use_cache,
                cache_dir="cache/video_specs",
            )
            result = generator.generate(idea_prompt, schema_name="video_spec")
        except Exception as exc:
            self.set_status(500)
            return self.write({"error": "spec generation failed", "details": str(exc)})

        spec = _sanitize_video_prompt_spec(result)
        self.write({"idea": idea_prompt, "spec": spec, "result": result})


class VeniceA2EPromptHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()
        if not idea:
            self.set_status(400)
            return self.write({"error": "idea required"})

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        audio_language = data.get("audio_language") or data.get("audioLanguage") or data.get("language")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        use_cache = _parse_bool(data.get("use_cache"), default=True)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if isinstance(title, str):
            title = title.strip() or None
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)

        def _generate():
            generator = VenicePromptGenerator(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                model=venice_model,
                use_cache=use_cache,
                cache_dir="cache/venice_prompts",
            )
            return generator.generate(idea=idea, audio_language=audio_language)

        try:
            prompts = await run_blocking(_generate)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "traceback": traceback.format_exc(),
            }
            print(f"[V+A2E] venice prompt failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice prompt failed", "details": details})

        if title:
            prompts["title"] = title

        events = [
            {
                "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "stage": "venice",
                "message": "Prompts generated.",
            }
        ]

        self.write({
            "idea": idea,
            "audio_language": audio_language or "auto",
            "prompts": prompts,
            "title": prompts.get("title", ""),
            "image_prompt": prompts.get("image_prompt", ""),
            "video_prompt": prompts.get("video_prompt", ""),
            "audio_text": prompts.get("audio_text", ""),
            "events": events,
        })


class VeniceWanPromptHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()
        if not idea:
            self.set_status(400)
            return self.write({"error": "idea required"})

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        use_cache = _parse_bool(data.get("use_cache"), default=True)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if isinstance(title, str):
            title = title.strip() or None
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)

        events = []

        def _run():
            generator = VenicePromptGenerator(
                template_dir=VENICE_WAN_TEMPLATE_DIR,
                model=venice_model,
                use_cache=use_cache,
                cache_dir="cache/venice_prompts",
            )
            return generator.generate(idea=idea, audio_language=audio_language)

        try:
            prompts = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "traceback": traceback.format_exc(),
            }
            print(f"[V+Wan] prompt failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice wan prompt failed", "details": details})

        generated_title = str(prompts.get("title") or "").strip()
        if title:
            prompts["title"] = title
            generated_title = title
        if not generated_title:
            generated_title = _sanitize_title(idea)
            prompts["title"] = generated_title

        response = {
            "idea": idea,
            "title": generated_title,
            "prompt": prompts.get("video_prompt"),
            "image_prompt": prompts.get("image_prompt"),
            "audio_text": prompts.get("audio_text"),
            "prompts": prompts,
            "events": events,
        }
        self.write(response)


class VeniceWanVideoHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        if title is not None and not isinstance(title, str):
            title = str(title)
        if isinstance(title, str):
            title = title.strip() or None

        prompt = data.get("prompt") or data.get("video_prompt") or data.get("videoPrompt") or ""
        if not isinstance(prompt, str):
            prompt = str(prompt)
        prompt = prompt.strip()

        queue_id = data.get("queue_id") or data.get("queueId") or data.get("queueID")
        if queue_id is not None and not isinstance(queue_id, str):
            queue_id = str(queue_id)
        if isinstance(queue_id, str):
            queue_id = queue_id.strip() or None

        venice_model = data.get("model") or data.get("venice_model") or data.get("veniceModel") or "wan-2.6-text-to-video"
        if not isinstance(venice_model, str):
            venice_model = str(venice_model)
        venice_model = venice_model.strip() or "wan-2.6-text-to-video"

        aspect_ratio = data.get("aspect_ratio") or data.get("aspectRatio")
        if aspect_ratio is not None and not isinstance(aspect_ratio, str):
            aspect_ratio = str(aspect_ratio)
        if isinstance(aspect_ratio, str):
            aspect_ratio = aspect_ratio.strip() or None

        resolution = data.get("resolution") or "720p"
        if not isinstance(resolution, str):
            resolution = str(resolution)
        resolution = resolution.strip().lower()
        if resolution not in {"1080p", "720p", "480p"}:
            resolution = "720p"

        duration_raw = data.get("duration") or data.get("video_time") or data.get("videoTime")
        duration = None
        if duration_raw is not None:
            duration_text = str(duration_raw).strip().lower()
            if duration_text.isdigit():
                duration_text = f"{duration_text}s"
            if not duration_text.endswith("s"):
                duration_text = f"{duration_text}s"
            duration = duration_text
        if not duration:
            duration = "5s"

        duration_warning = None
        if duration not in {"5s", "10s"}:
            try:
                seconds = int(duration.rstrip("s"))
            except Exception:
                seconds = 5
            duration = "10s" if seconds >= 10 else "5s"
            duration_warning = f"Duration not supported, using {duration}."

        audio = _parse_bool(data.get("audio"), default=True)
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        if negative_prompt is not None and not isinstance(negative_prompt, str):
            negative_prompt = str(negative_prompt)
        if isinstance(negative_prompt, str):
            negative_prompt = negative_prompt.strip() or None

        image_url = data.get("image_url") or data.get("imageUrl")
        if image_url is not None and not isinstance(image_url, str):
            image_url = str(image_url)
        if isinstance(image_url, str):
            image_url = image_url.strip() or None

        audio_url = data.get("audio_url") or data.get("audioUrl")
        if audio_url is not None and not isinstance(audio_url, str):
            audio_url = str(audio_url)
        if isinstance(audio_url, str):
            audio_url = audio_url.strip() or None

        video_url = data.get("video_url") or data.get("videoUrl")
        if video_url is not None and not isinstance(video_url, str):
            video_url = str(video_url)
        if isinstance(video_url, str):
            video_url = video_url.strip() or None

        use_cache = _parse_bool(data.get("use_cache"), default=True)
        events: list[dict[str, Any]] = []

        def _run():
            nonlocal prompt, title, queue_id
            if not prompt:
                if not idea and not queue_id:
                    raise RuntimeError("prompt or idea required")
                if queue_id:
                    prompt = ""
                else:
                    generator = VenicePromptGenerator(
                        template_dir=VENICE_WAN_TEMPLATE_DIR,
                        model=venice_model,
                        use_cache=use_cache,
                        cache_dir="cache/venice_prompts",
                    )
                    prompts = generator.generate(idea=idea, audio_language=None)
                    prompt = str(prompts.get("video_prompt") or "").strip()
                    if not title:
                        title = str(prompts.get("title") or "").strip() or None
                    if not prompt:
                        raise RuntimeError("Missing video prompt after Venice generation")

            client = VeniceVideoClient()
            if not client.api_key:
                raise RuntimeError("VENICE_API_KEY is not configured")

            if not queue_id:
                queue_payload: dict[str, Any] = {
                    "model": venice_model,
                    "prompt": prompt,
                    "duration": duration,
                    "resolution": resolution,
                    "audio": audio,
                }
                if aspect_ratio:
                    queue_payload["aspect_ratio"] = aspect_ratio
                if negative_prompt:
                    queue_payload["negative_prompt"] = negative_prompt
                if image_url:
                    queue_payload["image_url"] = image_url
                if audio_url:
                    queue_payload["audio_url"] = audio_url
                if video_url:
                    queue_payload["video_url"] = video_url

                queue_response = client.queue(queue_payload)
                queue_id = queue_response.get("queue_id")
                events.append({
                    "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                    "stage": "queue",
                    "message": "Video task queued.",
                    "data": {"queue_id": queue_id, "model": venice_model},
                })
            else:
                queue_response = {"queue_id": queue_id}
                events.append({
                    "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                    "stage": "queue",
                    "message": "Resuming queued video.",
                    "data": {"queue_id": queue_id, "model": venice_model},
                })

            if not queue_id:
                raise RuntimeError("queue_id missing for Venice video")

            short_title = title or _short_title_from_idea(idea) or "Wan video"
            title_clean = _sanitize_title(title or short_title)
            slug = _truncate_slug(_slugify(short_title), max_len=60) or "wan-video"
            hash_source = idea or prompt or str(queue_id) or title_clean
            prompt_hash = hashlib.sha1(hash_source.encode("utf-8")).hexdigest()[:8]
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            base_name = f"{slug}_{timestamp}_{prompt_hash}"
            output_dir = os.path.join(UPLOAD_FOLDER, "venice_wan", base_name)
            output_path = os.path.join(output_dir, f"{base_name}.mp4")

            poll_venice_video(
                client=client,
                model=venice_model,
                queue_id=str(queue_id),
                output_path=output_path,
                events=events,
                poll_interval=float(os.getenv("VENICE_VIDEO_POLL_INTERVAL_SECONDS", "5")),
                poll_timeout=float(os.getenv("VENICE_VIDEO_POLL_TIMEOUT_SECONDS", "1800")),
                delete_media_on_completion=False,
            )

            try:
                client.complete(model=venice_model, queue_id=str(queue_id))
            except Exception as exc:
                print(f"[V+Wan] complete cleanup failed: {exc}")

            return {
                "title": title_clean,
                "prompt": prompt,
                "queue_id": queue_id,
                "output_path": output_path,
                "queue_response": queue_response,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "audio": audio,
                "duration_warning": duration_warning,
            }

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_video_queue_endpoint": os.getenv("VENICE_VIDEO_QUEUE_ENDPOINT", ""),
                "venice_video_retrieve_endpoint": os.getenv("VENICE_VIDEO_RETRIEVE_ENDPOINT", ""),
                "venice_video_complete_endpoint": os.getenv("VENICE_VIDEO_COMPLETE_ENDPOINT", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+Wan] video failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice wan video failed", "details": details, "events": events})

        output_path = result.get("output_path")
        if not output_path or not os.path.exists(output_path):
            self.set_status(500)
            return self.write({"error": "generated video missing", "path": output_path})

        ldb.ensure_schema()
        video_id = ldb.add_video(output_path, result.get("title"), "wan_26")

        response = {
            "video_id": video_id,
            "file_path": output_path,
            "media_url": media_url_for_path(output_path),
            "title": result.get("title"),
            "prompt": result.get("prompt"),
            "queue_id": result.get("queue_id"),
            "duration": result.get("duration"),
            "aspect_ratio": result.get("aspect_ratio"),
            "resolution": result.get("resolution"),
            "audio": result.get("audio"),
            "duration_warning": result.get("duration_warning"),
            "events": events,
        }
        self.write(response)


class VeniceA2EImageHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        image_prompt = data.get("image_prompt") or data.get("imagePrompt")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        aspect_ratio = data.get("aspect_ratio") or data.get("aspectRatio")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if image_prompt is not None and not isinstance(image_prompt, str):
            image_prompt = str(image_prompt)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)
        if aspect_ratio is not None and not isinstance(aspect_ratio, str):
            aspect_ratio = str(aspect_ratio)

        try:
            width = int(data.get("width") or 0) or None
        except Exception:
            width = None
        try:
            height = int(data.get("height") or 0) or None
        except Exception:
            height = None

        if not idea and not (image_prompt and image_prompt.strip()):
            self.set_status(400)
            return self.write({"error": "idea or image_prompt required"})

        events = []

        def _run():
            return run_venice_a2e_image(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + A2E image",
                venice_model=venice_model,
                use_cache=use_cache,
                image_prompt=image_prompt,
                audio_language=audio_language,
                aspect_ratio=aspect_ratio,
                width=width,
                height=height,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] image step failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e image failed", "details": details, "events": events})

        if title:
            result["title"] = title.strip()
        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("image", data, result))
        except Exception as exc:
            print(f"[V+A2E] image cache failed: {exc}")
        _store_venice_a2e_history("image", data, result)
        self.write(result)


class VeniceA2EVideoHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        image_url = data.get("image_url") or data.get("imageUrl") or ""
        image_source_url = data.get("image_source_url") or data.get("imageSourceUrl")
        if not isinstance(image_url, str):
            image_url = str(image_url)
        image_url = image_url.strip()
        if image_source_url is not None and not isinstance(image_source_url, str):
            image_source_url = str(image_source_url)
        if image_source_url:
            image_source_url = image_source_url.strip()

        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if video_prompt is not None and not isinstance(video_prompt, str):
            video_prompt = str(video_prompt)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)

        try:
            video_time = int(data.get("video_time") or data.get("videoTime") or 0) or None
        except Exception:
            video_time = None

        if not image_url:
            self.set_status(400)
            return self.write({"error": "image_url required"})

        if not idea and not (video_prompt and video_prompt.strip()):
            self.set_status(400)
            return self.write({"error": "idea or video_prompt required"})

        if image_source_url and _is_remote_url(image_source_url) and not _is_remote_url(image_url):
            image_url = image_source_url

        events = []

        def _run():
            return run_venice_a2e_video(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + A2E video",
                image_url=image_url,
                venice_model=venice_model,
                use_cache=use_cache,
                video_prompt=video_prompt,
                audio_language=audio_language,
                video_time=video_time,
                negative_prompt=negative_prompt,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] video step failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e video failed", "details": details, "events": events})

        if title:
            result["title"] = title.strip()
        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("video", data, result))
        except Exception as exc:
            print(f"[V+A2E] video cache failed: {exc}")
        _store_venice_a2e_history("video", data, result, {"video_time": video_time})
        try:
            video_url_result = result.get("video_url") if isinstance(result, dict) else None
            if video_url_result:
                title_base = (
                    (title.strip() if isinstance(title, str) else None)
                    or result.get("title")
                    or idea
                    or result.get("video_prompt")
                    or "Venice A2E video"
                )
                title = _sanitize_title(title_base)
                ldb.ensure_schema()
                ldb.add_video(video_url_result, title, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] video registration failed: {exc}")

        self.write(result)


class VeniceA2EWanVideoHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        image_url = data.get("image_url") or data.get("imageUrl") or ""
        image_source_url = data.get("image_source_url") or data.get("imageSourceUrl")
        if not isinstance(image_url, str):
            image_url = str(image_url)
        image_url = image_url.strip()
        if image_source_url is not None and not isinstance(image_source_url, str):
            image_source_url = str(image_source_url)
        if image_source_url:
            image_source_url = image_source_url.strip()

        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_text = data.get("audio_text") or data.get("audioText")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel")
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        wan_model = data.get("wan_model") or data.get("wanModel") or data.get("video_model")
        resolution = data.get("resolution") or data.get("video_size") or data.get("videoSize")
        audio_url = data.get("audio_url") or data.get("audioUrl")
        queue_id = data.get("queue_id") or data.get("queueId") or data.get("task_id") or data.get("taskId")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if video_prompt is not None and not isinstance(video_prompt, str):
            video_prompt = str(video_prompt)
        if audio_text is not None and not isinstance(audio_text, str):
            audio_text = str(audio_text)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)
        if wan_model is not None and not isinstance(wan_model, str):
            wan_model = str(wan_model)
        if resolution is not None and not isinstance(resolution, str):
            resolution = str(resolution)
        if audio_url is not None and not isinstance(audio_url, str):
            audio_url = str(audio_url)
        if queue_id is not None and not isinstance(queue_id, str):
            queue_id = str(queue_id)
        if isinstance(queue_id, str):
            queue_id = queue_id.strip() or None

        try:
            video_time = int(data.get("video_time") or data.get("videoTime") or 0) or None
        except Exception:
            video_time = None

        audio = _parse_bool(data.get("audio"), default=True)
        try:
            seed = data.get("seed")
            if seed is not None:
                seed = int(seed)
        except Exception:
            seed = None

        enable_prompt_expansion = data.get("enable_prompt_expansion")
        multi_shots = data.get("multi_shots")

        if not image_url and not queue_id:
            self.set_status(400)
            return self.write({"error": "image_url required"})

        if not queue_id and not idea and not (video_prompt and video_prompt.strip()):
            self.set_status(400)
            return self.write({"error": "idea or video_prompt required"})

        if image_source_url and _is_remote_url(image_source_url) and not _is_remote_url(image_url):
            image_url = image_source_url

        events = []

        if queue_id:
            data["queue_id"] = queue_id

        def _run():
            return run_venice_a2e_wan_video(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + Wan video",
                image_url=image_url,
                venice_model=venice_model,
                use_cache=use_cache,
                video_prompt=video_prompt,
                audio_text=audio_text,
                audio_language=audio_language,
                video_time=video_time,
                negative_prompt=negative_prompt,
                wan_model=wan_model,
                resolution=resolution,
                audio=audio,
                audio_url=audio_url,
                task_id=queue_id,
                seed=seed,
                enable_prompt_expansion=enable_prompt_expansion,
                multi_shots=multi_shots,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            queue_id_from_events = queue_id
            if not queue_id_from_events and isinstance(events, list):
                for event in events:
                    if isinstance(event, dict):
                        data = event.get("data")
                        if isinstance(data, dict) and data.get("task_id"):
                            queue_id_from_events = str(data.get("task_id"))
                            break
            if queue_id_from_events:
                data["queue_id"] = queue_id_from_events
                try:
                    _store_venice_a2e_history(
                        "video",
                        data,
                        {
                            "video_prompt": video_prompt,
                            "audio_text": audio_text,
                            "queue_id": queue_id_from_events,
                            "events": events,
                        },
                        {"video_time": video_time},
                    )
                except Exception as history_exc:
                    print(f"[V+A2E] wan video history save failed: {history_exc}")
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "traceback": traceback.format_exc(),
                "queue_id": queue_id_from_events,
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] wan video step failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e wan video failed", "details": details, "events": events})

        if title:
            result["title"] = title.strip()
        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("video", data, result))
        except Exception as exc:
            print(f"[V+A2E] wan video cache failed: {exc}")
        _store_venice_a2e_history("video", data, result, {"video_time": video_time})
        try:
            video_url_result = result.get("video_url") if isinstance(result, dict) else None
            if video_url_result:
                title_base = (
                    (title.strip() if isinstance(title, str) else None)
                    or result.get("title")
                    or idea
                    or result.get("video_prompt")
                    or "Venice Wan video"
                )
                title = _sanitize_title(title_base)
                ldb.ensure_schema()
                ldb.add_video(video_url_result, title, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] wan video registration failed: {exc}")

        self.write(result)


class VeniceA2EVeoVideoHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_text = data.get("audio_text") or data.get("audioText")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel")
        aspect_ratio = data.get("aspect_ratio") or data.get("aspectRatio")
        veo_model = (
            data.get("veo_model")
            or data.get("veoModel")
            or data.get("model")
            or data.get("video_model")
            or data.get("videoModel")
        )
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if title is not None and not isinstance(title, str):
            title = str(title)
        if video_prompt is not None and not isinstance(video_prompt, str):
            video_prompt = str(video_prompt)
        if audio_text is not None and not isinstance(audio_text, str):
            audio_text = str(audio_text)
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)
        if aspect_ratio is not None and not isinstance(aspect_ratio, str):
            aspect_ratio = str(aspect_ratio)
        if veo_model is not None and not isinstance(veo_model, str):
            veo_model = str(veo_model)

        try:
            video_time = int(
                data.get("video_time")
                or data.get("videoTime")
                or data.get("seconds")
                or data.get("duration")
                or 0
            ) or None
        except Exception:
            video_time = None

        if not video_prompt and not idea:
            self.set_status(400)
            return self.write({"error": "idea or video_prompt required"})

        if not aspect_ratio or aspect_ratio not in {"9:16", "16:9"}:
            aspect_ratio = DEFAULT_VENICE_A2E_SETTINGS["veo_aspect_ratio"]

        if not video_time:
            video_time = int(DEFAULT_VENICE_A2E_SETTINGS["veo_seconds"])
        video_time = max(4, min(video_time, 12))

        model = normalize_video_model(veo_model, DEFAULT_VENICE_A2E_SETTINGS["veo_model"])
        if model not in {"veo3.1-fast", "veo3.1-pro", "veo3-fast", "veo3-pro"}:
            model = DEFAULT_VENICE_A2E_SETTINGS["veo_model"]

        events: list[dict[str, Any]] = []
        queue_id: str | None = None

        def _log(stage: str, message: str, payload: dict[str, Any] | None = None) -> None:
            entry = {
                "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "stage": stage,
                "message": message,
            }
            if payload:
                entry["data"] = payload
            events.append(entry)

        prompts: dict[str, Any] = {}
        _log("start", "Starting Venice + Veo video step.")

        if not video_prompt:
            _log("venice", "Generating prompts with Venice.")
            try:
                generator = VenicePromptGenerator(
                    template_dir=VENICE_A2E_TEMPLATE_DIR,
                    model=venice_model,
                    use_cache=use_cache,
                    cache_dir="cache/venice_prompts",
                )
                prompts = await run_blocking(lambda: generator.generate(idea=idea, audio_language=audio_language))
            except Exception as exc:
                details = {
                    "message": str(exc),
                    "type": type(exc).__name__,
                    "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                    "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                    "venice_model": os.getenv("VENICE_MODEL", ""),
                    "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                    "traceback": traceback.format_exc(),
                }
                print(f"[V+A2E] venice veo prompt failed: {details}")
                self.set_status(500)
                return self.write({"error": "venice prompt failed", "details": details, "events": events})

            if not title:
                title = str(prompts.get("title") or "").strip() or None
            if not video_prompt:
                video_prompt = str(prompts.get("video_prompt") or "").strip()
            if not audio_text:
                audio_text = str(prompts.get("audio_text") or "").strip() or None

        if not video_prompt:
            self.set_status(400)
            return self.write({"error": "video_prompt missing after prompt generation"})

        _log("venice", "Video prompt ready.", {"video_prompt": video_prompt})

        prompt = video_prompt.strip()
        if audio_text and audio_text.strip():
            lang_hint = str(audio_language or "").strip().lower()
            prefix = f"Dialogue ({lang_hint})" if lang_hint and lang_hint != "auto" else "Dialogue"
            prompt = f"{prompt}\n{prefix}: {audio_text.strip()}"

        short_title = title or _short_title_from_idea(idea) or "Veo video"
        title_clean = _sanitize_title(title or short_title)
        slug = _truncate_slug(_slugify(short_title), max_len=60) or "veo-video"
        hash_source = prompt or idea or title_clean
        prompt_hash = hashlib.sha1(hash_source.encode("utf-8")).hexdigest()[:8]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{slug}_{timestamp}_{prompt_hash}"
        output_dir = os.path.join(UPLOAD_FOLDER, "venice_a2e", base_name)
        output_path = os.path.join(output_dir, f"{base_name}.mp4")
        size = "720x1280" if aspect_ratio == "9:16" else "1280x720"

        def _mark_queue(job_id: str) -> None:
            nonlocal queue_id
            queue_id = str(job_id)
            _log("veo", "Video task queued.", {"queue_id": queue_id, "model": model})

        _log("veo", "Requesting Veo video.", {"model": model, "size": size, "seconds": video_time})

        try:
            def _run():
                os.makedirs(output_dir, exist_ok=True)
                return create_veo_video_and_download(
                    prompt=prompt,
                    model=model,
                    aspect_ratio=aspect_ratio,
                    output=output_path,
                    reference_url=None,
                    use_cache=use_cache,
                    size=size,
                    seconds=video_time,
                    on_job_created=_mark_queue,
                )

            output_path = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "veo_api_base": os.getenv("GRSAI_API_BASE", "") or os.getenv("VEO_API_BASE", ""),
                "veo_key_set": bool(os.getenv("GRSAI_API_KEY") or os.getenv("VEO_API_KEY")),
                "traceback": traceback.format_exc(),
                "requested": {"model": model, "size": size, "seconds": video_time},
            }
            if queue_id:
                data["queue_id"] = queue_id
                details["queue_id"] = queue_id
                try:
                    _store_venice_a2e_history(
                        "veo",
                        data,
                        {"video_prompt": video_prompt, "audio_text": audio_text, "queue_id": queue_id, "events": events},
                        {"video_time": video_time},
                    )
                except Exception as history_exc:
                    print(f"[V+A2E] veo history save failed: {history_exc}")
            if events:
                details["events"] = events
            print(f"[V+A2E] veo video failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice veo video failed", "details": details, "events": events})

        if not output_path or not os.path.exists(output_path):
            self.set_status(500)
            return self.write({"error": "generated video missing", "path": output_path})

        _log("veo", "Video ready.", {"video_url": output_path})
        result = {
            "idea": idea,
            "title": title_clean,
            "video_prompt": video_prompt,
            "audio_text": audio_text,
            "video_url": output_path,
            "model": model,
            "size": size,
            "seconds": video_time,
            "queue_id": queue_id,
            "events": events,
        }
        data["aspect_ratio"] = aspect_ratio
        if queue_id:
            data["queue_id"] = queue_id
        _store_venice_a2e_history("veo", data, result, {"video_time": video_time})
        try:
            ldb.ensure_schema()
            ldb.add_video(output_path, title_clean, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] veo video registration failed: {exc}")

        self.write(result)


class VeniceA2EWanStatusHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, task_id: str):
        task_id = str(task_id or "").strip()
        if not task_id:
            self.set_status(400)
            return self.write({"error": "task_id required"})
        client = A2EClient()
        if not client.api_key:
            self.set_status(500)
            return self.write({"error": "A2E_API_KEY is not configured"})
        try:
            payload = client._get(f"/api/v1/userWan25/{task_id}")
        except Exception as exc:
            self.set_status(502)
            return self.write({"error": "wan status failed", "details": str(exc)})
        self.write({"task_id": task_id, "payload": payload})


class VeniceA2EAudioHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        video_url = data.get("video_url") or data.get("videoUrl") or ""
        video_source_url = data.get("video_source_url") or data.get("videoSourceUrl")
        if not isinstance(video_url, str):
            video_url = str(video_url)
        video_url = video_url.strip()
        if video_source_url is not None and not isinstance(video_source_url, str):
            video_source_url = str(video_source_url)
        if video_source_url:
            video_source_url = video_source_url.strip()

        audio_url = data.get("audio_url") or data.get("audioUrl") or ""
        if not isinstance(audio_url, str):
            audio_url = str(audio_url)
        audio_url = audio_url.strip()

        audio_text = data.get("audio_text") or data.get("audioText")
        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if audio_text is not None and not isinstance(audio_text, str):
            audio_text = str(audio_text)
        if video_prompt is not None and not isinstance(video_prompt, str):
            video_prompt = str(video_prompt)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)

        try:
            video_time = int(data.get("video_time") or data.get("videoTime") or 0) or None
        except Exception:
            video_time = None

        if not video_url:
            self.set_status(400)
            return self.write({"error": "video_url required"})

        if video_source_url and _is_remote_url(video_source_url) and not _is_remote_url(video_url):
            video_url = video_source_url

        if (
            not idea
            and not audio_url
            and not ((audio_text and audio_text.strip()) and (video_prompt and video_prompt.strip()))
        ):
            self.set_status(400)
            return self.write({"error": "idea or audio_text/video_prompt required"})

        events = []

        def _run():
            return run_venice_a2e_audio(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + A2E audio",
                video_url=video_url,
                venice_model=venice_model,
                use_cache=use_cache,
                audio_text=audio_text,
                audio_url=audio_url or None,
                video_prompt=video_prompt,
                audio_language=audio_language,
                video_time=video_time,
                negative_prompt=negative_prompt,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "a2e_tts_endpoint": os.getenv("A2E_TTS_ENDPOINT", "").strip() or "/api/v1/video/send_tts",
                "a2e_tts_status_endpoint": os.getenv("A2E_TTS_STATUS_ENDPOINT", "").strip(),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] audio step failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e audio failed", "details": details, "events": events})

        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("audio", data, result))
        except Exception as exc:
            print(f"[V+A2E] audio cache failed: {exc}")
        if title:
            result["title"] = title.strip()
        _store_venice_a2e_history("audio", data, result, {"video_time": video_time})
        try:
            talking_url = result.get("talking_video_url") if isinstance(result, dict) else None
            if talking_url:
                title_base = (
                    (title.strip() if isinstance(title, str) else None)
                    or result.get("title")
                    or idea
                    or result.get("audio_text")
                    or "Venice A2E talking video"
                )
                title = _sanitize_title(title_base)
                ldb.ensure_schema()
                replaced = _replace_venice_a2e_video_record(result.get("video_url"), talking_url, title)
                if not replaced:
                    ldb.add_video(talking_url, title, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] talking video registration failed: {exc}")

        self.write(result)


class VeniceA2ERunHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        image_prompt = data.get("image_prompt") or data.get("imagePrompt")
        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_text = data.get("audio_text") or data.get("audioText")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel") or data.get("model")
        aspect_ratio = data.get("aspect_ratio") or data.get("aspectRatio")
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)
        if aspect_ratio is not None and not isinstance(aspect_ratio, str):
            aspect_ratio = str(aspect_ratio)
        if title is not None and not isinstance(title, str):
            title = str(title)

        try:
            video_time = int(data.get("video_time") or data.get("videoTime") or 0) or None
        except Exception:
            video_time = None
        try:
            width = int(data.get("width") or 0) or None
        except Exception:
            width = None
        try:
            height = int(data.get("height") or 0) or None
        except Exception:
            height = None

        if not idea and not (image_prompt and video_prompt and audio_text):
            self.set_status(400)
            return self.write({"error": "idea required when prompts are not provided"})

        events = []

        def _run():
            return run_venice_a2e_pipeline(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + A2E run",
                venice_model=venice_model,
                image_prompt=image_prompt,
                video_prompt=video_prompt,
                audio_text=audio_text,
                audio_language=audio_language,
                aspect_ratio=aspect_ratio,
                video_time=video_time,
                width=width,
                height=height,
                negative_prompt=negative_prompt,
                use_cache=use_cache,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] pipeline failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e failed", "details": details, "events": events})

        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("pipeline", data, result))
        except Exception as exc:
            print(f"[V+A2E] pipeline cache failed: {exc}")
        if title:
            result["title"] = title.strip()
        _store_venice_a2e_history("pipeline", data, result, {"video_time": video_time})
        try:
            if isinstance(result, dict):
                video_url_result = result.get("video_url")
                talking_url = result.get("talking_video_url")
                if video_url_result and not talking_url:
                    title_base = (
                        (title.strip() if isinstance(title, str) else None)
                        or result.get("title")
                        or idea
                        or result.get("video_prompt")
                        or "Venice A2E video"
                    )
                    title = _sanitize_title(title_base)
                    ldb.ensure_schema()
                    ldb.add_video(video_url_result, title, "venice_a2e")
                if talking_url:
                    title_base = (
                        (title.strip() if isinstance(title, str) else None)
                        or result.get("title")
                        or idea
                        or result.get("audio_text")
                        or "Venice A2E talking video"
                    )
                    title = _sanitize_title(title_base)
                    ldb.ensure_schema()
                    replaced = _replace_venice_a2e_video_record(result.get("video_url"), talking_url, title)
                    if not replaced:
                        ldb.add_video(talking_url, title, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] pipeline registration failed: {exc}")

        self.write(result)


class VeniceA2EWanRunHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        idea = data.get("idea") or data.get("prompt") or ""
        if not isinstance(idea, str):
            idea = str(idea)
        idea = idea.strip()

        title = data.get("title") or data.get("video_title") or data.get("videoTitle")
        image_prompt = data.get("image_prompt") or data.get("imagePrompt")
        video_prompt = data.get("video_prompt") or data.get("videoPrompt")
        audio_text = data.get("audio_text") or data.get("audioText")
        audio_language = data.get("audio_language") or data.get("audioLanguage")
        venice_model = data.get("venice_model") or data.get("veniceModel")
        aspect_ratio = data.get("aspect_ratio") or data.get("aspectRatio")
        negative_prompt = data.get("negative_prompt") or data.get("negativePrompt")
        wan_model = data.get("wan_model") or data.get("wanModel") or data.get("video_model")
        resolution = data.get("resolution") or data.get("video_size") or data.get("videoSize")
        audio_url = data.get("audio_url") or data.get("audioUrl")
        use_cache = _parse_bool(data.get("use_cache"), default=True)

        if audio_language is not None and not isinstance(audio_language, str):
            audio_language = str(audio_language)
        if venice_model is not None and not isinstance(venice_model, str):
            venice_model = str(venice_model)
        if aspect_ratio is not None and not isinstance(aspect_ratio, str):
            aspect_ratio = str(aspect_ratio)
        if title is not None and not isinstance(title, str):
            title = str(title)
        if wan_model is not None and not isinstance(wan_model, str):
            wan_model = str(wan_model)
        if resolution is not None and not isinstance(resolution, str):
            resolution = str(resolution)
        if audio_text is not None and not isinstance(audio_text, str):
            audio_text = str(audio_text)
        if audio_url is not None and not isinstance(audio_url, str):
            audio_url = str(audio_url)

        try:
            video_time = int(data.get("video_time") or data.get("videoTime") or 0) or None
        except Exception:
            video_time = None
        try:
            width = int(data.get("width") or 0) or None
        except Exception:
            width = None
        try:
            height = int(data.get("height") or 0) or None
        except Exception:
            height = None

        audio = _parse_bool(data.get("audio"), default=True)
        try:
            seed = data.get("seed")
            if seed is not None:
                seed = int(seed)
        except Exception:
            seed = None
        enable_prompt_expansion = data.get("enable_prompt_expansion")
        multi_shots = data.get("multi_shots")

        if not idea and not (image_prompt and video_prompt):
            self.set_status(400)
            return self.write({"error": "idea required when prompts are not provided"})

        events = []

        def _run():
            return run_venice_a2e_wan_pipeline(
                template_dir=VENICE_A2E_TEMPLATE_DIR,
                idea=idea or "Venice + Wan run",
                venice_model=venice_model,
                image_prompt=image_prompt,
                video_prompt=video_prompt,
                audio_text=audio_text,
                audio_language=audio_language,
                aspect_ratio=aspect_ratio,
                video_time=video_time,
                width=width,
                height=height,
                negative_prompt=negative_prompt,
                wan_model=wan_model,
                resolution=resolution,
                audio=audio,
                audio_url=audio_url,
                seed=seed,
                enable_prompt_expansion=enable_prompt_expansion,
                multi_shots=multi_shots,
                use_cache=use_cache,
                events=events,
            )

        try:
            result = await run_blocking(_run)
        except Exception as exc:
            details = {
                "message": str(exc),
                "type": type(exc).__name__,
                "venice_api_base": os.getenv("VENICE_API_BASE", ""),
                "venice_chat_endpoint": os.getenv("VENICE_CHAT_ENDPOINT", ""),
                "venice_model": os.getenv("VENICE_MODEL", ""),
                "venice_key_set": bool(os.getenv("VENICE_API_KEY")),
                "a2e_api_base": os.getenv("A2E_API_BASE", ""),
                "a2e_key_set": bool(os.getenv("A2E_API_KEY")),
                "a2e_poll_timeout": os.getenv("A2E_POLL_TIMEOUT_SECONDS", ""),
                "a2e_poll_interval": os.getenv("A2E_POLL_INTERVAL_SECONDS", ""),
                "a2e_poll_log_seconds": os.getenv("A2E_POLL_LOG_SECONDS", ""),
                "traceback": traceback.format_exc(),
            }
            if events:
                details["events"] = events
            print(f"[V+A2E] wan pipeline failed: {details}")
            self.set_status(500)
            return self.write({"error": "venice a2e wan failed", "details": details, "events": events})

        try:
            await run_blocking(lambda: _cache_venice_a2e_artifacts("pipeline", data, result))
        except Exception as exc:
            print(f"[V+A2E] wan pipeline cache failed: {exc}")
        if title:
            result["title"] = title.strip()
        _store_venice_a2e_history("pipeline", data, result, {"video_time": video_time})
        try:
            if isinstance(result, dict):
                video_url_result = result.get("video_url")
                if video_url_result:
                    title_base = (
                        (title.strip() if isinstance(title, str) else None)
                        or result.get("title")
                        or idea
                        or result.get("video_prompt")
                        or "Venice Wan video"
                    )
                    title = _sanitize_title(title_base)
                    ldb.ensure_schema()
                    ldb.add_video(video_url_result, title, "venice_a2e")
        except Exception as exc:
            print(f"[V+A2E] wan pipeline registration failed: {exc}")

        self.write(result)


class VeniceA2EHistoryHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self):
        ldb.ensure_schema()
        try:
            limit = int(self.get_argument("limit", default=20))
        except Exception:
            limit = 20
        limit = max(1, min(limit, 100))
        rows = ldb.list_venice_a2e_history(limit)
        items = [_serialize_venice_a2e_history_row(row) for row in rows]
        self.write({"items": items})


class VeniceA2EHistoryDetailHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, history_id):
        try:
            history_id_i = int(history_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        row = ldb.get_venice_a2e_history(history_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "not found"})
        self.write(_serialize_venice_a2e_history_row(row))


class PromptModerationHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        prompt = data.get("prompt") or ""
        if not isinstance(prompt, str) or not prompt.strip():
            self.set_status(400)
            return self.write({"error": "prompt required"})
        prompt = prompt.strip()

        model = str(data.get("model") or "sora-2").strip()
        size = str(data.get("size") or "").strip()
        try:
            seconds = int(data.get("seconds") or 0)
        except Exception:
            seconds = 0

        client = OpenAI()
        try:
            moderation = client.moderations.create(
                model=os.getenv("OPENAI_MODERATION_MODEL", "omni-moderation-latest"),
                input=prompt,
            )
        except Exception as exc:
            self.set_status(502)
            return self.write({"error": "moderation failed", "details": str(exc)})

        moderation_result = _extract_moderation_result(moderation)
        flagged = bool(moderation_result.get("flagged"))
        rewritten_prompt = None
        status = "allowed"
        if flagged:
            rewritten_prompt = _rewrite_prompt_for_moderation(client, prompt)
            status = "rewritten" if rewritten_prompt else "blocked"

        moderated_prompt = rewritten_prompt or prompt
        template_payload = {
            "original_prompt": prompt,
            "moderated_prompt": moderated_prompt,
            "status": status,
            "model": model,
            "size": size,
            "seconds": seconds,
            "timestamp": datetime.now().isoformat(),
            "moderation": moderation_result,
        }
        template_path, schema_path = _save_prompt_template(template_payload)

        self.write({
            "prompt": prompt,
            "moderated_prompt": moderated_prompt,
            "status": status,
            "flagged": flagged,
            "moderation": moderation_result,
            "template_path": template_path,
            "schema_path": schema_path,
        })


class VideoGenerateHandler(CorsMixin, tornado.web.RequestHandler):
    def post(self):
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        prompt = data.get("prompt") or ""
        if not isinstance(prompt, str) or not prompt.strip():
            self.set_status(400)
            return self.write({"error": "prompt required"})

        model = normalize_video_model(data.get("model"), "sora-2")
        provider = get_video_provider(model)

        size = str(data.get("size") or "1280x720").strip()
        legacy_size_map = {
            "1920x1080": "1792x1024",
            "1080x1920": "1024x1792",
            "1024x576": "1280x720",
        }
        size = legacy_size_map.get(size, size)
        if is_sora_model(model):
            supported_sizes = {"720x1280", "1280x720", "1024x1792", "1792x1024"}
            if size not in supported_sizes:
                size = "1280x720"
        else:
            if size not in {"720x1280", "1280x720"}:
                size = "1280x720"

        try:
            seconds = int(data.get("seconds") or 8)
        except Exception:
            seconds = 8

        if is_sora_model(model):
            allowed_seconds = (4, 8, 12)
            seconds = min(allowed_seconds, key=lambda v: abs(v - seconds))
        else:
            seconds = max(4, min(seconds, 12))

        input_image_path = data.get("input_image_path") or data.get("image_path")
        input_reference = None
        if input_image_path:
            try:
                resolved = Path(str(input_image_path)).resolve()
                upload_root = Path(UPLOAD_FOLDER).resolve()
                if upload_root not in resolved.parents and resolved != upload_root:
                    raise ValueError("input_image_path must live under the upload folder")
                if not resolved.exists():
                    raise FileNotFoundError(f"input image not found: {resolved}")
                if provider.reference_mode == "file":
                    input_reference = _prepare_image_reference(str(resolved), size)
                elif provider.reference_mode == "url":
                    input_reference = media_url_for_path(str(resolved))
                    if not input_reference:
                        raise ValueError("input image must be reachable via /media for Veo")
            except Exception as exc:
                self.set_status(400)
                return self.write({"error": "invalid input image", "details": str(exc)})

        use_cache = _parse_bool(data.get("use_cache"), default=True)
        title_input = data.get("title") or data.get("name") or "Generated video"
        if not isinstance(title_input, str):
            title_input = str(title_input)

        title_base = _sanitize_title(title_input)
        prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8]
        title = f"{title_base} {prompt_hash}"
        slug = _slugify(title_base)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{slug}_{timestamp}_{prompt_hash}"
        output_dir = os.path.join(UPLOAD_FOLDER, "generated", base_name)
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, f"{base_name}.mp4")

        try:
            output_path = provider.generate(VideoRequest(
                prompt=prompt.strip(),
                model=model,
                size=size,
                seconds=seconds,
                output=output_path,
                reference=input_reference,
                use_cache=use_cache,
            ))
        except Exception as exc:
            print("Video generation failed.")
            traceback.print_exc()
            self.set_status(500)
            return self.write({
                "error": "video generation failed",
                "details": str(exc),
                "requested": {"model": model, "size": size, "seconds": seconds},
            })

        if not output_path or not os.path.exists(output_path):
            self.set_status(500)
            return self.write({"error": "generated video missing", "path": output_path})

        if not media_url_for_path(output_path):
            dest_name = os.path.basename(output_path) or f"{slug}_{timestamp}_{prompt_hash}.mp4"
            dest_path = os.path.join(output_dir, dest_name)
            if os.path.abspath(output_path) != os.path.abspath(dest_path):
                shutil.copy2(output_path, dest_path)
            output_path = dest_path

        ldb.ensure_schema()
        with ldb.get_cursor() as cur:
            cur.execute("SELECT id FROM videos WHERE file_path = %s", (output_path,))
            row = cur.fetchone()
        if row:
            video_id = row[0]
        else:
            video_id = ldb.add_video(output_path, title, "generate")

        self.write({
            "video_id": video_id,
            "file_path": output_path,
            "media_url": media_url_for_path(output_path),
            "title": title,
            "model": model,
            "size": size,
            "seconds": seconds,
        })


class VideoTranslateHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except (ValueError, TypeError):
            self.set_status(400)
            return self.write({"error": "Expected translation options as a JSON object"})
        if not isinstance(data, dict):
            self.set_status(400)
            return self.write({"error": "Expected translation options as a JSON object"})
        translation_context = data.get("translationContext", data.get("notes", ""))
        if translation_context is None:
            translation_context = ""
        if not isinstance(translation_context, str):
            self.set_status(400)
            return self.write({"error": "Expected translation context as text"})
        raw_lang = data["language"] if "language" in data else (
            data["lang"] if "lang" in data else self.get_argument("lang", default="ja")
        )
        lang = require_subtitle_language(raw_lang)
        if "language" in data and "lang" in data and lang != require_subtitle_language(data["lang"]):
            raise SubtitleLanguageError("Conflicting subtitle-language choices")

        def parse_bool(value, default=True):
            if value is None:
                return default
            if isinstance(value, bool):
                return value
            value_str = str(value).strip().lower()
            if value_str in {"1", "true", "yes", "y", "on"}:
                return True
            if value_str in {"0", "false", "no", "n", "off"}:
                return False
            return default

        use_cache = parse_bool(
            data.get("use_cache", self.get_argument("use_cache", default=None)),
            default=True,
        )
        use_polished_raw = data.get("usePolishedSubtitles")
        if use_polished_raw is None:
            use_polished_raw = data.get("use_polished_subtitles")
        use_polished = _parse_bool(
            use_polished_raw,
            default=DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"],
        )
        publication_session_id = _parse_int_value(data.get("publicationSessionId") or data.get("session_id"))
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}
            file_path = row[0]
            file_path, error = _ensure_local_video_path(video_id_i, file_path)
            if not file_path:
                return 404, {"error": error or "video file missing"}

            input_file = preprocess_if_needed(file_path)
            base_name, _ = os.path.splitext(os.path.basename(input_file))
            output_folder = os.path.dirname(input_file)
            if use_polished:
                _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
            input_json, input_srt = find_latest_transcription_outputs(
                output_folder,
                base_name,
                use_polished=use_polished,
                publication_session_id=publication_session_id,
            )
            if not input_json or not input_srt or not os.path.exists(input_json) or not os.path.exists(input_srt):
                return 400, {"error": "transcription missing; run Transcribe first"}

            translations_base_dir = _publication_session_dir(output_folder, publication_session_id, create=True)
            translations_dir = os.path.join(translations_base_dir, "translations", lang)
            os.makedirs(translations_dir, exist_ok=True)
            traditional_json_path = None
            if lang == "ja":
                output_json_path = os.path.join(translations_dir, f"{base_name}_ja_furigana.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_ja_furigana.srt")
                output_ass_path = os.path.join(translations_dir, f"{base_name}_ja_furigana.ass")
            elif lang == "en":
                output_json_path = os.path.join(translations_dir, f"{base_name}_en.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_en.srt")
                output_ass_path = None
            elif lang == "ar":
                output_json_path = os.path.join(translations_dir, f"{base_name}_ar.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_ar.srt")
                output_ass_path = None
            elif lang == "vi":
                output_json_path = os.path.join(translations_dir, f"{base_name}_vi.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_vi.srt")
                output_ass_path = None
            elif lang == "ko":
                output_json_path = os.path.join(translations_dir, f"{base_name}_ko.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_ko.srt")
                output_ass_path = None
            elif lang == "es":
                output_json_path = os.path.join(translations_dir, f"{base_name}_es.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_es.srt")
                output_ass_path = None
            elif lang == "fr":
                output_json_path = os.path.join(translations_dir, f"{base_name}_fr.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_fr.srt")
                output_ass_path = None
            elif lang == "tr":
                output_json_path = os.path.join(translations_dir, f"{base_name}_tr.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_tr.srt")
                output_ass_path = None
            elif lang == "ru":
                output_json_path = os.path.join(translations_dir, f"{base_name}_ru.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_ru.srt")
                output_ass_path = None
            elif lang == "yue":
                output_json_path = os.path.join(translations_dir, f"{base_name}_yue.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_yue.srt")
                output_ass_path = None
            elif lang == "zh-Hant":
                output_json_path = os.path.join(translations_dir, f"{base_name}_zh_hant.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_zh_hant.srt")
                output_ass_path = None
            elif lang == "zh-Hans":
                output_json_path = os.path.join(translations_dir, f"{base_name}_zh_hans.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_zh_hans.srt")
                output_ass_path = None
                traditional_dir = os.path.join(translations_base_dir, "translations", "zh-Hant")
                traditional_json_path = os.path.join(traditional_dir, f"{base_name}_zh_hant.json")
            else:
                safe_lang = re.sub(r"[^A-Za-z0-9_-]", "_", lang)
                output_json_path = os.path.join(translations_dir, f"{base_name}_{safe_lang}.json")
                output_srt_path = os.path.join(translations_dir, f"{base_name}_{safe_lang}.srt")
                output_ass_path = None

            for path in (output_json_path, output_srt_path, output_ass_path):
                if path and os.path.exists(path):
                    os.remove(path)

            try:
                video_length = get_video_length(input_file)
                video_width, video_height = get_video_resolution(input_file)
                translator = SubtitlesTranslator(
                    _translation_openai_client(),
                    input_json_path=input_json,
                    input_sub_path=input_srt,
                    output_json_path=output_json_path,
                    output_sub_path=output_srt_path,
                    video_length=video_length,
                    video_width=video_width,
                    video_height=video_height,
                    use_cache=use_cache,
                    translation_context=translation_context,
                )
                json_items = []
                if lang == "ja":
                    ruby_items, plain_items, json_items = translator.process_japanese_furigana_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                    translator.save_translated_subtitles_to_ass_path(ruby_items, output_ass_path)
                elif lang == "en":
                    plain_items, json_items = translator.process_english_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "ar":
                    plain_items, json_items = translator.process_arabic_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "vi":
                    plain_items, json_items = translator.process_vietnamese_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "ko":
                    plain_items, json_items = translator.process_korean_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "es":
                    plain_items, json_items = translator.process_spanish_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "fr":
                    plain_items, json_items = translator.process_french_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "tr":
                    plain_items, json_items = translator.process_specified_language_translation("tr")
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "ru":
                    plain_items, json_items = translator.process_russian_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "yue":
                    plain_items, json_items = translator.process_cantonese_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "zh-Hant":
                    plain_items, json_items = translator.process_chinese_traditional_translation_single_pass()
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)
                elif lang == "zh-Hans":
                    traditional_items = None
                    if use_cache and traditional_json_path and os.path.exists(traditional_json_path):
                        try:
                            with open(traditional_json_path, "r", encoding="utf-8") as handle:
                                data = json.load(handle)
                            if isinstance(data, list):
                                traditional_items = data
                        except Exception:
                            traditional_items = None

                    if traditional_items is None:
                        plain_items, json_items = translator.process_chinese_traditional_translation_single_pass()
                        traditional_items = json_items
                    else:
                        plain_items = traditional_items
                        json_items = traditional_items

                    simplified_plain_items = convert_items_to_simplified(plain_items)
                    simplified_json_items = convert_items_to_simplified(json_items)
                    translator.save_translated_subtitles_to_json_path(simplified_json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(simplified_plain_items, output_srt_path)
                    json_items = simplified_json_items
                else:
                    plain_items, json_items = translator.process_specified_language_translation(lang)
                    translator.save_translated_subtitles_to_json_path(json_items, output_json_path)
                    translator.save_translated_subtitles_to_srt_path(plain_items, output_srt_path)

                status = "completed" if json_items else "empty"
                error_message = None
            except Exception as e:
                status = "failed"
                error_message = str(e)

            translation_id = ldb.add_subtitle_translation(
                video_id_i,
                lang,
                status,
                output_json_path if status != "failed" else None,
                output_srt_path if status != "failed" else None,
                output_ass_path if status != "failed" else None,
                error_message,
                publication_session_id=publication_session_id,
            )
            if status == "failed":
                return 500, {"error": "translation failed", "details": error_message, "id": translation_id}

            return 200, {
                "id": translation_id,
                "video_id": video_id_i,
                "publication_session_id": publication_session_id,
                "language_code": lang,
                "status": status,
                "output_json_path": output_json_path,
                "output_srt_path": output_srt_path,
                "output_ass_path": output_ass_path,
                "json_url": media_url_for_path(output_json_path),
                "srt_url": media_url_for_path(output_srt_path),
                "ass_url": media_url_for_path(output_ass_path),
                "preview_text": build_srt_preview_with_timestamps(output_srt_path),
                "error": error_message,
            }

        status, payload = await run_blocking(_run)
        if status != 200:
            self.set_status(status)
        self.write(payload)


class VideoTranslationsHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        rows = ldb.get_subtitle_translations_for_video(video_id_i)
        seen_languages = set()
        translations = []
        for row in rows:
            (
                translation_id,
                language_code,
                status,
                output_json_path,
                output_srt_path,
                output_ass_path,
                error,
                created_at,
            ) = row
            if language_code in seen_languages:
                continue
            seen_languages.add(language_code)
            translations.append({
                "id": translation_id,
                "video_id": video_id_i,
                "language_code": language_code,
                "status": status,
                "output_json_path": output_json_path,
                "output_srt_path": output_srt_path,
                "output_ass_path": output_ass_path,
                "json_url": media_url_for_path(output_json_path),
                "srt_url": media_url_for_path(output_srt_path),
                "ass_url": media_url_for_path(output_ass_path),
                "error": error,
                "created_at": created_at.isoformat() if created_at else None,
                "preview_text": build_srt_preview_with_timestamps(output_srt_path),
            })
        self.write({"translations": translations})


class VideoTranslationHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        lang = self.get_argument("lang", default=None)
        if not lang:
            self.set_status(400)
            return self.write({"error": "lang required"})
        lang = _normalize_translation_language(lang)
        if not lang:
            self.set_status(400)
            return self.write({"error": "unsupported lang"})
        ldb.ensure_schema()
        row = ldb.get_latest_subtitle_translation(video_id_i, lang)
        if not row and lang == "zh-Hant":
            row = ldb.get_latest_subtitle_translation(video_id_i, "zh")
        if not row:
            self.set_status(404)
            return self.write({"error": "translation not found"})
        (
            translation_id,
            language_code,
            status,
            output_json_path,
            output_srt_path,
            output_ass_path,
            error,
            created_at,
        ) = row
        self.write({
            "id": translation_id,
            "video_id": video_id_i,
            "language_code": language_code,
            "status": status,
            "output_json_path": output_json_path,
            "output_srt_path": output_srt_path,
            "output_ass_path": output_ass_path,
            "json_url": media_url_for_path(output_json_path),
            "srt_url": media_url_for_path(output_srt_path),
            "ass_url": media_url_for_path(output_ass_path),
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
            "preview_text": build_srt_preview_with_timestamps(output_srt_path),
        })

    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        lang = self.get_argument("lang", default=None)
        if not lang:
            self.set_status(400)
            return self.write({"error": "lang required"})
        lang = _normalize_translation_language(lang)
        if not lang:
            self.set_status(400)
            return self.write({"error": "unsupported lang"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        index_raw = data.get("index")
        text_raw = data.get("text")
        if index_raw is None or text_raw is None:
            self.set_status(400)
            return self.write({"error": "index and text required"})
        try:
            index = int(index_raw)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid index"})
        ldb.ensure_schema()
        row = ldb.get_latest_subtitle_translation(video_id_i, lang)
        if not row and lang == "zh-Hant":
            row = ldb.get_latest_subtitle_translation(video_id_i, "zh")
        if not row:
            self.set_status(404)
            return self.write({"error": "translation not found"})
        (
            _translation_id,
            _language_code,
            _status,
            output_json_path,
            output_srt_path,
            _output_ass_path,
            _error,
            _created_at,
        ) = row
        payload, items, container_key = _load_subtitle_payload(output_json_path)
        if index < 0 or index >= len(items):
            self.set_status(400)
            return self.write({"error": "index out of range"})
        item = items[index]
        text_key = _resolve_translation_text_key(lang, item)
        item[text_key] = str(text_raw)
        # Render annotations describe the previous text, in every language.
        # Let the normal renderer derive fresh tokens/readings for this edit.
        item.pop("tokens", None)
        item.pop("furigana_pairs", None)
        item.pop("ruby", None)
        _write_subtitle_payload(output_json_path, payload, items, container_key)
        if output_srt_path:
            _write_srt_from_items(items, output_srt_path, text_key=text_key)
        self.write({"status": "ok", "index": index, "text": item.get(text_key, "")})


class VideoSubtitleBurnHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        publication_session_id = _parse_int_value(
            self.get_argument("publicationSessionId", default=None)
            or self.get_argument("session_id", default=None)
        )

        ldb.ensure_schema()
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})
        row = _get_latest_subtitle_burn_with_recovery(video_id_i, publication_session_id)
        if not row:
            self.set_status(404)
            return self.write({"error": "burn not found"})
        burn_id, status, output_path, progress, config, error, created_at = row
        self.write({
            "id": burn_id,
            "video_id": video_id_i,
            "status": status,
            "output_path": output_path,
            "output_url": media_url_for_path(output_path),
            "progress": progress,
            "config": config,
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
        })

    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}
        publication_session_id = _parse_int_value(data.get("publicationSessionId") or data.get("session_id"))
        use_polished_raw = data.get("usePolishedSubtitles")
        if use_polished_raw is None:
            use_polished_raw = data.get("use_polished_subtitles")
        use_polished = _parse_bool(
            use_polished_raw,
            default=DEFAULT_PUBLISH_OPTIONS["usePolishedSubtitles"],
        )
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        cancel_requested = _parse_bool(data.get("cancel") or data.get("stop") or data.get("abort"), default=False)
        if cancel_requested:
            ldb.ensure_schema()
            row = _get_latest_subtitle_burn_with_recovery(video_id_i, publication_session_id)
            if not row:
                return self.write({"status": "no_active"})
            burn_id, status, _output_path, _progress, _config, error, _created_at = row
            if status == "processing":
                ldb.finalize_subtitle_burn(burn_id, "failed", None, "Cancelled by user", progress=0)
                return self.write({"id": burn_id, "video_id": video_id_i, "status": "cancelled"})
            return self.write({"id": burn_id, "video_id": video_id_i, "status": status, "error": error})

        layout_config = _sanitize_burn_layout(data.get("layout") or data.get("slots") or data)
        burn_languages_payload = (
            data.get("translationLanguages")
            or data.get("translation_languages")
            or data.get("languages")
        )
        if burn_languages_payload is not None:
            layout_config = _burn_layout_for_languages(layout_config, burn_languages_payload)
        logo_payload = data.get("logo")
        logo_config = None
        if isinstance(logo_payload, dict):
            logo_config = _sanitize_logo_settings(logo_payload)
            if "enabled" not in logo_payload and logo_config.get("logoPath"):
                logo_config["enabled"] = True
        elif _parse_bool(logo_payload, default=False):
            logo_config = _load_logo_settings_setting()
            logo_config["enabled"] = True
        burn_subtitles_raw = data.get("burnSubtitles")
        if burn_subtitles_raw is None:
            burn_subtitles_raw = data.get("burn_subtitles")
        burn_subtitles_requested = _parse_bool(burn_subtitles_raw, default=True)
        logo_requested = _logo_overlay_enabled(logo_config)
        portrait_config = sanitize_portrait_blurfill(layout_config.get("portraitBlurFill"))
        portrait_requested = is_portrait_blurfill_enabled(portrait_config)
        publish_category = str(data.get("publishCategory") or data.get("publish_category") or "").strip().lower()
        linked_font_scale = None
        if publish_category == "lalachan" or (
            not publish_category and portrait_requested and portrait_config.get("mode") == "lalachan"
        ):
            linked_font_scale = layout_config.get("fontScale", 1.0)
        slots_config = layout_config.get("slots") or []
        romaji_enabled = bool(layout_config.get("romajiEnabled", True))
        pinyin_enabled = bool(layout_config.get("pinyinEnabled", True))

        ldb.ensure_schema()
        with ldb.get_cursor() as cur:
            cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
            row = cur.fetchone()
        if not row:
            self.set_status(404)
            return self.write({"error": "video not found"})
        video_path = row[0]
        video_path, error = _ensure_local_video_path(video_id_i, video_path)
        if not video_path:
            self.set_status(404)
            return self.write({"error": error or "video file missing"})
        if portrait_requested:
            portrait_config, portrait_skip_reason = resolve_portrait_blurfill_for_source(video_path, portrait_config)
            portrait_requested = is_portrait_blurfill_enabled(portrait_config)
            layout_config["portraitBlurFill"] = portrait_config
            if portrait_skip_reason:
                layout_config["portraitBlurFillSkipReason"] = portrait_skip_reason
                print(portrait_skip_reason)

        output_folder = os.path.dirname(video_path)
        base_name = os.path.splitext(os.path.basename(video_path))[0]
        session_output_folder = _publication_session_dir(output_folder, publication_session_id, create=True)
        speaker_output_dir = os.path.join(session_output_folder, "burn")
        session_suffix = f"_session_{publication_session_id}" if publication_session_id else ""
        portrait_source_path = os.path.join(session_output_folder, f"{base_name}{session_suffix}_portrait_blurfill.mp4")

        def _prepare_burn_source_path() -> str:
            if not portrait_requested:
                return video_path
            if os.path.exists(portrait_source_path):
                try:
                    if os.path.getmtime(portrait_source_path) >= os.path.getmtime(video_path):
                        return portrait_source_path
                except Exception:
                    pass
            return apply_portrait_blurfill(video_path, portrait_source_path, portrait_config)

        def _active_burn_payload_if_processing():
            existing_burn = _get_latest_subtitle_burn_with_recovery(video_id_i, publication_session_id)
            if not existing_burn:
                return None
            existing_id, existing_status, existing_output_path, existing_progress, existing_config, existing_error, existing_created_at = existing_burn
            if existing_status != "processing" or not _is_burn_future_active(existing_id):
                return None
            return {
                "id": existing_id,
                "video_id": video_id_i,
                "status": "processing",
                "output_path": existing_output_path,
                "output_url": media_url_for_path(existing_output_path),
                "progress": existing_progress,
                "config": existing_config,
                "error": existing_error,
                "created_at": existing_created_at.isoformat() if existing_created_at else None,
            }

        def _start_processed_only_output(reason: str):
            active_payload = _active_burn_payload_if_processing()
            if active_payload:
                return active_payload

            burn_config = dict(layout_config)
            burn_config["burnSubtitles"] = False
            burn_config["logoOnly"] = logo_requested
            burn_config["portraitOnly"] = portrait_requested and not logo_requested
            burn_config["logoOnlyReason"] = reason
            burn_config["usePolishedSubtitles"] = use_polished
            burn_config["publicationSessionId"] = publication_session_id
            burn_config["portraitBlurFill"] = portrait_config
            if logo_requested:
                burn_config["logo"] = {
                    "logoPath": logo_config.get("logoPath"),
                    "heightRatio": logo_config.get("heightRatio"),
                    "position": logo_config.get("position"),
                    "bgOpacity": logo_config.get("bgOpacity"),
                    "bgShape": logo_config.get("bgShape"),
                    "enabled": logo_config.get("enabled"),
                }
            output_suffix = "_portrait_logo" if portrait_requested and logo_requested else "_logo" if logo_requested else "_portrait"
            processed_output = os.path.join(session_output_folder, f"{base_name}{session_suffix}{output_suffix}.mp4")
            burn_id = ldb.add_subtitle_burn(
                video_id_i,
                "processing",
                None,
                burn_config,
                None,
                progress=0,
                publication_session_id=publication_session_id,
            )

            def _run_logo_only() -> None:
                try:
                    ldb.update_subtitle_burn_progress(burn_id, 10)
                    source_path = _prepare_burn_source_path()
                    ldb.update_subtitle_burn_progress(burn_id, 55 if logo_requested else 90)
                    final_output = source_path
                    if logo_requested:
                        overlay_logo_on_video(
                            source_path,
                            logo_config.get("logoPath"),
                            processed_output,
                            height_ratio=logo_config.get("heightRatio", DEFAULT_LOGO_SETTINGS.get("heightRatio", 0.1)),
                            position=logo_config.get("position", DEFAULT_LOGO_SETTINGS.get("position", "top-left")),
                            bg_opacity=logo_config.get("bgOpacity", DEFAULT_LOGO_SETTINGS.get("bgOpacity", 0.5)),
                            bg_shape=logo_config.get("bgShape", DEFAULT_LOGO_SETTINGS.get("bgShape", "circle")),
                        )
                        final_output = processed_output
                    elif portrait_requested:
                        shutil.copy2(source_path, processed_output)
                        final_output = processed_output
                    _finalize_subtitle_burn_reliably(
                        burn_id,
                        "completed",
                        final_output,
                        None,
                        progress=100,
                    )
                except Exception as exc:
                    _finalize_subtitle_burn_reliably(
                        burn_id,
                        "failed",
                        None,
                        str(exc),
                        progress=0,
                    )

            future = BURN_EXECUTOR.submit(_run_logo_only)
            _track_active_burn_future(burn_id, future)
            return {
                "id": burn_id,
                "video_id": video_id_i,
                "publication_session_id": publication_session_id,
                "status": "processing",
                "progress": 0,
                "detail": reason,
            }

        if (logo_requested or portrait_requested) and not burn_subtitles_requested:
            detail = "logo-only overlay; subtitles disabled" if logo_requested else "portrait blur-fill; subtitles disabled"
            return self.write(_start_processed_only_output(detail))

        if use_polished:
            _ensure_global_polished_subtitles(video_id_i, output_folder, base_name)
        input_json, _input_srt = find_latest_transcription_outputs(
            output_folder,
            base_name,
            use_polished=use_polished,
            publication_session_id=publication_session_id,
        )
        if input_json and os.path.exists(input_json):
            _payload, items, _container_key = _load_subtitle_payload(input_json)
            # Correction preserves rejected cues with empty text for timing audit.
            # Treat those like an empty transcript, without deleting the audit cues.
            if all(
                isinstance(item, dict) and not str(item.get("text") or "").strip()
                for item in items
            ):
                if logo_requested or portrait_requested:
                    detail = "processed output; no subtitles to burn"
                    return self.write(_start_processed_only_output(detail))
                burn_id = ldb.add_subtitle_burn(
                    video_id_i,
                    "skipped",
                    None,
                    layout_config,
                    "no subtitles to burn",
                    progress=0,
                    publication_session_id=publication_session_id,
                )
                return self.write({
                    "id": burn_id,
                    "video_id": video_id_i,
                    "status": "skipped",
                    "error": "no subtitles to burn",
                })
        transcription_row = None
        if use_polished:
            transcription_row = _get_latest_global_transcription(video_id_i, "polished")
        if not transcription_row:
            transcription_row = ldb.get_latest_transcription(
                video_id_i,
                publication_session_id=publication_session_id,
                language_code="mixed",
            )
        if not transcription_row and publication_session_id:
            transcription_row = ldb.get_latest_transcription(video_id_i, language_code="mixed")
        speaker_map: dict[tuple[str, str], str] = {}
        if transcription_row:
            transcription_json_path = transcription_row[3]
            speaker_map = _build_transcription_language_map(transcription_json_path)

        font_bold = bool(layout_config.get("fontBold", DEFAULT_BURN_LAYOUT.get("fontBold", True)))
        font_color = layout_config.get("fontColor", DEFAULT_BURN_LAYOUT.get("fontColor", "#FFFFFF"))
        outline_bold = bool(layout_config.get("outlineBold", DEFAULT_BURN_LAYOUT.get("outlineBold", True)))
        outline_color = layout_config.get("outlineColor", DEFAULT_BURN_LAYOUT.get("outlineColor", "#000000"))

        assignments: list[BurnSlotConfig] = []
        for slot in slots_config:
            if not isinstance(slot, dict):
                continue
            language = slot.get("language")
            slot_id = int(slot.get("slot") or 0)
            romaji = slot.get("romaji") if isinstance(slot.get("romaji"), bool) else True
            pinyin = slot.get("pinyin") if isinstance(slot.get("pinyin"), bool) else True
            ipa = slot.get("ipa") if isinstance(slot.get("ipa"), bool) else False
            jyutping = slot.get("jyutping") if isinstance(slot.get("jyutping"), bool) else False
            romaja = slot.get("romaja") if isinstance(slot.get("romaja"), bool) else False
            arabic_translit = slot.get("arabicTranslit") if isinstance(slot.get("arabicTranslit"), bool) else False
            try:
                font_scale = float(slot.get("fontScale", 1.0))
            except Exception:
                font_scale = 1.0
            font_scale = min(max(font_scale, 0.6), 2.5)
            if not language or slot_id <= 0:
                continue

            lang = _normalize_translation_language(language)
            if not lang:
                continue

            translation_row = ldb.get_latest_subtitle_translation(
                video_id_i,
                lang,
                publication_session_id=publication_session_id,
            )
            if not translation_row and not publication_session_id:
                translation_row = ldb.get_latest_subtitle_translation(video_id_i, lang)
            if not translation_row and lang == "zh-Hant":
                translation_row = ldb.get_latest_subtitle_translation(
                    video_id_i,
                    "zh",
                    publication_session_id=publication_session_id,
                )
                if not translation_row and not publication_session_id:
                    translation_row = ldb.get_latest_subtitle_translation(video_id_i, "zh")
            if not translation_row:
                self.set_status(400)
                return self.write({"error": f"translation missing for {lang}"})
            _, _, status, output_json_path, _, _, error, _ = translation_row
            if status != "completed" or not output_json_path or not os.path.exists(output_json_path):
                self.set_status(400)
                return self.write({"error": f"translation not ready for {lang}", "details": error})

            if lang in {"zh-Hant", "zh-Hans"}:
                text_key = "zh"
            else:
                text_key = lang

            palette = load_grammar_palette(lang)
            auto_ruby = lang == "ja"
            speaker_json_path = _prepare_speaker_json(
                output_json_path,
                speaker_output_dir,
                lang,
                text_key,
                speaker_map,
            )
            assignments.append(
                BurnSlotConfig(
                    slot_id=slot_id,
                    language=lang,
                    json_path=speaker_json_path,
                    text_key=text_key,
                    ruby_key="ruby" if lang == "ja" else None,
                    palette=palette,
                    auto_ruby=auto_ruby,
                    strip_kana=lang == "ja",
                    font_scale=font_scale,
                    font_bold=font_bold,
                    font_color=font_color,
                    outline_bold=outline_bold,
                    outline_color=outline_color,
                    kana_romaji=romaji and lang == "ja",
                    pinyin=pinyin and lang in {"zh", "zh-Hant", "zh-Hans"},
                    ipa=ipa and lang in {"en", "fr"},
                    jyutping=jyutping and lang == "yue",
                    korean_romaja=romaja and lang == "ko",
                    arabic_translit=arabic_translit and lang == "ar",
                )
            )

        if not assignments:
            if logo_requested or portrait_requested:
                return self.write(_start_processed_only_output("processed output; no valid subtitle slots configured"))
            self.set_status(400)
            return self.write({"error": "no valid subtitle slots configured"})

        burn_suffix = "_portrait_subtitles" if portrait_requested else "_subtitles"
        temp_output = os.path.join(session_output_folder, f"{base_name}{session_suffix}{burn_suffix}_render.avi")
        output_path = os.path.join(session_output_folder, f"{base_name}{session_suffix}{burn_suffix}.mp4")
        height_ratio = layout_config.get("heightRatio", DEFAULT_BURN_LAYOUT.get("heightRatio", 0.5))
        rows = layout_config.get("rows", DEFAULT_BURN_LAYOUT.get("rows", 4))
        cols = layout_config.get("cols", DEFAULT_BURN_LAYOUT.get("cols", 1))
        lift_ratio = layout_config.get("liftRatio", DEFAULT_BURN_LAYOUT.get("liftRatio", 0.1))
        lift_slots = layout_config.get("liftSlots", DEFAULT_BURN_LAYOUT.get("liftSlots", 0))
        ruby_spacing = layout_config.get("rubySpacing", DEFAULT_BURN_LAYOUT.get("rubySpacing", 0.1))

        burn_config = dict(layout_config)
        if linked_font_scale is not None:
            burn_config["linkedFontScale"] = linked_font_scale
        burn_config["usePolishedSubtitles"] = use_polished
        burn_config["publicationSessionId"] = publication_session_id
        if logo_config:
            burn_config["logo"] = {
                "logoPath": logo_config.get("logoPath"),
                "heightRatio": logo_config.get("heightRatio"),
                "position": logo_config.get("position"),
                "bgOpacity": logo_config.get("bgOpacity"),
                "bgShape": logo_config.get("bgShape"),
                "enabled": logo_config.get("enabled"),
            }

        existing_burn = _get_latest_subtitle_burn_with_recovery(video_id_i, publication_session_id)
        if existing_burn:
            existing_id, existing_status, existing_output_path, existing_progress, existing_config, existing_error, existing_created_at = existing_burn
            if existing_status == "processing" and _is_burn_future_active(existing_id):
                return self.write({
                    "id": existing_id,
                    "video_id": video_id_i,
                    "status": "processing",
                    "output_path": existing_output_path,
                    "output_url": media_url_for_path(existing_output_path),
                    "progress": existing_progress,
                    "config": existing_config,
                    "error": existing_error,
                    "created_at": existing_created_at.isoformat() if existing_created_at else None,
                })

        burn_id = ldb.add_subtitle_burn(
            video_id_i,
            "processing",
            None,
            burn_config,
            None,
            progress=0,
            publication_session_id=publication_session_id,
        )

        def _update_progress(value: int) -> None:
            try:
                ldb.update_subtitle_burn_progress(burn_id, value)
            except Exception:
                pass

        def _run_burn() -> None:
            status = "completed"
            error_message = None
            try:
                source_video_path = _prepare_burn_source_path()
                burn_video_with_slots(
                    source_video_path,
                    temp_output,
                    assignments,
                    height_ratio=height_ratio,
                    rows=rows,
                    cols=cols,
                    lift_slots=lift_slots,
                    lift_ratio=lift_ratio,
                    ruby_spacing=ruby_spacing,
                    progress_callback=_update_progress,
                    linked_font_scale=linked_font_scale,
                )
                mux_audio(temp_output, source_video_path, output_path)
                final_output = output_path
                if logo_config and logo_config.get("enabled") and logo_config.get("logoPath"):
                    logo_path = logo_config.get("logoPath")
                    logo_output = os.path.join(session_output_folder, f"{base_name}{session_suffix}{burn_suffix}_logo.mp4")
                    try:
                        overlay_logo_on_video(
                            output_path,
                            logo_path,
                            logo_output,
                            height_ratio=logo_config.get("heightRatio", DEFAULT_LOGO_SETTINGS.get("heightRatio", 0.1)),
                            position=logo_config.get("position", DEFAULT_LOGO_SETTINGS.get("position", "top-left")),
                            bg_opacity=logo_config.get("bgOpacity", DEFAULT_LOGO_SETTINGS.get("bgOpacity", 0.5)),
                            bg_shape=logo_config.get("bgShape", DEFAULT_LOGO_SETTINGS.get("bgShape", "circle")),
                        )
                        final_output = logo_output
                    except Exception as exc:
                        print(f"Logo overlay failed: {exc}")
            except Exception as exc:
                status = "failed"
                error_message = str(exc)
            finally:
                if os.path.exists(temp_output):
                    try:
                        os.remove(temp_output)
                    except Exception:
                        pass
            if status == "completed":
                _finalize_subtitle_burn_reliably(
                    burn_id,
                    status,
                    final_output,
                    None,
                    progress=100,
                )
            else:
                _finalize_subtitle_burn_reliably(
                    burn_id,
                    status,
                    None,
                    error_message,
                    progress=0,
                )

        future = BURN_EXECUTOR.submit(_run_burn)
        _track_active_burn_future(burn_id, future)

        created_at = None
        try:
            latest = ldb.get_latest_subtitle_burn(video_id_i, publication_session_id=publication_session_id)
            if latest and latest[0] == burn_id:
                created_at = latest[-1]
        except Exception:
            created_at = None

        self.write({
            "id": burn_id,
            "video_id": video_id_i,
            "publication_session_id": publication_session_id,
            "status": "processing",
            "progress": 0,
            "output_path": None,
            "output_url": None,
            "config": layout_config,
            "created_at": created_at.isoformat() if created_at else None,
        })


_VIDEO_PROCESS_PROGRESS = PipelineProgress()


class VideoProcessHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            data = {}

        def parse_bool(value: object | None) -> bool:
            if value is None:
                return False
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}

        steps_raw = data.get("steps")
        if isinstance(steps_raw, (list, tuple)):
            selected_steps = {str(step).lower() for step in steps_raw}
        else:
            selected_steps = set()

        auto_correct_prompt = str(
            data.get("autoCorrectPrompt")
            or data.get("auto_correct_prompt")
            or ""
        ).strip()
        auto_correct_subtitles = (
            parse_bool(data.get("autoCorrectSubtitles") or data.get("auto_correct_subtitles"))
            and bool(auto_correct_prompt)
        )
        if auto_correct_subtitles:
            selected_steps.add("polish")

        def wants(step: str) -> bool:
            return not selected_steps or step in selected_steps

        # Only run Whisper for the full default pipeline or when transcription
        # is explicitly requested. Downstream steps can reuse existing subtitle
        # artifacts; forcing transcription here can overwrite corrected
        # subtitles and race with video preprocessing.
        needs_transcribe = wants("transcribe")
        logo_payload = data.get("logo")
        logo_config = None
        if isinstance(logo_payload, dict):
            logo_config = _sanitize_logo_settings(logo_payload)
            if "enabled" not in logo_payload and logo_config.get("logoPath"):
                logo_config["enabled"] = True
        elif _parse_bool(logo_payload, default=False):
            logo_config = _load_logo_settings_setting()
            logo_config["enabled"] = True
        needs_caption = wants("caption")
        needs_cover = wants("cover") or any(wants(f"metadata_{lang}") for lang in METADATA_TEMPLATE_MAP)

        translation_languages = (
            subtitle_languages_from_options(data)
            if "translation_languages" in data or "translationLanguages" in data
            else _load_translation_languages_setting()
        )
        notes = data.get("notes") or data.get("custom_notes") or ""
        polish_notes = auto_correct_prompt or data.get("polish_notes") or data.get("subtitle_notes")
        if polish_notes is None:
            polish_notes = _load_subtitle_polish_setting().get("notes", "")
        polish_notes = _sanitize_subtitle_polish({"notes": polish_notes}).get("notes", "")
        video_row = _get_video_row(video_id_i)
        if not video_row:
            self.set_status(404)
            return self.write({"error": "video not found"})
        process_options = _sanitize_publish_options({
            **data,
            "translationLanguages": translation_languages,
        })
        burn_layout = _burn_layout_for_languages(
            process_options.get("burnLayout") or _burn_layout_payload_from_request(data),
            translation_languages,
        )
        if isinstance(burn_layout, dict):
            resolved_burn_layout, _portrait_skip_reason = _resolve_portrait_blurfill_for_video(
                video_id_i,
                burn_layout,
            )
            burn_layout = resolved_burn_layout
            process_options["burnLayout"] = burn_layout
        use_polished_subtitles = bool(process_options.get("usePolishedSubtitles", False)) or auto_correct_subtitles
        burn_subtitles_requested = bool(process_options.get("burnSubtitles", True))
        needs_translate = wants("translate") or (wants("burn") and burn_subtitles_requested)
        try:
            publication_session_id = _ensure_publication_session_for_options(
                video_id_i,
                process_options,
                title=f"Pipeline {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            )
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        progress_key = (video_id_i, publication_session_id)
        operation_id = data.get("operationId")
        if operation_id is not None and (
            not isinstance(operation_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", operation_id)
        ):
            self.set_status(400)
            return self.write({"error": "invalid preparation operation id"})
        if not _VIDEO_PROCESS_PROGRESS.start(progress_key, operation_id):
            self.set_status(409)
            return self.write({"error": "This video is already processing. Check its status before retrying."})

        async def run_pipeline():
            statuses: dict[str, dict] = {}

            async def call_json(
                method: str,
                path: str,
                payload: dict | None = None,
                *,
                retry_transient_http: bool = False,
            ):
                url = f"http://127.0.0.1:{PORT}{path}"
                if payload is None:
                    if method.upper() in ("POST", "PUT", "PATCH"):
                        body = b"{}"
                        headers = {"Content-Type": "application/json"}
                    else:
                        body = None
                        headers = None
                else:
                    body = json.dumps(payload).encode("utf-8")
                    headers = {"Content-Type": "application/json"}
                request = tornado.httpclient.HTTPRequest(
                    url=url,
                    method=method,
                    body=body,
                    headers=headers,
                    connect_timeout=120,
                    request_timeout=7200,
                )
                last_error = None
                response = None
                for attempt in range(1, 4):
                    try:
                        response = await tornado.httpclient.AsyncHTTPClient().fetch(request, raise_error=False)
                        if (
                            retry_transient_http
                            and response.code in {408, 425, 429, 500, 502, 503, 504}
                            and attempt < 3
                        ):
                            print(
                                f"Transient local process response ({path}) "
                                f"status {response.code}; retrying attempt {attempt + 1}"
                            )
                            await gen.sleep(2 * attempt)
                            continue
                        break
                    except tornado.httpclient.HTTPError as exc:
                        last_error = exc
                    except Exception as exc:
                        last_error = exc
                    if attempt < 3:
                        print(f"Local process API call failed ({path}) attempt {attempt}: {last_error}")
                        await gen.sleep(2 * attempt)
                if response is None:
                    return 599, {"error": f"local API request failed: {last_error}"}
                try:
                    data_out = json.loads(response.body or b"{}")
                except Exception:
                    data_out = {}
                return response.code, data_out

            async def mark(step: str, status: str, detail: str | None = None):
                statuses[step] = {"status": status, "detail": detail}
                _VIDEO_PROCESS_PROGRESS.step(progress_key, step, status, detail)

            if wants("keyframes"):
                await mark("keyframes", "working", "Extracting")
                code, payload = await call_json("POST", f"/api/videos/{video_id_i}/keyframes")
                if code >= 400:
                    await mark("keyframes", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "keyframes failed"
                await mark("keyframes", "done", "Completed")
            else:
                await mark("keyframes", "skipped", "Skipped")

            if needs_caption:
                await mark("caption", "working", "Captioning")
                code, payload = await call_json("POST", f"/api/videos/{video_id_i}/caption")
                if code >= 400:
                    await mark("caption", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "caption failed"
                await mark("caption", "done", "Completed")
            else:
                await mark("caption", "skipped", "Skipped")

            if needs_transcribe:
                await mark("transcribe", "working", "Transcribing")
                code, payload = await call_json("POST", f"/api/videos/{video_id_i}/transcribe")
                if code >= 400:
                    await mark("transcribe", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "transcription failed"
                await mark("transcribe", "done", "Completed")
            else:
                await mark("transcribe", "skipped", "Skipped")

            if wants("polish"):
                await mark("polish", "working", "Polishing")
                code, payload = await call_json(
                    "POST",
                    f"/api/videos/{video_id_i}/polish-subtitles",
                    {
                        "notes": polish_notes,
                        "sourceVariant": "polished",
                    },
                )
                if code >= 400:
                    await mark("polish", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "polish failed"
                await mark("polish", "done", "Completed")
            else:
                await mark("polish", "skipped", "Skipped")

            if needs_translate:
                if not translation_languages:
                    await mark("translate", "skipped", "No languages selected")
                else:
                    await mark("translate", "working", "Translating")
                    for lang in translation_languages:
                        code, payload = await call_json(
                            "POST",
                            f"/api/videos/{video_id_i}/translate",
                            {
                                "language": lang,
                                "use_cache": True,
                                "usePolishedSubtitles": use_polished_subtitles,
                                "publicationSessionId": publication_session_id,
                                "translationContext": notes or (
                                    polish_notes if auto_correct_subtitles else
                                    data.get("polish_notes") or data.get("subtitle_notes") or ""
                                ),
                            },
                            retry_transient_http=True,
                        )
                        if code >= 400:
                            await mark(
                                "translate",
                                "error",
                                payload.get("error") or payload.get("details") or f"Failed: {lang}",
                            )
                            return False, statuses, "translation failed"
                    await mark("translate", "done", "Completed")
            else:
                await mark("translate", "skipped", "Skipped")

            if wants("burn"):
                portrait_requested_for_burn = is_portrait_blurfill_enabled(
                    (burn_layout.get("portraitBlurFill") if isinstance(burn_layout, dict) else None)
                )
                if burn_subtitles_requested:
                    burn_detail = "Burning subtitles"
                elif portrait_requested_for_burn:
                    burn_detail = "Making portrait video"
                else:
                    burn_detail = "Burning logo"
                await mark("burn", "working", burn_detail)
                burn_payload = {
                    "layout": burn_layout,
                    "translationLanguages": translation_languages,
                    "usePolishedSubtitles": use_polished_subtitles,
                    "burnSubtitles": burn_subtitles_requested,
                    "publicationSessionId": publication_session_id,
                    "publishCategory": process_options.get("publishCategory"),
                }
                if logo_config and logo_config.get("enabled") and logo_config.get("logoPath"):
                    burn_payload["logo"] = logo_config
                code, payload = await call_json(
                    "POST",
                    f"/api/videos/{video_id_i}/burn-subtitles",
                    burn_payload,
                )
                if code >= 400:
                    await mark("burn", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "burn failed"

                while True:
                    await gen.sleep(2)
                    status_path = f"/api/videos/{video_id_i}/burn-subtitles"
                    if publication_session_id:
                        status_path += f"?publicationSessionId={publication_session_id}"
                    code, status_payload = await call_json("GET", status_path)
                    if code >= 400:
                        await mark("burn", "error", status_payload.get("error") or "Failed")
                        return False, statuses, "burn failed"
                    burn_status = str(status_payload.get("status") or "").lower()
                    if burn_status == "processing":
                        continue
                    if burn_status == "completed":
                        await mark("burn", "done", "Completed")
                        break
                    if burn_status in {"skipped", "not_configured", "empty", "no_subtitles"}:
                        await mark("burn", "skipped", status_payload.get("detail") or "No subtitles to burn")
                        break
                    await mark("burn", "error", status_payload.get("error") or "Failed")
                    return False, statuses, "burn failed"
            else:
                await mark("burn", "skipped", "Skipped")

            if wants("metadata_zh"):
                await mark("metadata_zh", "working", "Generating")
                code, payload = await call_json(
                    "POST",
                    f"/api/videos/{video_id_i}/metadata",
                    {
                        "lang": "zh",
                        "use_cache": True,
                        "notes": notes,
                        "usePolishedSubtitles": use_polished_subtitles,
                        "publicationSessionId": publication_session_id,
                    },
                    retry_transient_http=True,
                )
                if code >= 400:
                    await mark("metadata_zh", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "metadata zh failed"
                await mark("metadata_zh", "done", "Completed")
            else:
                await mark("metadata_zh", "skipped", "Skipped")

            if wants("metadata_en"):
                await mark("metadata_en", "working", "Generating")
                code, payload = await call_json(
                    "POST",
                    f"/api/videos/{video_id_i}/metadata",
                    {
                        "lang": "en",
                        "use_cache": True,
                        "notes": notes,
                        "usePolishedSubtitles": use_polished_subtitles,
                        "publicationSessionId": publication_session_id,
                    },
                    retry_transient_http=True,
                )
                if code >= 400:
                    await mark("metadata_en", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "metadata en failed"
                await mark("metadata_en", "done", "Completed")
            else:
                await mark("metadata_en", "skipped", "Skipped")

            if wants("metadata_ja"):
                await mark("metadata_ja", "working", "Generating")
                code, payload = await call_json(
                    "POST",
                    f"/api/videos/{video_id_i}/metadata",
                    {
                        "lang": "ja",
                        "use_cache": True,
                        "notes": notes,
                        "usePolishedSubtitles": use_polished_subtitles,
                        "publicationSessionId": publication_session_id,
                    },
                    retry_transient_http=True,
                )
                if code >= 400 or payload.get("status") == "failed":
                    await mark("metadata_ja", "error", payload.get("error") or "Failed")
                    return False, statuses, "metadata ja failed"
                await mark("metadata_ja", "done", "Completed")
            else:
                await mark("metadata_ja", "skipped", "Skipped")

            if needs_cover:
                await mark("cover", "working", "Extracting")
                status, payload = await run_blocking(
                    _extract_cover_for_video,
                    video_id_i,
                    lang="zh",
                    publication_session_id=publication_session_id,
                    force=True,
                )
                if status >= 400:
                    await mark("cover", "error", payload.get("error") or payload.get("details") or "Failed")
                    return False, statuses, "cover extraction failed"
                await mark("cover", "done", "Completed")
            else:
                await mark("cover", "skipped", "Skipped")

            return True, statuses, None

        if parse_bool(data.get("async")):
            async def _background_run():
                try:
                    ok, _statuses, error = await run_pipeline()
                    _VIDEO_PROCESS_PROGRESS.finish(progress_key, ok, error)
                except Exception:
                    _VIDEO_PROCESS_PROGRESS.finish(progress_key, False, "Preparation stopped unexpectedly. Check the worker log.")
                    raise

            tornado.ioloop.IOLoop.current().spawn_callback(_background_run)
            return self.write({
                "video_id": video_id_i,
                "publication_session_id": publication_session_id,
                "status": "started",
                **({"operation_id": operation_id} if operation_id else {}),
                "steps": sorted(selected_steps) if selected_steps else None,
            })

        try:
            ok, statuses, error_message = await run_pipeline()
        except Exception:
            _VIDEO_PROCESS_PROGRESS.finish(progress_key, False, "Preparation stopped unexpectedly. Check the worker log.")
            raise
        _VIDEO_PROCESS_PROGRESS.finish(progress_key, ok, error_message)
        if not ok:
            self.set_status(500)
            return self.write({"error": error_message or "pipeline failed", "steps": statuses})
        self.write({"video_id": video_id_i, "publication_session_id": publication_session_id, "steps": statuses})


class VideoProcessStatusHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})

        ldb.ensure_schema()
        row = _get_video_row(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "video not found"})
        video_file_path = row[1]
        publication_session_id = _parse_int_value(
            self.get_argument("publicationSessionId", default=None)
            or self.get_argument("session_id", default=None)
        )
        try:
            if publication_session_id:
                _validate_publication_session(video_id_i, publication_session_id)
        except ValueError as exc:
            self.set_status(400)
            return self.write({"error": str(exc)})

        def iso(dt_val):
            return dt_val.isoformat() if dt_val else None

        def step_payload(status: str, detail: str | None = None, updated_at: datetime | None = None, progress: int | None = None):
            payload = {"status": status}
            if detail:
                payload["detail"] = detail
            if updated_at:
                payload["updated_at"] = iso(updated_at)
            if progress is not None:
                payload["progress"] = progress
            return payload

        def transcribe_row(language_code: str):
            if language_code == "polished":
                row = _get_latest_global_transcription(video_id_i, language_code)
            else:
                row = ldb.get_latest_transcription(
                    video_id_i,
                    publication_session_id=publication_session_id,
                    language_code=language_code,
                )
            if not row and publication_session_id and language_code == "mixed":
                row = ldb.get_latest_transcription(video_id_i, language_code=language_code)
            if not row:
                return None
            return (row[0], row[2], row[3], row[4], row[5], row[6], row[7])

        def normalize_status(raw_status: str | None, done_values: set[str], working_values: set[str] | None = None):
            value = str(raw_status or "").lower()
            if value in done_values:
                return "done"
            if working_values and value in working_values:
                return "working"
            if value in {"failed", "error"}:
                return "error"
            if value in {"skipped", "not_configured"}:
                return "skipped"
            if value:
                return "working"
            return "idle"

        steps: dict[str, dict] = {}
        updated_at_candidates: list[datetime] = []

        mixed_row = transcribe_row("mixed")
        if mixed_row:
            _id, status, _json_path, _srt_path, _md_path, error, created_at = mixed_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed", "no_audio", "empty"}, {"processing", "running"})
            detail = error or status
            steps["transcribe"] = step_payload(normalized, detail if normalized == "error" else None, created_at)
        else:
            steps["transcribe"] = step_payload("idle")

        polished_row = transcribe_row("polished")
        if polished_row:
            _id, status, _json_path, _srt_path, _md_path, error, created_at = polished_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed", "no_audio", "empty"}, {"processing", "running"})
            steps["polish"] = step_payload(normalized, error, created_at)
        else:
            steps["polish"] = step_payload("skipped", "Not requested")

        publish_options = _load_publish_options_setting()
        if publication_session_id:
            session_row = ldb.get_publication_session(publication_session_id)
            session_config = session_row[5] if session_row and len(session_row) > 5 else None
            if not isinstance(session_config, dict):
                try:
                    session_config = json.loads(session_config or "{}")
                except Exception:
                    session_config = {}
            if session_config:
                publish_options = _sanitize_publish_options({**publish_options, **session_config})
        subtitle_burn_required_for_publish = bool(publish_options.get("burnSubtitles", True))
        logo_required_for_publish = _logo_overlay_enabled(_load_logo_settings_setting())
        if isinstance(publish_options.get("burnLayout"), dict):
            resolved_burn_layout, _portrait_skip_reason = _resolve_portrait_blurfill_for_video(
                video_id_i,
                dict(publish_options["burnLayout"]),
            )
            publish_options["burnLayout"] = resolved_burn_layout
        portrait_required_for_publish = is_portrait_blurfill_enabled(
            (publish_options.get("burnLayout") or {}).get("portraitBlurFill")
        )
        burn_required_for_publish = (
            subtitle_burn_required_for_publish
            or logo_required_for_publish
            or portrait_required_for_publish
        )
        translation_languages = publish_options.get("translationLanguages") or _load_translation_languages_setting()
        requested_languages = self.get_argument("translationLanguages", default=None)
        if requested_languages is not None:
            translation_languages = _sanitize_translation_languages(requested_languages.split(","))
        if not subtitle_burn_required_for_publish:
            steps["translate"] = step_payload("skipped", "Subtitle burn disabled")
        elif not translation_languages:
            steps["translate"] = step_payload("skipped", "No languages selected")
        else:
            missing = []
            failed = []
            working = []
            done = []
            newest = None
            failed_newest = None
            for lang in translation_languages:
                row = ldb.get_latest_subtitle_translation(
                    video_id_i,
                    lang,
                    publication_session_id=publication_session_id,
                )
                if not row and not publication_session_id:
                    row = ldb.get_latest_subtitle_translation(video_id_i, lang)
                if not row and lang == "zh-Hant":
                    row = ldb.get_latest_subtitle_translation(
                        video_id_i,
                        "zh",
                        publication_session_id=publication_session_id,
                    )
                    if not row and not publication_session_id:
                        row = ldb.get_latest_subtitle_translation(video_id_i, "zh")
                if not row:
                    missing.append(lang)
                    continue
                (
                    _translation_id,
                    _language_code,
                    status,
                    _output_json_path,
                    _output_srt_path,
                    _output_ass_path,
                    error,
                    created_at,
                ) = row
                if created_at:
                    updated_at_candidates.append(created_at)
                    if not newest or created_at > newest:
                        newest = created_at
                normalized = normalize_status(status, {"completed", "empty"}, {"processing", "running"})
                if normalized == "done":
                    done.append(lang)
                elif normalized == "working":
                    working.append(lang)
                elif normalized == "error":
                    failed.append(lang)
                    if created_at and (failed_newest is None or created_at > failed_newest):
                        failed_newest = created_at
                if normalized == "error" and error:
                    failed.append(f"{lang}: {error}")
            if failed:
                steps["translate"] = step_payload("error", "Failed: " + ", ".join(failed), failed_newest)
            elif working:
                steps["translate"] = step_payload("working", "Processing: " + ", ".join(working), newest)
            elif missing:
                steps["translate"] = step_payload("idle", "Missing: " + ", ".join(missing))
            else:
                steps["translate"] = step_payload("done", "Completed", newest)

        burn_row = _get_latest_subtitle_burn_with_recovery(video_id_i, publication_session_id)
        if not burn_required_for_publish:
            steps["burn"] = step_payload("skipped", "Subtitle burn disabled")
        elif burn_row:
            _burn_id, status, _output_path, progress, _config, error, created_at = burn_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"}, {"processing"})
            detail = None
            if normalized == "working" and progress is not None:
                detail = f"{progress}%"
            elif normalized == "error":
                detail = error or status
            steps["burn"] = step_payload(normalized, detail, created_at, progress)
        else:
            steps["burn"] = step_payload("idle")

        keyframe_row = ldb.get_latest_keyframe_extraction(video_id_i)
        if keyframe_row:
            _extract_id, status, _output_dir, frame_count, error, created_at = keyframe_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"})
            detail = None
            if normalized == "done" and frame_count is not None:
                detail = f"{frame_count} frames"
            elif normalized == "error":
                detail = error or status
            steps["keyframes"] = step_payload(normalized, detail, created_at)
        else:
            steps["keyframes"] = step_payload("idle")

        caption_row = ldb.get_latest_frame_caption(video_id_i)
        if caption_row:
            _caption_id, status, json_path, srt_path, md_path, error, created_at = caption_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"})
            caption_outputs = [path for path in (json_path, srt_path, md_path) if path]
            existing_caption_outputs = [path for path in caption_outputs if os.path.exists(path)]
            if normalized == "working" and existing_caption_outputs:
                normalized = "done"
                try:
                    newest_caption_mtime = max(os.path.getmtime(path) for path in existing_caption_outputs)
                    caption_updated_at = datetime.fromtimestamp(newest_caption_mtime).astimezone()
                    updated_at_candidates.append(caption_updated_at)
                except Exception:
                    caption_updated_at = created_at
            else:
                caption_updated_at = created_at
            if normalized == "skipped" and status == "not_configured":
                steps["caption"] = step_payload("skipped", "Not configured", caption_updated_at)
            else:
                detail = error or status
                steps["caption"] = step_payload(normalized, detail if normalized == "error" else None, caption_updated_at)
        else:
            steps["caption"] = step_payload("idle")

        zh_row = ldb.get_latest_video_metadata(video_id_i, "zh", publication_session_id=publication_session_id)
        if zh_row:
            _metadata_id, _language_code, status, _output_json_path, error, created_at = zh_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"})
            steps["metadata_zh"] = step_payload(normalized, error if normalized == "error" else None, created_at)
        else:
            steps["metadata_zh"] = step_payload("idle")

        en_row = ldb.get_latest_video_metadata(video_id_i, "en", publication_session_id=publication_session_id)
        if en_row:
            _metadata_id, _language_code, status, _output_json_path, error, created_at = en_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"})
            steps["metadata_en"] = step_payload(normalized, error if normalized == "error" else None, created_at)
        else:
            steps["metadata_en"] = step_payload("idle")

        ja_row = ldb.get_latest_video_metadata(video_id_i, "ja", publication_session_id=publication_session_id)
        if ja_row:
            _metadata_id, _language_code, status, _output_json_path, error, created_at = ja_row
            updated_at_candidates.append(created_at)
            normalized = normalize_status(status, {"completed"})
            steps["metadata_ja"] = step_payload(normalized, error if normalized == "error" else None, created_at)
        else:
            steps["metadata_ja"] = step_payload("idle")

        ready_for_cover = steps.get("metadata_zh", {}).get("status") == "done"
        if ready_for_cover:
            cover_file_path, cover_error = _ensure_local_video_path(video_id_i, video_file_path, allow_download=False)
            if cover_file_path:
                cover_status, cover_payload = _existing_cover_payload(
                    video_id_i,
                    cover_file_path,
                    publication_session_id,
                )
                if cover_status == 200:
                    cover_updated_at = None
                    cover_path = cover_payload.get("cover_path")
                    if cover_path and os.path.exists(cover_path):
                        cover_updated_at = datetime.fromtimestamp(os.path.getmtime(cover_path)).astimezone()
                        updated_at_candidates.append(cover_updated_at)
                    steps["cover"] = step_payload("done", "Completed", cover_updated_at)
                else:
                    steps["cover"] = step_payload("idle", cover_payload.get("error") or "Missing")
            else:
                steps["cover"] = step_payload("error", cover_error or "video file missing")
        else:
            steps["cover"] = step_payload("idle")

        # Visual frame captions are optional metadata enrichment. Keep them in
        # process status, but do not make publication depend on that auxiliary
        # model when transcript, metadata, keyframes, and cover are ready.
        required_for_publish = ["transcribe", "polish", "keyframes", "metadata_zh", "metadata_en", "cover"]
        if subtitle_burn_required_for_publish:
            required_for_publish.append("translate")
        if burn_required_for_publish:
            required_for_publish.append("burn")
        live = _VIDEO_PROCESS_PROGRESS.get((video_id_i, publication_session_id))
        if live and live["status"] != "done":
            steps.update(live["steps"])
        ready_for_publish = ready_for_cover and all(
            (steps.get(name) or {}).get("status") in {"done", "skipped"}
            for name in required_for_publish
        )
        if live and live["status"] != "done":
            ready_for_publish = False
        last_updated = max(updated_at_candidates) if updated_at_candidates else None

        self.write({
            "video_id": video_id_i,
            "publication_session_id": publication_session_id,
            "steps": steps,
            "pipeline": {k: v for k, v in live.items() if k != "steps"} if live else None,
            "ready_for_cover": ready_for_cover,
            "ready_for_publish": ready_for_publish,
            "updated_at": live["updated_at"] if live else iso(last_updated),
        })

class VideoKeyframesHandler(CorsMixin, tornado.web.RequestHandler):
    async def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        target_count_raw = self.get_argument("count", default="8")
        try:
            target_count = max(1, int(target_count_raw))
        except Exception:
            target_count = 8

        def _run():
            ldb.ensure_schema()
            with ldb.get_cursor() as cur:
                cur.execute("SELECT file_path FROM videos WHERE id = %s", (video_id_i,))
                row = cur.fetchone()
            if not row:
                return 404, {"error": "video not found"}
            file_path = row[0]
            file_path, error = _ensure_local_video_path(video_id_i, file_path)
            if not file_path:
                return 404, {"error": error or "video file missing"}

            input_file = preprocess_if_needed(file_path)
            base_name, _ = os.path.splitext(os.path.basename(input_file))
            output_folder = os.path.dirname(input_file)
            output_dir = os.path.join(output_folder, "keyframes")

            try:
                frames, method = extract_keyframes(input_file, output_dir, target_count=target_count)
                if not frames:
                    message = "Keyframe extraction produced no frames."
                    extract_id = ldb.add_keyframe_extraction(
                        video_id_i,
                        "failed",
                        output_dir,
                        0,
                        message,
                    )
                    return 500, {"error": message, "id": extract_id}

                frame_urls = [media_url_for_path(path) for path in frames if media_url_for_path(path)]
                extract_id = ldb.add_keyframe_extraction(
                    video_id_i,
                    "completed",
                    output_dir,
                    len(frame_urls),
                    None,
                )
                return 200, {
                    "id": extract_id,
                    "video_id": video_id_i,
                    "status": "completed",
                    "frame_count": len(frame_urls),
                    "output_dir": output_dir,
                    "frame_urls": frame_urls,
                    "method": method,
                }
            except Exception as e:
                extract_id = ldb.add_keyframe_extraction(
                    video_id_i,
                    "failed",
                    output_dir,
                    0,
                    str(e),
                )
                return 500, {"error": "keyframe extraction failed", "details": str(e), "id": extract_id}

        status, payload = await run_blocking(_run)
        if status != 200:
            self.set_status(status)
        self.write(payload)

    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        ldb.ensure_schema()
        row = ldb.get_latest_keyframe_extraction(video_id_i)
        if not row:
            self.set_status(404)
            return self.write({"error": "keyframes not found"})
        extract_id, status, output_dir, frame_count, error, created_at = row
        frames = list_keyframe_files(output_dir)
        frame_urls = [media_url_for_path(path) for path in frames if media_url_for_path(path)]
        self.write({
            "id": extract_id,
            "video_id": video_id_i,
            "status": status,
            "output_dir": output_dir,
            "frame_count": frame_count if frame_count is not None else len(frame_urls),
            "frame_urls": frame_urls,
            "error": error,
            "created_at": created_at.isoformat() if created_at else None,
        })


class CaptionsHandler(CorsMixin, tornado.web.RequestHandler):
    def get(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        rows = ldb.get_captions_for_video(video_id_i)
        caps = [{"id": r[0], "language_code": r[1], "subtitle_path": r[2]} for r in rows]
        self.write({"captions": caps})

    def post(self, video_id):
        try:
            video_id_i = int(video_id)
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid id"})
        try:
            data = json.loads(self.request.body or b"{}")
        except Exception:
            self.set_status(400)
            return self.write({"error": "invalid json"})
        lang = data.get("language_code")
        path = data.get("subtitle_path")
        if not (lang and path):
            self.set_status(400)
            return self.write({"error": "language_code and subtitle_path required"})
        ldb.ensure_schema()
        cid = ldb.add_caption(video_id_i, lang, path)
        self.write({"id": cid})




@tornado.web.stream_request_body
class FileUploadHandlerStream(CorsMixin, tornado.web.RequestHandler):
    def initialize(self, upload_folder):
        self.bytes_received = 0
        self.file = None
        self.file_path = None
        self.base_name = None
        self.title = None
        self.source = None
        self.upload_folder = upload_folder

    def prepare(self):
        filename = self.get_argument('filename', default='uploaded_file')
        base_name, _ = os.path.splitext(filename)
        self.base_name = base_name
        self.title = self.get_argument("title", default=None) or base_name
        self.source = _normalize_video_source(self.get_argument("source", default=None)) or "upload"
        output_folder = os.path.join(self.upload_folder, base_name)

        # Check if the folder already exists
        if os.path.exists(output_folder) and os.path.isdir(output_folder):
            # Get the folder creation time
            creation_time = os.path.getctime(output_folder)
            # Convert creation time to a readable format
            creation_time_formatted = datetime.fromtimestamp(creation_time).strftime('%Y-%m-%d_%H-%M-%S')
            # Define the new folder name with creation datetime appended
            new_folder_name = f"{output_folder}_{creation_time_formatted}"
            # Rename the existing folder
            # os.rename(output_folder, new_folder_name)
            copy_folder(output_folder, new_folder_name)
            print(f"Existing folder renamed to: {new_folder_name}")

        os.makedirs(output_folder, exist_ok=True)
        
        self.file_path = os.path.join(output_folder, filename)
        self.file = open(self.file_path, 'wb')

    def data_received(self, chunk):
        if self.file:
            self.file.write(chunk)
            self.bytes_received += len(chunk)

    def put(self):
        if self.file:
            self.file.close()
            self.file = None
            try:
                ldb.ensure_schema()
                video_id = ldb.add_video(self.file_path, self.title, self.source)
            except Exception as e:
                self.set_status(500)
                return self.write({
                    "error": "failed to save video in database",
                    "details": str(e),
                })
            proxy_path, poster_path = _ensure_preview_assets_for_upload(video_id, self.file_path)
            preview_media_url = media_url_for_path(proxy_path) if proxy_path and os.path.exists(proxy_path) else media_url_for_path(self.file_path)
            preview_image_url = media_url_for_path(poster_path) if poster_path and os.path.exists(poster_path) else None
            if not proxy_path or not poster_path:
                _enqueue_preview_proxy(video_id, self.file_path)
            response = {
                'status': 'success',
                'message': f"Received {self.bytes_received} bytes.",
                'file_path': self.file_path,
                'media_url': media_url_for_path(self.file_path),
                'preview_media_url': preview_media_url,
                'preview_image_url': preview_image_url,
                'video_id': video_id,
            }
            self.write(response)



class AutomaticalVideoEditingHandler(tornado.web.RequestHandler):
    executor = ThreadPoolExecutor(max_workers=1)

    def initialize(self):
        self.openai_client = OpenAI()  # Make sure to authenticate your OpenAI client
        # self.sub2meta = Subtitle2Metadata(self.openai_client)

    def run_autocut(self, autocut_command, lang, gpu_id):
        # Set the CUDA_VISIBLE_DEVICES environment variable
        env = os.environ.copy()
        env['CUDA_VISIBLE_DEVICES'] = str(gpu_id)

        # Run the autocut command with the specified environment
        subprocess.run(autocut_command, shell=True, check=True, env=env)
        print(f"Finished autocut with lang={lang} on GPU {gpu_id}")

    def transcribe_video(self, input_file, base_name, extension, output_folder):
        # Process the video with autocut
        autocut_processor = AutocutProcessor(input_file, output_folder, base_name, extension)
        futures = [
            self.executor.submit(autocut_processor.run_autocut, 'mixed', _resolve_autocut_gpu_id()),
            # self.executor.submit(autocut_processor.run_autocut, 'en', 0),
            # self.executor.submit(autocut_processor.run_autocut, 'zh', 1)
        ]
        for future in as_completed(futures):
            result = future.result()
            print(f"Task completed with result: {result}")


    def caption_video(self, input_file, output_folder, num_frames=3):
        """
        Method to handle video captioning. It directly instantiates and uses VideoCaptioner.
        """
        # Instantiate VideoCaptioner with the required settings
        video_captioner = VideoCaptioner(
            video_path=input_file,
            num_frames=num_frames,
            output_folder=output_folder
        )

        # Submit the captioning task to the thread pool executor
        future = self.executor.submit(video_captioner.run_captioning)
        for future in as_completed([future]):  # Wait for the captioning to complete
            try:
                future.result()  # This will raise an exception if the captioning failed
                print("Captioning completed successfully.")
            except Exception as e:
                print(f"An error occurred during video captioning: {str(e)}")



    @gen.coroutine
    def post(self):
        
        input_file = self.get_argument('file_path', None)
        input_file = preprocess_if_needed(input_file)
        use_translation_cache = self.get_argument('use_translation_cache', "false").lower() == 'true'
        use_metadata_cache = self.get_argument('use_metadata_cache', "false").lower() == 'true'
        if not input_file or not os.path.exists(input_file):
            self.set_status(400)
            self.write({'status': 'error', 'message': 'File path is invalid or file does not exist'})
            return

        print("Processing File: ", input_file)

        video_length = get_video_length(input_file)
        video_width, video_height = get_video_resolution(input_file)

        print("video_length: ", video_length)
        print("video_width: ", video_width)
        print("video_height: ", video_height)

        base_name, extension = os.path.splitext(os.path.basename(input_file))
        output_folder = os.path.dirname(input_file)

        self.transcribe_video(input_file, base_name, extension, output_folder)
        
        output_json_mixed = f"{output_folder}/{base_name}_mixed.json"
        output_srt_mixed = f"{output_folder}/{base_name}_mixed.srt"

        # Check if files exist before reading
        # for file_path in [output_md_en, output_srt_en, output_md_zh, output_srt_zh]:
        for file_path in [output_json_mixed, output_srt_mixed]:
            if not os.path.exists(file_path):
                self.set_status(500)
                self.write(f"Error: Expected output file not found: {file_path}")
                return

        self.caption_video(input_file, output_folder, num_frames=7)

        output_json_caption = f"{output_folder}/{os.path.splitext(os.path.basename(input_file))[0]}_caption.json"
        output_srt_caption = f"{output_folder}/{os.path.splitext(os.path.basename(input_file))[0]}_caption.srt"

        # Example to handle JSON and SRT files if needed
        if not all(os.path.exists(f) for f in [output_json_caption, output_srt_caption]):
            self.set_status(500)
            self.write({'status': 'error', 'message': 'Expected output files not found'})
            return

        # Merge subtitles
        print("Merging/Translating subtitles...")
        processed_json_path = os.path.join(output_folder, f"{base_name}_processed.json")
        processed_sub_path = os.path.join(output_folder, f"{base_name}_processed.ass")

        subtitles_processor = SubtitlesTranslator(
            self.openai_client, 
            output_json_mixed, output_srt_mixed, 
            processed_json_path, processed_sub_path, 
            video_length=video_length,
            video_width=video_width,
            video_height=video_height,
            use_cache=use_translation_cache
        )
        subtitles_processor.process_subtitles()

        # Burn combined subtitles onto the video
        print("Burning subtitles...")
        subtitles_video_path = os.path.join(output_folder, f"{base_name}_subtitles.mp4")
        burn_subtitles(input_file, processed_sub_path, subtitles_video_path)

        # return


        # After fetching metadata
        print("Generating metadata with OpenAI...")
        # metadata = self.sub2meta.generate_video_metadata(output_srt_en, output_srt_zh)
        sub2meta = Subtitle2Metadata(
            self.openai_client,
            use_cache=use_metadata_cache
        )
        metadata = sub2meta.generate_video_metadata(
            output_srt_mixed, output_srt_caption
        )
        metadata["video_filename"] = f"{base_name}_highlighted.mp4"
        metadata["cover_filename"] = f"{base_name}_cover.jpg"

        pprint(metadata)

        # Save metadata to a JSON file
        metadata_json_path = os.path.join(output_folder, f"{base_name}_metadata.json")
        with open(metadata_json_path, 'w', encoding='utf-8') as json_file:
            json.dump(metadata, json_file, indent=4, ensure_ascii=False)


        


        # # Highlight words to learn on the video
        # highlighted_video_path = os.path.join(output_folder, f"{base_name}_highlighted.mp4")
        # word_card_image_path = highlight_words(subtitles_video_path, metadata['english_words_to_learn'], highlighted_video_path)
       


        # Repeat the first few seconds of the video (e.g., 3 seconds)
        # repeat_sec = 3
        # repeat_sec = calculate_optimal_repeat_sec(output_json_mixed)
        # print("optimized repeat time:", repeat_sec)

        start_sec, end_sec = calculate_optimal_teaser_range(metadata_json_path, output_json_mixed, video_length)
        repeat_sec = end_sec - start_sec  # Calculate the duration to repeat
        print(f"Teaser range: {start_sec}s to {end_sec}s, repeating for {repeat_sec}s")
        
        # Step 1: Repeat the initial section of the video
        # repeated_video_path = os.path.join(output_folder, f"{base_name}_repeated.mp4")
        # repeat_start_of_video(subtitles_video_path, repeat_sec, repeated_video_path)

        teasered_video_path = os.path.join(output_folder, f"{base_name}_teasered.mp4")
        insert_video_segment_at_start(subtitles_video_path, start_sec, end_sec, teasered_video_path)


        # Step 2: Add the word card for the first word and update the words list
        video_with_word_card_path, updated_english_words_to_learn, word_card_image_path = add_first_word_card_to_video(teasered_video_path, metadata['english_words_to_learn'], output_folder, duration=repeat_sec)

        # Ensure word_card_image_path is used or saved as needed here

        # Step 3: Highlight the remaining words in the updated video
        highlighted_video_path = os.path.join(output_folder, f"{base_name}_highlighted.mp4")
        highlight_words_dummy(video_with_word_card_path, updated_english_words_to_learn, highlighted_video_path, delay=repeat_sec)

        # Additional operations involving word_card_image_path can be performed here


        # # Extract the cover image
        # print("Extracting cover...")
        # cover_image_path = os.path.join(output_folder, f"{base_name}_cover.jpg")
        # cover_plain_image_path = os.path.join(output_folder, f"{base_name}_cover_plain.jpg")
        # cover_timestamp, seconds = validate_timestamp(metadata['cover'].replace(',', '.'))  # Correct the timestamp format
        
        # if seconds > get_video_length(input_file) or seconds < 0:
        #     cover_timestamp = "00:00:01,000"

        # extract_cover(input_file, cover_plain_image_path, cover_timestamp.replace(",", "."))

        # Extract the cover image
        print("Extracting cover...")
        cover_image_path = os.path.join(output_folder, f"{base_name}_cover.jpg")
        cover_plain_image_path = os.path.join(output_folder, f"{base_name}_cover_plain.jpg")
        
        # Handle the cover timestamp from metadata (no .replace() needed now)
        cover_timestamp_raw = metadata['cover']
        cover_timestamp, seconds = validate_timestamp(cover_timestamp_raw)
        
        if seconds > get_video_length(input_file) or seconds < 0:
            cover_timestamp = "00:00:01,000"

        extract_cover(input_file, cover_plain_image_path, cover_timestamp.replace(",", "."))


        # overlay_word_card_on_cover(word_card_image_path, cover_plain_image_path, cover_image_path, transparency=0.5)
        if word_card_image_path and os.path.exists(word_card_image_path):
            overlay_word_card_on_cover(word_card_image_path, cover_plain_image_path, cover_image_path, transparency=0.5)
        else:
            # If we don't have a valid word card image, skip overlay
            # or copy the plain cover
            shutil.copy2(cover_plain_image_path, cover_image_path)
            print("Skipping overlay because `word_card_image_path` was None or didn't exist.")


        # Prepare the files to return by zipping them
        zip_file_path = os.path.join(output_folder, f"{base_name}.zip")
        with zipfile.ZipFile(zip_file_path, 'w') as zipf:
            zipf.write(highlighted_video_path, os.path.basename(highlighted_video_path))
            zipf.write(output_json_mixed, os.path.basename(output_json_mixed))
            zipf.write(output_srt_mixed, os.path.basename(output_srt_mixed))

            zipf.write(cover_image_path, os.path.basename(cover_image_path))
            zipf.write(metadata_json_path, os.path.basename(metadata_json_path))  # Include the metadata JSON file

        print(f"Files are zipped and saved to {zip_file_path}.")
        
        # Read the zip file content
        with open(zip_file_path, 'rb') as f:
            zip_content = f.read()
        
        # Set the headers for file download
        # self.set_header('Content-Type', 'application/octet-stream')
        self.set_header("Content-Type", "application/octet-stream; charset=UTF-8")
        # self.set_header('Content-Disposition', 'attachment; filename=' + os.path.basename(zip_file_path))
        filename = os.path.basename(zip_file_path)
        ascii_filename = quote(filename)  # This function makes the filename safe for ASCII representation
        self.set_header('Content-Disposition', f'attachment; filename*=UTF-8\'\'{ascii_filename}')
        
        # Return the zip file
        self.write(zip_content)



def make_app(upload_folder):
    return tornado.web.Application([
        (r"/upload", FileUploaderHandler, dict(upload_folder=upload_folder)),
        (r"/upload-image", ImageUploadHandler, dict(upload_folder=upload_folder)),
        (r"/upload-logo", LogoUploadHandler, dict(upload_folder=upload_folder)),
        (r"/upload-stream", FileUploadHandlerStream, dict(upload_folder=upload_folder)),
        (r"/video-processing", AutomaticalVideoEditingHandler),
        # Lightweight JSON APIs for the Expo app
        (r"/api/languages", LanguagesHandler),
        (r"/api/grammar-palettes/([A-Za-z0-9_-]+)", GrammarPaletteHandler),
        (r"/api/ui-settings/([A-Za-z0-9_-]+)", UISettingsHandler),
        (r"/api/video-specs", VideoSpecHandler),
        (r"/api/video-prompts", VideoPromptHandler),
        (r"/api/venice-a2e/prompts", VeniceA2EPromptHandler),
        (r"/api/venice-wan/prompts", VeniceWanPromptHandler),
        (r"/api/venice-a2e/image", VeniceA2EImageHandler),
        (r"/api/venice-a2e/video", VeniceA2EVideoHandler),
        (r"/api/venice-a2e/wan/video", VeniceA2EWanVideoHandler),
        (r"/api/venice-a2e/veo/video", VeniceA2EVeoVideoHandler),
        (r"/api/venice-a2e/wan/status/(.*)", VeniceA2EWanStatusHandler),
        (r"/api/venice-a2e/audio", VeniceA2EAudioHandler),
        (r"/api/venice-a2e/run", VeniceA2ERunHandler),
        (r"/api/venice-a2e/wan/run", VeniceA2EWanRunHandler),
        (r"/api/venice-a2e/history", VeniceA2EHistoryHandler),
        (r"/api/venice-a2e/history/(\d+)", VeniceA2EHistoryDetailHandler),
        (r"/api/venice-wan/video", VeniceWanVideoHandler),
        (r"/api/prompt-moderation", PromptModerationHandler),
        (r"/api/videos/generate", VideoGenerateHandler),
        (r"/api/videos", VideosHandler),
        (r"/api/videos/(\d+)", VideoDetailHandler),
        (r"/api/videos/(\d+)/proxy", VideoProxyHandler),
        (r"/api/videos/(\d+)/transcribe", VideoTranscribeHandler),
        (r"/api/videos/(\d+)/transcription", VideoTranscriptionHandler),
        (r"/api/videos/(\d+)/polish-subtitles", VideoSubtitlePolishHandler),
        (r"/api/videos/(\d+)/subtitle-correction", VideoSubtitleCorrectionHandler),
        (r"/api/videos/(\d+)/import-subtitles", VideoSubtitleImportHandler),
        (r"/api/videos/(\d+)/publication-sessions", VideoPublicationSessionsHandler),
        (r"/api/videos/(\d+)/publication-sessions/(\d+)", VideoPublicationSessionHandler),
        (r"/api/videos/(\d+)/caption", VideoCaptionHandler),
        (r"/api/videos/(\d+)/metadata", VideoMetadataHandler),
        (r"/api/videos/(\d+)/cover", VideoCoverHandler),
        (r"/api/videos/(\d+)/keyframes", VideoKeyframesHandler),
        (r"/api/videos/(\d+)/translate", VideoTranslateHandler),
        (r"/api/videos/(\d+)/translation", VideoTranslationHandler),
        (r"/api/videos/(\d+)/translations", VideoTranslationsHandler),
        (r"/api/videos/(\d+)/burn-subtitles", VideoSubtitleBurnHandler),
        (r"/api/videos/(\d+)/process", VideoProcessHandler),
        (r"/api/videos/(\d+)/process-status", VideoProcessStatusHandler),
        (r"/api/videos/(\d+)/publish", VideoPublishHandler),
        (r"/api/videos/(\d+)/processing-quote", VideoProcessingQuoteHandler),
        (r"/api/music/package", MusicPackageHandler),
        (r"/api/autopublish/queue", AutopublishQueueHandler),
        (
            r"/api/autopublish/jobs/([^/]+)/attention/(\d+)",
            AutopublishAttentionHandler,
        ),
        (r"/api/videos/(\d+)/captions", CaptionsHandler),
        (r"/media/(.*)", MediaHandler, {"path": upload_folder}),
    ])

if __name__ == "__main__":
    os.environ.setdefault("OPENAI_MODEL", "gpt-4o-mini")

    ldb.ensure_schema()
    _apply_ai_model_settings_to_env()
    _ensure_publish_worker_started()
    _schedule_preview_backfill()
    upload_folder = UPLOAD_FOLDER
    app = make_app(upload_folder)
    port = PORT
    app.listen(port, address=os.getenv('LAZYEDIT_BIND', ''), max_body_size=10*1024 * 1024 * 1024)
    print(f"LazyEdit backend listening on port {port}")
    if os.getenv('LAZYEDIT_AUTORELOAD', '1') == '1':
        tornado.autoreload.start()
    # tornado.autoreload.watch('path/to/config.yaml')
    # tornado.autoreload.watch('path/to/static/file.html')
    tornado.ioloop.IOLoop.current().start()
