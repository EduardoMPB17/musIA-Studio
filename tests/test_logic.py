"""Unit and API tests for musIA-Studio."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.audio_video import (
    build_master_audio,
    clean_track_title,
    format_timestamp,
    plan_playlist_and_timestamps,
    resolve_effective_crossfade,
)
from app.gemini_seo import format_timestamps_block, generate_youtube_seo, is_gemini_configured
from app.main import app


def test_clean_track_title() -> None:
    assert clean_track_title("01_rainy_night_lofi.mp3") == "01 rainy night lofi"
    assert clean_track_title("___.wav") == "Lofi Track"


def test_format_timestamp() -> None:
    assert format_timestamp(0.0) == "00:00"
    assert format_timestamp(12.0) == "00:12"
    assert format_timestamp(125.4) == "02:05"
    assert format_timestamp(3600.0) == "1:00:00"
    assert format_timestamp(3725.0) == "1:02:05"


def test_plan_playlist_and_timestamps_3s_crossfade() -> None:
    tracks = [
        {"name": "Track A", "path": Path("a.wav"), "duration": 15.0},
        {"name": "Track B", "path": Path("b.wav"), "duration": 15.0},
        {"name": "Track C", "path": Path("c.wav"), "duration": 15.0},
    ]
    scheduled, timestamps = plan_playlist_and_timestamps(tracks, target_seconds=60.0, crossfade_sec=3.0)

    assert len(scheduled) == 5
    assert [t["time"] for t in timestamps] == ["00:00", "00:12", "00:24", "00:36", "00:48"]
    assert [t["title"] for t in timestamps] == ["Track A", "Track B", "Track C", "Track A", "Track B"]


def test_resolve_effective_crossfade_clamps_short_tracks() -> None:
    short_tracks = [{"name": "Short", "path": Path("s.wav"), "duration": 3.0}]
    assert resolve_effective_crossfade(short_tracks, 3.0) == 1.2

    too_short = [{"name": "Tiny", "path": Path("t.wav"), "duration": 0.5}]
    with pytest.raises(ValueError):
        resolve_effective_crossfade(too_short, 3.0)


def test_build_master_audio_with_ambient_mix_command(tmp_path: Path) -> None:
    music_wav = tmp_path / "music.wav"
    ambient_wav = tmp_path / "rain.wav"
    out_m4a = tmp_path / "master.m4a"
    music_wav.write_bytes(b"wav")
    ambient_wav.write_bytes(b"wav")

    scheduled = [{"name": "Track A", "path": music_wav, "duration": 60.0, "start_sec": 0.0}]

    captured_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], error_prefix: str) -> str:
        captured_cmds.append(cmd)
        return ""

    with patch("app.audio_video._run_command", side_effect=fake_run):
        build_master_audio(
            scheduled_instances=scheduled,
            target_seconds=60.0,
            crossfade_sec=3.0,
            output_audio_path=out_m4a,
            work_dir=tmp_path,
            ambient_wav_path=ambient_wav,
            ambient_volume_pct=15.0,
        )

    assert len(captured_cmds) == 1
    cmd = captured_cmds[0]
    assert "-stream_loop" in cmd
    assert "-1" in cmd
    fc_idx = cmd.index("-filter_complex") + 1
    filter_complex = cmd[fc_idx]
    assert "volume=0.1500" in filter_complex
    assert "amix=inputs=2:duration=first:dropout_transition=0:normalize=0" in filter_complex
    assert "alimiter=limit=0.98" in filter_complex
    assert "afade=t=out" in filter_complex


def test_gemini_seo_placeholder_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "tu_clave_aqui")
    assert is_gemini_configured() is False

    timestamps = [
        {"time": "00:00", "title": "Midnight Rain", "start_sec": 0.0},
        {"time": "02:15", "title": "Warm Tape", "start_sec": 135.0},
    ]
    seo = generate_youtube_seo("Lofi nocturno con lluvia", 45, timestamps, has_ambient=True)
    assert seo["seo_source"] == "fallback"
    assert seo["seo_warning"] is not None
    assert "00:00 Midnight Rain" in seo["description"]
    assert "02:15 Warm Tape" in seo["description"]
    assert len(seo["tags"]) > 0
    assert format_timestamps_block(timestamps) in seo["description"]


def test_fastapi_routes_and_ambient_validation() -> None:
    client = TestClient(app)

    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "musIA-Studio" in res_home.text
    assert "Volumen ambiental" in res_home.text

    res_health = client.get("/health")
    assert res_health.status_code == 200
    body = res_health.json()
    assert body["status"] == "ok"
    assert body["app"] == "musIA-Studio"
    assert "ffmpeg_available" in body
    assert "gemini_configured" in body

    with patch("app.main.is_ffmpeg_available", return_value=True):
        res_bad_ambient = client.post(
            "/render",
            data={"theme": "Lofi rain", "duration_minutes": "45", "ambient_volume": "15"},
            files=[
                ("audios", ("track1.mp3", b"fake-mp3", "audio/mpeg")),
                ("video", ("loop.mp4", b"fake-mp4", "video/mp4")),
                ("ambient_audio", ("rain.ogg", b"fake-ogg", "audio/ogg")),
            ],
        )
        assert res_bad_ambient.status_code == 400

        res_bad_volume = client.post(
            "/render",
            data={"theme": "Lofi rain", "duration_minutes": "45", "ambient_volume": "150"},
            files=[
                ("audios", ("track1.mp3", b"fake-mp3", "audio/mpeg")),
                ("video", ("loop.mp4", b"fake-mp4", "video/mp4")),
            ],
        )
        assert res_bad_volume.status_code == 400

        res_bad_ext = client.post(
            "/render",
            data={"theme": "Lofi rain", "duration_minutes": "45"},
            files=[
                ("audios", ("track1.mp3", b"fake-mp3", "audio/mpeg")),
                ("video", ("loop.mov", b"fake-mov", "video/quicktime")),
            ],
        )
        assert res_bad_ext.status_code == 400

    res_bad_job = client.get("/download/not-a-valid-uuid/video_final.mp4")
    assert res_bad_job.status_code == 400
