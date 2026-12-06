# CONTEXTO.md — musIA-Studio

**musIA-Studio** es una aplicación web 100% local diseñada para producir videos largos de música lofi/ambient para YouTube con normalización profesional de audio, transiciones suaves, sonido ambiental opcional en capa continua, bucle de video sin recodificación y generación automática de SEO (título, descripción con timestamps exactos y tags) mediante la API de Gemini.

---

## Arquitectura del Proyecto

```text
musIA-Studio/
├── app/
│   ├── __init__.py
│   ├── main.py           # Servidor FastAPI, endpoints /, /health, /render y /download/{job_id}/video_final.mp4
│   ├── audio_video.py    # Motor FFmpeg/ffprobe: loudnorm, acrossfade 3s, mezcla ambiental amix, -stream_loop -1 -c:v copy
│   └── gemini_seo.py     # Cliente google-genai (GEMINI_API_KEY desde .env) + ensamblaje determinista de timestamps
├── static/
│   ├── index.html        # Interfaz minimalista HTML + Tailwind CSS (servida por FastAPI)
│   └── app.js            # Gestión de archivos, slider ambiental (15% default), progreso XHR y copiar SEO
├── tests/
│   └── test_logic.py     # Pruebas unitarias y de rutas FastAPI
├── .env.example          # Plantilla con GEMINI_API_KEY=tu_clave_aqui
├── .gitignore            # Ignora .env, venv/, __pycache__/, *.mp4, *.mp3, *.wav, renders/
├── requirements.txt      # Dependencias Python
└── CONTEXTO.md           # Este documento
```

### Flujo de Procesamiento (`POST /render`)
1. **Validación y almacenamiento temporal**: Recibe múltiples pistas (`.mp3`/`.wav`), 1 video corto (`.mp4`), una pista ambiental opcional (`.mp3`/`.wav` con volumen `0–100%`, por defecto `15%`), la temática y la duración objetivo (por defecto `45` minutos). Guarda los archivos en `renders/<job_id>/work/`.
2. **Normalización (`loudnorm`)**: Cada pista musical (y el audio ambiental si existe) se normaliza con `loudnorm=I=-16:TP=-1.5:LRA=11` a WAV estéreo de 44.1 kHz para garantizar volumen uniforme y compatibilidad entre pistas.
3. **Bucle con Crossfade de 3s y Timestamps exactos**: Se encadenan las pistas en orden cíclico usando `acrossfade=d=3:c1=tri:c2=tri` (procesado en bloques para evitar límites de filtros en duraciones largas) hasta cubrir la duración objetivo, calculando el inicio exacto de cada tema en formato `00:00` (o `H:MM:SS` a partir de 60 min).
4. **Capa ambiental opcional**: Si se subió sonido ambiental y su volumen es `> 0%`, se repite en bucle infinito (`-stream_loop -1`), se ajusta al porcentaje elegido (`volume=0.15` por defecto) y se mezcla sobre la música con `amix=inputs=2:duration=first:dropout_transition=0:normalize=0` + `alimiter=limit=0.98` + `afade` final a AAC (`192k`).
5. **Muxing de video rápido**: El `.mp4` corto se repite con `-stream_loop -1` y `-c:v copy` junto al audio maestro (`-t <duración_objetivo>`), logrando tiempos de render de pocos segundos y mínimo uso de CPU.
6. **SEO con Gemini**: Se envía la temática, duración y tracklist a `gemini-2.5-flash` usando `GEMINI_API_KEY` (cargada desde `.env` con `python-dotenv`). Los timestamps calculados por Python se inyectan de forma exacta en la descripción final. Si falta la API key o falla la red, se usa un SEO local de respaldo conservando los timestamps exactos.
7. **Limpieza**: Se elimina `renders/<job_id>/work/` inmediatamente y queda disponible `renders/<job_id>/video_final.mp4` para previsualizar y descargar.

---

## Requisitos Previos en Otro PC

1. **Python 3.10 o superior** (probado en Python 3.11 / 3.12).
2. **FFmpeg y FFprobe instalados en el sistema (`PATH`)**:
   - **Ubuntu / Debian**: `sudo apt update && sudo apt install -y ffmpeg`
   - **macOS (Homebrew)**: `brew install ffmpeg`
   - **Windows**: `winget install Gyan.FFmpeg` (y reiniciar la terminal para que `ffmpeg` y `ffprobe` estén en el `PATH`).
3. **API Key de Google Gemini** (desde Google AI Studio).

---

## Cómo Correr el Proyecto Localmente

1. **Clonar o copiar la carpeta del proyecto** y entrar en ella:
   ```bash
   cd musIA-Studio
   ```

2. **Crear y activar el entorno virtual**:
   - En Linux / macOS:
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```
   - En Windows (PowerShell):
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```

3. **Instalar dependencias**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Configurar variables de entorno**:
   ```bash
   cp .env.example .env
   ```
   Edita `.env` y coloca tu clave real:
   ```env
   GEMINI_API_KEY=tu_clave_real_de_gemini
   ```

5. **Iniciar el servidor local**:
   ```bash
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```

6. **Abrir la aplicación**:
   Ingresa en tu navegador a `http://127.0.0.1:8000`.

---

## Cómo Ejecutar los Tests

Con el entorno virtual activado (requiere `pytest` y `httpx` instalados):
```bash
python -m pytest -v
```
