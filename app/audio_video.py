"""FFmpeg & ffprobe audio/video processing engine for musIA-Studio."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import TypedDict

logger = logging.getLogger(__name__)

CROSSFADE_SECONDS = 3.0
CHUNK_SIZE = 10
SAMPLE_RATE = 44100


class TrackInfo(TypedDict):
    name: str
    path: Path
    duration: float


class ScheduledTrack(TypedDict):
    name: str
    path: Path
    duration: float
    start_sec: float


class TimestampEntry(TypedDict):
    time: str
    title: str
    start_sec: float


def is_ffmpeg_available() -> bool:
    """Return True if both ffmpeg and ffprobe are available in PATH."""
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def clean_track_title(filename: str) -> str:
    """Derive a clean, human-readable track title from an uploaded filename."""
    stem = Path(filename).stem
    cleaned = re.sub(r"[_]+", " ", stem)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -")
    return cleaned or "Lofi Track"


def _run_command(cmd: list[str], error_prefix: str) -> str:
    """Execute a subprocess command and raise a clear RuntimeError on failure."""
    logger.debug("Running command: %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        stderr_tail = (result.stderr or "").strip()[-1200:]
        raise RuntimeError(f"{error_prefix}: {stderr_tail}")
    return result.stdout.strip()


def probe_duration(file_path: Path) -> float:
    """Probe exact media duration in seconds using ffprobe."""
    output = _run_command(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(file_path),
        ],
        f"No se pudo inspeccionar la duración de {file_path.name}",
    )
    try:
        duration = float(output.splitlines()[0].strip())
    except (IndexError, ValueError) as exc:
        raise ValueError(f"Duración inválida reportada por ffprobe para {file_path.name}: {output!r}") from exc

    if duration <= 0:
        raise ValueError(f"El archivo {file_path.name} tiene una duración inválida ({duration}s).")
    return duration


def ensure_video_stream(file_path: Path) -> None:
    """Verify the uploaded MP4 contains at least one valid video stream."""
    output = _run_command(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(file_path),
        ],
        f"El archivo de video {file_path.name} no es válido",
    )
    if not output.strip():
        raise ValueError(f"El archivo {file_path.name} no contiene ningún stream de video.")


def normalize_track(input_path: Path, output_wav_path: Path) -> float:
    """Normalize loudness with FFmpeg loudnorm and standardize to 44.1kHz stereo WAV."""
    _run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(output_wav_path),
        ],
        f"Error normalizando la pista {input_path.name}",
    )
    return probe_duration(output_wav_path)


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS (00:00) below 1h, or H:MM:SS at/above 1h for YouTube chapters."""
    total_seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def resolve_effective_crossfade(tracks: list[TrackInfo], requested_crossfade: float = CROSSFADE_SECONDS) -> float:
    """Validate track durations and return a safe crossfade duration."""
    if not tracks:
        raise ValueError("Se requiere al menos una pista de audio.")
    min_duration = min(t["duration"] for t in tracks)
    if min_duration < 1.0:
        raise ValueError(
            f"Todas las pistas deben durar al menos 1 segundo (pista mínima: {min_duration:.2f}s)."
        )
    if min_duration < requested_crossfade + 1.0:
        # Keep crossfade safely below track length so acrossfade never fails
        return round(min(requested_crossfade, min_duration / 2.5), 2)
    return requested_crossfade


def plan_playlist_and_timestamps(
    tracks: list[TrackInfo],
    target_seconds: float,
    crossfade_sec: float = CROSSFADE_SECONDS,
) -> tuple[list[ScheduledTrack], list[TimestampEntry]]:
    """Loop normalized tracks with crossfade overlap until target_seconds is covered."""
    if target_seconds <= 0:
        raise ValueError("La duración objetivo debe ser mayor que 0 segundos.")

    effective_cf = resolve_effective_crossfade(tracks, crossfade_sec)
    scheduled: list[ScheduledTrack] = []
    timestamps: list[TimestampEntry] = []

    accumulated = 0.0
    index = 0
    num_tracks = len(tracks)

    while accumulated < target_seconds:
        track = tracks[index % num_tracks]
        start_sec = 0.0 if index == 0 else max(0.0, accumulated - effective_cf)

        if start_sec >= target_seconds and index > 0:
            break

        scheduled.append(
            {
                "name": track["name"],
                "path": track["path"],
                "duration": track["duration"],
                "start_sec": start_sec,
            }
        )
        timestamps.append(
            {
                "time": format_timestamp(start_sec),
                "title": track["name"],
                "start_sec": round(start_sec, 3),
            }
        )

        if index == 0:
            accumulated = track["duration"]
        else:
            accumulated = start_sec + track["duration"]
        index += 1

    return scheduled, timestamps


