"""Gemini API integration for YouTube SEO title, description with timestamps, and tags."""

from __future__ import annotations

import logging
import os
from typing import TypedDict

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.audio_video import TimestampEntry

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
PLACEHOLDER_API_KEYS = {"", "tu_clave_aqui", "tu_api_key_de_gemini_aqui"}


class YouTubeSEO(BaseModel):
    """Structured SEO output returned by Gemini."""

    title: str = Field(description="Título atractivo y optimizado para SEO en YouTube (máx 100 caracteres).")
    intro_description: str = Field(
        description="Párrafo inicial envolvente y optimizado para SEO en YouTube acorde a la temática."
    )
    outro_description: str = Field(
        description="Cierre breve con llamado a la acción (suscribirse/comentar) y hashtags relevantes."
    )
    tags: list[str] = Field(
        description="Lista de 12 a 20 etiquetas (tags) SEO relevantes para YouTube en minúsculas."
    )


class SEOResult(TypedDict):
    title: str
    description: str
    tags: list[str]
    tags_csv: str
    seo_source: str
    seo_warning: str | None


def is_gemini_configured() -> bool:
    """Return True if GEMINI_API_KEY is set and non-empty."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key not in PLACEHOLDER_API_KEYS


def format_timestamps_block(timestamps: list[TimestampEntry]) -> str:
    """Format FFmpeg-derived timestamps into YouTube Chapter lines."""
    if not timestamps:
        return "00:00 Lofi Mix"
    return "\n".join(f"{entry['time']} {entry['title']}" for entry in timestamps)


def assemble_youtube_description(
    intro: str,
    timestamps_block: str,
    outro: str,
) -> str:
    """Assemble final YouTube description with deterministic, exact chapter timestamps."""
    parts = [
        intro.strip(),
        "🎧 Tracklist / Timestamps:\n" + timestamps_block.strip(),
        outro.strip(),
    ]
    return "\n\n".join(part for part in parts if part)


def _fallback_seo(
    theme: str,
    duration_minutes: int,
    timestamps: list[TimestampEntry],
    warning: str,
) -> SEOResult:
    """Build deterministic SEO metadata when GEMINI_API_KEY is unavailable or fails."""
    clean_theme = theme.strip() or "Lofi Beats para Estudiar y Relajarse"
    title = f"{clean_theme} | Mix Lofi {duration_minutes} Minutos"[:100]
    intro = (
        f"Sumérgete en esta sesión de {duration_minutes} minutos inspirada en: {clean_theme}. "
        "Ideal para estudiar, programar, leer o desconectar con transiciones suaves."
    )
    outro = (
        "Si disfrutaste esta mezcla, suscríbete y activa la campanita para más sesiones lofi.\n"
        "#lofi #lofibeats #musica #estudiar #chill"
    )
    timestamps_block = format_timestamps_block(timestamps)
    tags = [
        "lofi",
        "lofi hip hop",
        "beats para estudiar",
        "musica para estudiar",
        "lofi chill",
        "study beats",
        "musica relajante",
        "lofi mix",
        clean_theme.lower()[:40],
        "ambient lofi",
        "focus music",
        "chillhop",
    ]
    deduped_tags = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
    return {
        "title": title,
        "description": assemble_youtube_description(intro, timestamps_block, outro),
        "tags": deduped_tags,
        "tags_csv": ", ".join(deduped_tags),
        "seo_source": "fallback",
        "seo_warning": warning,
    }


def generate_youtube_seo(
    theme: str,
    duration_minutes: int,
    timestamps: list[TimestampEntry],
    has_ambient: bool = False,
) -> SEOResult:
    """Generate YouTube SEO title, description with exact timestamps, and tags via Gemini API."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key in PLACEHOLDER_API_KEYS:
        return _fallback_seo(
            theme=theme,
            duration_minutes=duration_minutes,
            timestamps=timestamps,
            warning="GEMINI_API_KEY no configurada en .env; se generó SEO local con timestamps exactos.",
        )

    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    timestamps_block = format_timestamps_block(timestamps)
    ambient_note = "Incluye capa de sonido ambiental de fondo.\n" if has_ambient else ""

    prompt = (
        "Eres un experto en SEO para canales de música Lofi y Ambient en YouTube.\n"
        f"Temática del video: {theme}\n"
        f"Duración total: {duration_minutes} minutos\n"
        f"{ambient_note}"
        f"Tracklist con timestamps exactos:\n{timestamps_block}\n\n"
        "Genera en el idioma principal de la temática:\n"
        "1. 'title': un título atractivo, emocional y optimizado para CTR/SEO en YouTube (máximo 95 caracteres).\n"
        "2. 'intro_description': 2 párrafos breves y evocadores con palabras clave naturales para posicionamiento.\n"
        "3. 'outro_description': cierre breve invitando a suscribirse/comentar y 4-6 hashtags relevantes.\n"
        "4. 'tags': lista de 15 etiquetas SEO variadas (mezcla de long-tail y generales) sin símbolo #.\n"
        "No repitas la lista de timestamps dentro de intro_description ni outro_description porque se insertará automáticamente."
    )

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=YouTubeSEO,
                temperature=0.7,
            ),
        )
        parsed = response.parsed
        if isinstance(parsed, YouTubeSEO):
            seo_data = parsed
        elif response.text:
            seo_data = YouTubeSEO.model_validate_json(response.text)
        else:
            raise ValueError("Gemini devolvió una respuesta vacía.")

        cleaned_tags = list(dict.fromkeys(tag.strip().lstrip("#") for tag in seo_data.tags if tag.strip()))
        if not cleaned_tags:
            cleaned_tags = ["lofi", "lofi beats", "musica para estudiar", "chill"]

        description = assemble_youtube_description(
            intro=seo_data.intro_description,
            timestamps_block=timestamps_block,
            outro=seo_data.outro_description,
        )

        return {
            "title": seo_data.title.strip()[:100],
            "description": description,
            "tags": cleaned_tags,
            "tags_csv": ", ".join(cleaned_tags),
            "seo_source": "gemini",
            "seo_warning": None,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo al llamar a la API de Gemini; usando SEO de respaldo.")
        return _fallback_seo(
            theme=theme,
            duration_minutes=duration_minutes,
            timestamps=timestamps,
            warning=f"No se pudo conectar con Gemini ({exc}); se generó SEO de respaldo con timestamps exactos.",
        )
