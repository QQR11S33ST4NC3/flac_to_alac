# -*- coding: utf-8 -*-
"""Все константы проекта. Импортирует только stdlib."""

REQUIRED_PACKAGES = {
    "PyQt6": "PyQt6",
    "mutagen": "mutagen",
    "musicbrainzngs": "musicbrainzngs",
}

# Поддерживаемые входные расширения (для сканирования папки в UI).
INPUT_EXTENSIONS = [".flac", ".wav"]

MUSICBRAINZ_USERAGENT = (
    "FlacToAlacApp",
    "1.0",
    "https://example.com/contact",
)

FFMPEG_MACOS_HINT = "brew install ffmpeg"
FFMPEG_WINDOWS_HINT = "https://ffmpeg.org/download.html"