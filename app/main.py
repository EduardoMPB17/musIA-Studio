"""FastAPI backend for musIA-Studio."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.audio_video import (
    CROSSFADE_SECONDS,
    TrackInfo,
    build_master_audio,
    clean_track_title,
    is_ffmpeg_available,
    mux_looped_video,
    normalize_track,
    plan_playlist_and_timestamps,
    resolve_effective_crossfade,
)
from app.gemini_seo import generate_youtube_seo, is_gemini_configured

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
RENDERS_DIR = Path(os.getenv("RENDERS_DIR", str(BASE_DIR / "renders")))
RENDERS_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4"}
JOB_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
JOB_TTL_SECONDS = 6 * 60 * 60  # 6 hours
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MB

app = FastAPI(title="musIA-Studio", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _cleanup_expired_jobs() -> None:
    """Remove local render directories older than JOB_TTL_SECONDS."""
    now = time.time()
    if not RENDERS_DIR.exists():
        return
    for entry in RENDERS_DIR.iterdir():
        if not entry.is_dir():
            continue
        try:
            age = now - entry.stat().st_mtime
            if age > JOB_TTL_SECONDS:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue


async def _save_upload_file(upload: UploadFile, dest_path: Path) -> None:
    """Stream an UploadFile to disk in chunks to keep memory usage low."""
    with dest_path.open("wb") as out_file:
        while True:
            chunk = await upload.read(UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            out_file.write(chunk)
    await upload.close()


def _run_render_pipeline(
    raw_audio_items: list[tuple[Path, str]],
    raw_video_path: Path,
    raw_ambient_path: Path | None,
    ambient_volume: float,
    work_dir: Path,
    output_video_path: Path,
    theme: str,
    duration_minutes: int,
) -> dict:
    """Execute FFmpeg normalization, crossfade looping, optional ambient mix, video muxing, and Gemini SEO."""
    normalized_tracks: list[TrackInfo] = []
    for idx, (audio_path, title) in enumerate(raw_audio_items):
        norm_wav = work_dir / f"norm_{idx:03d}.wav"
        duration = normalize_track(audio_path, norm_wav)
        normalized_tracks.append(
            {
                "name": title,
                "path": norm_wav,
                "duration": duration,
            }
        )

    ambient_wav_path: Path | None = None
    if raw_ambient_path is not None and ambient_volume > 0:
        ambient_wav_path = work_dir / "ambient_norm.wav"
        normalize_track(raw_ambient_path, ambient_wav_path)

    target_seconds = float(duration_minutes * 60)
    effective_crossfade = resolve_effective_crossfade(normalized_tracks, CROSSFADE_SECONDS)
    scheduled, timestamps = plan_playlist_and_timestamps(
        normalized_tracks,
        target_seconds=target_seconds,
        crossfade_sec=effective_crossfade,
    )

    master_audio_path = work_dir / "master_audio.m4a"
    build_master_audio(
        scheduled_instances=scheduled,
        target_seconds=target_seconds,
        crossfade_sec=effective_crossfade,
        output_audio_path=master_audio_path,
        work_dir=work_dir,
        ambient_wav_path=ambient_wav_path,
        ambient_volume_pct=ambient_volume,
    )

    mux_looped_video(
        video_path=raw_video_path,
        audio_path=master_audio_path,
        target_seconds=target_seconds,
        output_video_path=output_video_path,
    )

    seo = generate_youtube_seo(
        theme=theme,
        duration_minutes=duration_minutes,
        timestamps=timestamps,
        has_ambient=ambient_wav_path is not None,
    )

    return {
        "duration_minutes": duration_minutes,
        "track_count": len(scheduled),
        "crossfade_seconds": effective_crossfade,
        "ambient_enabled": ambient_wav_path is not None,
        "ambient_volume": ambient_volume if raw_ambient_path is not None else 0.0,
        "timestamps": timestamps,
        **seo,
    }


@app.get("/", response_class=HTMLResponse)
async def serve_index() -> FileResponse:
    """Serve the musIA-Studio single-page frontend."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health_check() -> dict[str, object]:
    """Report service health and local tool availability."""
    return {
        "status": "ok",
        "app": "musIA-Studio",
        "ffmpeg_available": is_ffmpeg_available(),
        "gemini_configured": is_gemini_configured(),
    }