def _crossfade_wav_group(
    input_paths: list[Path],
    output_path: Path,
    crossfade_sec: float,
) -> Path:
    """Crossfade a small group of WAV files (2..CHUNK_SIZE) into a single WAV file."""
    if len(input_paths) == 1:
        shutil.copyfile(input_paths[0], output_path)
        return output_path

    cmd: list[str] = ["ffmpeg", "-y"]
    for path in input_paths:
        cmd.extend(["-i", str(path)])

    filter_parts: list[str] = []
    current_label = "[0:a]"
    for idx in range(1, len(input_paths)):
        out_label = f"[a{idx}]" if idx < len(input_paths) - 1 else "[aout]"
        filter_parts.append(
            f"{current_label}[{idx}:a]acrossfade=d={crossfade_sec}:c1=tri:c2=tri{out_label}"
        )
        current_label = out_label

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[aout]",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(output_path),
        ]
    )
    _run_command(cmd, "Error uniendo pistas con acrossfade")
    return output_path


def build_master_audio(
    scheduled_instances: list[ScheduledTrack],
    target_seconds: float,
    crossfade_sec: float,
    output_audio_path: Path,
    work_dir: Path,
    ambient_wav_path: Path | None = None,
    ambient_volume_pct: float = 15.0,
) -> None:
    """Build the looped crossfaded master audio, optionally mixing an ambient layer, and encode as AAC."""
    if not scheduled_instances:
        raise ValueError("La lista de reproducción programada está vacía.")

    stage_paths: list[Path] = [item["path"] for item in scheduled_instances]
    stage = 0

    while len(stage_paths) > 1:
        next_stage_paths: list[Path] = []
        for group_idx in range(0, len(stage_paths), CHUNK_SIZE):
            group = stage_paths[group_idx : group_idx + CHUNK_SIZE]
            if len(group) == 1 and len(stage_paths) > 1:
                next_stage_paths.append(group[0])
                continue
            chunk_out = work_dir / f"xfade_s{stage}_{group_idx // CHUNK_SIZE}.wav"
            _crossfade_wav_group(group, chunk_out, crossfade_sec)
            next_stage_paths.append(chunk_out)
        stage_paths = next_stage_paths
        stage += 1

    merged_wav = stage_paths[0]
    fade_out_dur = min(3.0, max(0.5, target_seconds * 0.1))
    fade_start = max(0.0, target_seconds - fade_out_dur)

    clamped_volume = max(0.0, min(100.0, ambient_volume_pct))
    if ambient_wav_path is not None and clamped_volume > 0.0:
        vol_ratio = clamped_volume / 100.0
        filter_complex = (
            f"[0:a]atrim=0:{target_seconds:.3f},asetpts=PTS-STARTPTS[music];"
            f"[1:a]atrim=0:{target_seconds:.3f},asetpts=PTS-STARTPTS,volume={vol_ratio:.4f}[amb];"
            "[music][amb]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.98:attack=5:release=50,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_out_dur:.3f}[aout]"
        )
        _run_command(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(merged_wav),
                "-stream_loop",
                "-1",
                "-i",
                str(ambient_wav_path),
                "-filter_complex",
                filter_complex,
                "-map",
                "[aout]",
                "-t",
                f"{target_seconds:.3f}",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(output_audio_path),
            ],
            "Error mezclando el audio maestro con la pista ambiental",
        )
        return

    _run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(merged_wav),
            "-t",
            f"{target_seconds:.3f}",
            "-af",
            f"afade=t=out:st={fade_start:.3f}:d={fade_out_dur:.3f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output_audio_path),
        ],
        "Error finalizando el audio maestro",
    )


def mux_looped_video(
    video_path: Path,
    audio_path: Path,
    target_seconds: float,
    output_video_path: Path,
) -> None:
    """Loop the input MP4 using -stream_loop -1 and -c:v copy with the master audio."""
    ensure_video_stream(video_path)
    _run_command(
        [
            "ffmpeg",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-t",
            f"{target_seconds:.3f}",
            "-movflags",
            "+faststart",
            str(output_video_path),
        ],
        "Error generando el video final con FFmpeg",
    )
