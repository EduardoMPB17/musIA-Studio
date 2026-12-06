(() => {
  const audioInput = document.getElementById("audio-input");
  const audioDropzone = document.getElementById("audio-dropzone");
  const audioList = document.getElementById("audio-list");
  const audioCountPill = document.getElementById("audio-count-pill");

  const videoInput = document.getElementById("video-input");
  const videoDropzone = document.getElementById("video-dropzone");
  const videoPreviewBox = document.getElementById("video-preview-box");
  const videoPreview = document.getElementById("video-preview");
  const videoFileLabel = document.getElementById("video-file-label");
  const removeVideoBtn = document.getElementById("remove-video-btn");

  const ambientInput = document.getElementById("ambient-input");
  const ambientFileInfo = document.getElementById("ambient-file-info");
  const ambientFileLabel = document.getElementById("ambient-file-label");
  const ambientEmptyLabel = document.getElementById("ambient-empty-label");
  const removeAmbientBtn = document.getElementById("remove-ambient-btn");
  const ambientVolumeInput = document.getElementById("ambient-volume");
  const ambientVolumeValue = document.getElementById("ambient-volume-value");

  const themeInput = document.getElementById("theme-input");
  const durationInput = document.getElementById("duration-input");
  const durationPresets = document.querySelectorAll(".duration-preset");

  const renderForm = document.getElementById("render-form");
  const submitBtn = document.getElementById("submit-btn");

  const studioFormSection = document.getElementById("studio-form-section");
  const progressSection = document.getElementById("progress-section");
  const progressTitle = document.getElementById("progress-title");
  const progressSubtitle = document.getElementById("progress-subtitle");
  const progressBar = document.getElementById("progress-bar");
  const progressPercent = document.getElementById("progress-percent");
  const progressTimer = document.getElementById("progress-timer");

  const resultSection = document.getElementById("result-section");
  const resultVideo = document.getElementById("result-video");
  const downloadBtn = document.getElementById("download-btn");
  const newRenderBtn = document.getElementById("new-render-btn");
  const resultMetaBadge = document.getElementById("result-meta-badge");
  const seoSourceBadge = document.getElementById("seo-source-badge");
  const seoWarningBanner = document.getElementById("seo-warning-banner");
  const resultTitle = document.getElementById("result-title");
  const resultDescription = document.getElementById("result-description");
  const resultTags = document.getElementById("result-tags");

  const copyTitleBtn = document.getElementById("copy-title-btn");
  const copyDescBtn = document.getElementById("copy-desc-btn");
  const copyTagsBtn = document.getElementById("copy-tags-btn");

  const errorBanner = document.getElementById("error-banner");
  const errorMessage = document.getElementById("error-message");

  const badgeFfmpeg = document.getElementById("badge-ffmpeg");
  const badgeGemini = document.getElementById("badge-gemini");

  /** @type {{ file: File, title: string }[]} */
  let selectedAudios = [];
  /** @type {File | null} */
  let selectedVideo = null;
  /** @type {File | null} */
  let selectedAmbient = null;
  let videoObjectUrl = null;
  let currentTagsCsv = "";
  let timerInterval = null;

  function formatBytes(bytes) {
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function cleanTrackName(filename) {
    return filename.replace(/\.[^/.]+$/, "").replace(/[_]+/g, " ").replace(/\s+/g, " ").trim() || "Lofi Track";
  }

  function showError(msg) {
    errorMessage.textContent = msg;
    errorBanner.classList.remove("hidden");
  }

  function hideError() {
    errorBanner.classList.add("hidden");
    errorMessage.textContent = "";
  }

  async function refreshHealth() {
    try {
      const res = await fetch("/health");
      if (!res.ok) return;
      const data = await res.json();
      setStatusPill(badgeFfmpeg, data.ffmpeg_available, "FFmpeg listo", "FFmpeg no instalado");
      setStatusPill(badgeGemini, data.gemini_configured, "Gemini listo", "Gemini sin .env");
    } catch {
      // Ignore transient errors
    }
  }

  function setStatusPill(el, ok, okLabel, warnLabel) {
    const dotClass = ok ? "bg-emerald-400" : "bg-amber-400";
    const text = ok ? okLabel : warnLabel;
    el.innerHTML = `<span class="h-2 w-2 rounded-full ${dotClass}"></span> ${text}`;
  }

  function renderAudioList() {
    audioCountPill.textContent = `${selectedAudios.length} ${selectedAudios.length === 1 ? "pista" : "pistas"}`;
    audioList.innerHTML = "";

    selectedAudios.forEach((item, index) => {
      const row = document.createElement("div");
      row.className = "flex items-center gap-2 rounded-xl border border-white/10 bg-surface-950/80 px-3 py-2";

      const idxBadge = document.createElement("span");
      idxBadge.className = "w-5 text-center text-xs font-semibold text-slate-400";
      idxBadge.textContent = `${index + 1}.`;

      const titleInput = document.createElement("input");
      titleInput.type = "text";
      titleInput.value = item.title;
      titleInput.className = "min-w-0 flex-1 bg-transparent text-xs font-medium text-slate-100 outline-none focus:text-violet-300";
      titleInput.title = "Editar nombre del track para los timestamps";
      titleInput.addEventListener("input", (e) => {
        selectedAudios[index].title = e.target.value;
      });

      const sizeSpan = document.createElement("span");
      sizeSpan.className = "hidden text-[11px] text-slate-500 sm:inline";
      sizeSpan.textContent = formatBytes(item.file.size);

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.textContent = "↑";
      upBtn.disabled = index === 0;
      upBtn.className = "rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-white/10 disabled:opacity-30";
      upBtn.addEventListener("click", () => {
        if (index === 0) return;
        [selectedAudios[index - 1], selectedAudios[index]] = [selectedAudios[index], selectedAudios[index - 1]];
        renderAudioList();
      });

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.textContent = "↓";
      downBtn.disabled = index === selectedAudios.length - 1;
      downBtn.className = "rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-white/10 disabled:opacity-30";
      downBtn.addEventListener("click", () => {
        if (index === selectedAudios.length - 1) return;
        [selectedAudios[index + 1], selectedAudios[index]] = [selectedAudios[index], selectedAudios[index + 1]];
        renderAudioList();
      });

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.textContent = "✕";
      removeBtn.className = "rounded px-1.5 py-0.5 text-xs text-rose-400 hover:bg-rose-500/15";
      removeBtn.addEventListener("click", () => {
        selectedAudios.splice(index, 1);
        renderAudioList();
      });

      row.append(idxBadge, titleInput, sizeSpan, upBtn, downBtn, removeBtn);
      audioList.appendChild(row);
    });
  }

  function addAudioFiles(fileList) {
    hideError();
    const valid = [];
    for (const file of fileList) {
      const lower = file.name.toLowerCase();
      if (lower.endsWith(".mp3") || lower.endsWith(".wav")) {
        valid.push({ file, title: cleanTrackName(file.name) });
      } else {
        showError(`Archivo ignorado (${file.name}): solo se admiten .mp3 o .wav.`);
      }
    }
    selectedAudios = selectedAudios.concat(valid);
    renderAudioList();
  }

  function setVideoFile(file) {
    hideError();
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".mp4")) {
      showError("El video en bucle debe tener extensión .mp4.");
      return;
    }
    selectedVideo = file;
    if (videoObjectUrl) URL.revokeObjectURL(videoObjectUrl);
    videoObjectUrl = URL.createObjectURL(file);
    videoPreview.src = videoObjectUrl;
    videoFileLabel.textContent = `${file.name} (${formatBytes(file.size)})`;
    videoPreviewBox.classList.remove("hidden");
  }

  function clearVideoFile() {
    selectedVideo = null;
    videoInput.value = "";
    if (videoObjectUrl) {
      URL.revokeObjectURL(videoObjectUrl);
      videoObjectUrl = null;
    }
    videoPreview.removeAttribute("src");
    videoPreviewBox.classList.add("hidden");
  }

  function setAmbientFile(file) {
    hideError();
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".mp3") && !lower.endsWith(".wav")) {
      showError("El sonido ambiental debe ser un archivo .mp3 o .wav.");
      return;
    }
    selectedAmbient = file;
    ambientFileLabel.textContent = `${file.name} (${formatBytes(file.size)})`;
    ambientEmptyLabel.classList.add("hidden");
    ambientFileInfo.classList.remove("hidden");
    ambientFileInfo.classList.add("flex");
  }

  function clearAmbientFile() {
    selectedAmbient = null;
    ambientInput.value = "";
    ambientFileInfo.classList.add("hidden");
    ambientFileInfo.classList.remove("flex");
    ambientEmptyLabel.classList.remove("hidden");
  }

  function bindDropzone(zone, onFiles) {
    zone.addEventListener("dragover", (e) => {
      e.preventDefault();
      zone.classList.add("border-violet-400", "bg-surface-800");
    });
    zone.addEventListener("dragleave", () => {
      zone.classList.remove("border-violet-400", "bg-surface-800");
    });
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      zone.classList.remove("border-violet-400", "bg-surface-800");
      if (e.dataTransfer?.files?.length) onFiles(e.dataTransfer.files);
    });
  }

  audioInput.addEventListener("change", (e) => {
    if (e.target.files?.length) addAudioFiles(e.target.files);
    audioInput.value = "";
  });

  videoInput.addEventListener("change", (e) => {
    if (e.target.files?.[0]) setVideoFile(e.target.files[0]);
  });

  ambientInput.addEventListener("change", (e) => {
    if (e.target.files?.[0]) setAmbientFile(e.target.files[0]);
  });

  ambientVolumeInput.addEventListener("input", () => {
    ambientVolumeValue.textContent = `${ambientVolumeInput.value}%`;
  });

  removeVideoBtn.addEventListener("click", clearVideoFile);
  removeAmbientBtn.addEventListener("click", clearAmbientFile);

  bindDropzone(audioDropzone, addAudioFiles);
  bindDropzone(videoDropzone, (files) => setVideoFile(files[0]));

  durationPresets.forEach((btn) => {
    btn.addEventListener("click", () => {
      durationInput.value = btn.dataset.duration;
      durationPresets.forEach((p) => {
        p.classList.remove("border-violet-500/60", "bg-violet-500/20", "font-semibold", "text-violet-200");
        p.classList.add("border-slate-700", "bg-surface-950", "text-slate-300");
      });
      btn.classList.remove("border-slate-700", "bg-surface-950", "text-slate-300");
      btn.classList.add("border-violet-500/60", "bg-violet-500/20", "font-semibold", "text-violet-200");
    });
  });

  function startTimer() {
    const start = Date.now();
    progressTimer.textContent = "00:00";
    clearInterval(timerInterval);
    timerInterval = setInterval(() => {
      const elapsed = Math.floor((Date.now() - start) / 1000);
      const mins = String(Math.floor(elapsed / 60)).padStart(2, "0");
      const secs = String(elapsed % 60).padStart(2, "0");
      progressTimer.textContent = `${mins}:${secs}`;
    }, 1000);
  }

  function stopTimer() {
    clearInterval(timerInterval);
    timerInterval = null;
  }

  function copyWithFeedback(button, text, originalLabel) {
    navigator.clipboard.writeText(text).then(() => {
      button.textContent = "¡Copiado!";
      setTimeout(() => {
        button.textContent = originalLabel;
      }, 1800);
    });
  }

  copyTitleBtn.addEventListener("click", () => copyWithFeedback(copyTitleBtn, resultTitle.value, "Copiar título"));
  copyDescBtn.addEventListener("click", () => copyWithFeedback(copyDescBtn, resultDescription.value, "Copiar descripción"));
  copyTagsBtn.addEventListener("click", () => copyWithFeedback(copyTagsBtn, currentTagsCsv, "Copiar tags"));

  newRenderBtn.addEventListener("click", () => {
    resultSection.classList.add("hidden");
    studioFormSection.classList.remove("hidden");
    resultVideo.pause();
    resultVideo.removeAttribute("src");
    hideError();
  });

  renderForm.addEventListener("submit", (e) => {
    e.preventDefault();
    hideError();

    if (selectedAudios.length === 0) {
      showError("Debes seleccionar al menos un archivo de audio (.mp3 o .wav).");
      return;
    }
    if (!selectedVideo) {
      showError("Debes seleccionar un video corto en bucle (.mp4).");
      return;
    }
    const theme = themeInput.value.trim();
    if (!theme) {
      showError("Ingresa la temática del video.");
      return;
    }

    const formData = new FormData();
    const titles = [];
    selectedAudios.forEach((item) => {
      formData.append("audios", item.file);
      titles.push(item.title.trim() || cleanTrackName(item.file.name));
    });
    formData.append("track_titles", JSON.stringify(titles));
    formData.append("video", selectedVideo);
    if (selectedAmbient) {
      formData.append("ambient_audio", selectedAmbient);
    }
    formData.append("ambient_volume", ambientVolumeInput.value || "15");
    formData.append("theme", theme);
    formData.append("duration_minutes", durationInput.value || "45");

    studioFormSection.classList.add("hidden");
    resultSection.classList.add("hidden");
    progressSection.classList.remove("hidden");
    progressBar.style.width = "0%";
    progressPercent.textContent = "0%";
    progressTitle.textContent = "Enviando archivos a musIA-Studio...";
    progressSubtitle.textContent = "Preparando pistas para normalización y mezcla.";
    submitBtn.disabled = true;
    startTimer();

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/render", true);

    xhr.upload.addEventListener("progress", (event) => {
      if (!event.lengthComputable) return;
      const pct = Math.round((event.loaded / event.total) * 100);
      progressBar.style.width = `${pct}%`;
      progressPercent.textContent = `${pct}%`;
      if (pct >= 100) {
        progressTitle.textContent = "Renderizando con FFmpeg y Gemini...";
        progressSubtitle.textContent = "Aplicando loudnorm, crossfade 3s, bucle de video y generando SEO.";
      }
    });

    xhr.addEventListener("load", () => {
      stopTimer();
      submitBtn.disabled = false;
      progressSection.classList.add("hidden");

      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        // Ignore parse error
      }

      if (xhr.status >= 200 && xhr.status < 300 && data) {
        showResult(data);
      } else {
        studioFormSection.classList.remove("hidden");
        showError(data?.detail || `Error del servidor (HTTP ${xhr.status}).`);
      }
    });

    xhr.addEventListener("error", () => {
      stopTimer();
      submitBtn.disabled = false;
      progressSection.classList.add("hidden");
      studioFormSection.classList.remove("hidden");
      showError("Error de red al comunicarse con el backend local.");
    });

    xhr.send(formData);
  });

  function showResult(data) {
    resultVideo.src = data.download_url;
    downloadBtn.href = data.download_url;
    const ambientTag = data.ambient_enabled ? ` · Amb ${Math.round(data.ambient_volume)}%` : "";
    resultMetaBadge.textContent = `${data.duration_minutes} min · ${data.track_count} pistas${ambientTag}`;

    resultTitle.value = data.title || "";
    resultDescription.value = data.description || "";
    currentTagsCsv = data.tags_csv || "";

    seoSourceBadge.textContent = data.seo_source === "gemini" ? "Generado por Gemini" : "SEO local";
    if (data.seo_warning) {
      seoWarningBanner.textContent = data.seo_warning;
      seoWarningBanner.classList.remove("hidden");
    } else {
      seoWarningBanner.classList.add("hidden");
    }

    resultTags.innerHTML = "";
    (data.tags || []).forEach((tag) => {
      const chip = document.createElement("span");
      chip.className = "rounded-full border border-white/10 bg-surface-950 px-3 py-1 text-xs text-slate-300";
      chip.textContent = `#${tag}`;
      resultTags.appendChild(chip);
    });

    resultSection.classList.remove("hidden");
  }

  refreshHealth();
})();
