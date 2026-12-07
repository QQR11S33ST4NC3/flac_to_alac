# -*- coding: utf-8 -*-
"""Все константы проекта. Импортирует только stdlib — можно безопасно
импортировать до установки зависимостей."""

REQUIRED_PACKAGES = {
    "PyQt6": "PyQt6",
    "mutagen": "mutagen",
    "musicbrainzngs": "musicbrainzngs",
}

# Расширения файлов, которые приложение принимает на входе.
INPUT_EXTENSIONS = [".flac"]

MUSICBRAINZ_USERAGENT = (
    "FlacToAlacApp",
    "1.0",
    "https://example.com/contact",
)

FFMPEG_MACOS_HINT = "brew install ffmpeg"
FFMPEG_WINDOWS_HINT = "https://ffmpeg.org/download.html"