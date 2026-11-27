"""
Sequential GPU model loading/unloading for 6GB VRAM.
Ensures only one AI model is loaded at any time.

Loading order per job:
  1. FFmpeg (CPU/GPU encoder — no model)
  2. faster-whisper (~2GB VRAM) → unload
  3. Ollama Llama 3.1 8B (~5GB VRAM) → unload
  4. Ollama LLaVA (~5GB VRAM) → unload
  5. API uploads (no model)
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from enum import Enum
from typing import Generator

import ollama as ollama_client

from core.config import settings
from core.logger import get_logger

log = get_logger("model_mgr")


class ModelType(str, Enum):
    NONE = "none"
    WHISPER = "faster-whisper"
    LLAMA = "llama"
    LLAVA = "llava"


class ModelManager:
    """
    Manages sequential GPU model loading.
    Thread-safe — only one model can be loaded at a time.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._current_model: ModelType = ModelType.NONE
        self._whisper_model = None  # faster-whisper model instance

    @property
    def current_model(self) -> ModelType:
        return self._current_model

    def unload_all(self):
        """Unload whatever model is currently in VRAM."""
        with self._lock:
            self._unload_current()

    def _unload_current(self):
        """Internal unload without lock (caller must hold lock)."""
        if self._current_model == ModelType.NONE:
            return

        log.info("Unloading model: %s", self._current_model)

        if self._current_model == ModelType.WHISPER:
            self._whisper_model = None
            # Force garbage collection to free VRAM
            import gc
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass

        elif self._current_model in (ModelType.LLAMA, ModelType.LLAVA):
            # Tell Ollama to unload the model from VRAM
            model_name = self._get_ollama_model_name(self._current_model)
            try:
                ollama_client.generate(model=model_name, prompt="", keep_alive=0)
                log.info("Ollama model %s unloaded from VRAM", model_name)
            except Exception as e:
                log.warning("Could not unload Ollama model %s: %s", model_name, e)

        self._current_model = ModelType.NONE
        # Brief pause to let VRAM fully release
        time.sleep(1)

    def _get_ollama_model_name(self, model_type: ModelType) -> str:
        if model_type == ModelType.LLAMA:
            return settings.ollama.text_model
        elif model_type == ModelType.LLAVA:
            return settings.ollama.vision_model
        return ""

    @contextmanager
    def load_whisper(self, model_size: str = "base", device: str = "cuda",
                     compute_type: str = "float16") -> Generator:
        """
        Load faster-whisper model into VRAM.
        Yields the model instance, unloads on exit.

        Usage:
            with model_manager.load_whisper() as model:
                segments, info = model.transcribe("audio.wav")
        """
        with self._lock:
            self._unload_current()
            log.info("Loading faster-whisper (%s) on %s", model_size, device)

            from faster_whisper import WhisperModel
            self._whisper_model = WhisperModel(
                model_size, device=device, compute_type=compute_type
            )
            self._current_model = ModelType.WHISPER
            log.info("faster-whisper loaded (~2GB VRAM)")

        try:
            yield self._whisper_model
        finally:
            with self._lock:
                self._unload_current()

    @contextmanager
    def load_llama(self) -> Generator:
        """
        Ensure Ollama Llama model is loaded and ready.
        Yields the model name string for use with ollama.chat() / ollama.generate().

        Usage:
            with model_manager.load_llama() as model_name:
                response = ollama.chat(model=model_name, messages=[...])
        """
        with self._lock:
            self._unload_current()
            model_name = settings.ollama.text_model
            log.info("Loading Ollama %s (~5GB VRAM)", model_name)

            # Warm up the model — Ollama loads it on first request
            try:
                ollama_client.generate(model=model_name, prompt="Hi", keep_alive="5m")
                self._current_model = ModelType.LLAMA
                log.info("Ollama %s loaded and ready", model_name)
            except Exception as e:
                log.error("Failed to load Ollama %s: %s", model_name, e)
                raise RuntimeError(f"Cannot load Ollama model {model_name}. Is Ollama running?") from e

        try:
            yield model_name
        finally:
            with self._lock:
                self._unload_current()

    @contextmanager
    def load_llava(self) -> Generator:
        """
        Ensure Ollama LLaVA vision model is loaded and ready.
        Yields the model name string for use with ollama.chat().

        Usage:
            with model_manager.load_llava() as model_name:
                response = ollama.chat(model=model_name, messages=[{
                    "role": "user",
                    "content": "Describe this frame",
                    "images": [base64_image]
                }])
        """
        with self._lock:
            self._unload_current()
            model_name = settings.ollama.vision_model
            log.info("Loading Ollama %s (~5GB VRAM)", model_name)

            try:
                ollama_client.generate(model=model_name, prompt="Hi", keep_alive="5m")
                self._current_model = ModelType.LLAVA
                log.info("Ollama %s loaded and ready", model_name)
            except Exception as e:
                log.error("Failed to load Ollama %s: %s", model_name, e)
                raise RuntimeError(f"Cannot load Ollama model {model_name}. Is Ollama running?") from e

        try:
            yield model_name
        finally:
            with self._lock:
                self._unload_current()

    def status(self) -> dict:
        """Get current model manager status."""
        return {
            "current_model": self._current_model.value,
            "max_vram_gb": settings.gpu.max_vram_gb,
            "sequential_loading": settings.gpu.sequential_loading,
        }


# Singleton
model_manager = ModelManager()