@app.post("/render")
async def render_lofi_video(
    audios: list[UploadFile] = File(...),
    video: UploadFile = File(...),
    theme: str = Form(...),
    duration_minutes: int = Form(45),
    ambient_audio: UploadFile | None = File(None),
    ambient_volume: float = Form(15.0),
    track_titles: str | None = Form(None),
) -> dict[str, object]:
    """Normalize audio tracks, crossfade loop, mix optional ambient sound, mux MP4, and generate YouTube SEO."""
    if not is_ffmpeg_available():
        raise HTTPException(
            status_code=500,
            detail="FFmpeg no está instalado o no se encuentra disponible en el PATH del sistema.",
        )

    if not audios:
        raise HTTPException(status_code=400, detail="Debes subir al menos un archivo de audio (.mp3 o .wav).")

    cleaned_theme = theme.strip()
    if not cleaned_theme:
        raise HTTPException(status_code=400, detail="El campo de temática no puede estar vacío.")

    if duration_minutes < 1 or duration_minutes > 360:
        raise HTTPException(
            status_code=400,
            detail="La duración objetivo debe estar entre 1 y 360 minutos.",
        )

    if ambient_volume < 0 or ambient_volume > 100:
        raise HTTPException(
            status_code=400,
            detail="El volumen del sonido ambiental debe estar entre 0% y 100%.",
        )

    video_ext = Path(video.filename or "").suffix.lower()
    if video_ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="El video en bucle debe tener extensión .mp4.")

    for audio in audios:
        ext = Path(audio.filename or "").suffix.lower()
        if ext not in ALLOWED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Formato no soportado para '{audio.filename}'. Usa solo .mp3 o .wav.",
            )

    has_ambient_upload = ambient_audio is not None and bool((ambient_audio.filename or "").strip())
    ambient_ext = ""
    if has_ambient_upload and ambient_audio is not None:
        ambient_ext = Path(ambient_audio.filename or "").suffix.lower()
        if ambient_ext not in ALLOWED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Formato no soportado para sonido ambiental '{ambient_audio.filename}'. Usa .mp3 o .wav.",
            )

    custom_titles: list[str] = []
    if track_titles:
        try:
            parsed_titles = json.loads(track_titles)
            if isinstance(parsed_titles, list):
                custom_titles = [str(item).strip() for item in parsed_titles]
        except json.JSONDecodeError:
            custom_titles = []

    _cleanup_expired_jobs()

    job_id = uuid.uuid4().hex
    job_dir = RENDERS_DIR / job_id
    work_dir = job_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    output_video_path = job_dir / "video_final.mp4"

    try:
        raw_audio_items: list[tuple[Path, str]] = []
        for idx, audio in enumerate(audios):
            ext = Path(audio.filename or "").suffix.lower()
            raw_audio_path = work_dir / f"raw_{idx:03d}{ext}"
            await _save_upload_file(audio, raw_audio_path)
            fallback_title = clean_track_title(audio.filename or f"Track {idx + 1}")
            title = custom_titles[idx] if idx < len(custom_titles) and custom_titles[idx] else fallback_title
            raw_audio_items.append((raw_audio_path, title))

        raw_video_path = work_dir / "loop_source.mp4"
        await _save_upload_file(video, raw_video_path)

        raw_ambient_path: Path | None = None
        if has_ambient_upload and ambient_audio is not None:
            raw_ambient_path = work_dir / f"ambient_raw{ambient_ext}"
            await _save_upload_file(ambient_audio, raw_ambient_path)

        result = await asyncio.to_thread(
            _run_render_pipeline,
            raw_audio_items,
            raw_video_path,
            raw_ambient_path,
            ambient_volume,
            work_dir,
            output_video_path,
            cleaned_theme,
            duration_minutes,
        )

        # Clean intermediate work files, keeping only video_final.mp4
        shutil.rmtree(work_dir, ignore_errors=True)

        return {
            "job_id": job_id,
            "download_url": f"/download/{job_id}/video_final.mp4",
            "filename": "video_final.mp4",
            **result,
        }
    except ValueError as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Error procesando el render del job %s", job_id)
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Error al renderizar el video: {exc}") from exc


@app.get("/download/{job_id}/video_final.mp4")
async def download_final_video(job_id: str) -> FileResponse:
    """Serve the rendered video_final.mp4 for download or playback."""
    if not JOB_ID_PATTERN.match(job_id):
        raise HTTPException(status_code=400, detail="Identificador de trabajo inválido.")

    video_path = RENDERS_DIR / job_id / "video_final.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="El video solicitado no existe o expiró.")

    return FileResponse(
        path=video_path,
        media_type="video/mp4",
        filename="video_final.mp4",
    )
