# -*- coding: utf-8 -*-
"""Базовый класс конвертера и реестр.

Чтобы добавить новый формат — создайте подкласс BaseConverter
и повесьте на него декоратор @register_converter.
"""

from __future__ import annotations

from pathlib import Path


# name -> class
CONVERTERS: dict[str, type["BaseConverter"]] = {}


def register_converter(cls: type["BaseConverter"]) -> type["BaseConverter"]:
    CONVERTERS[cls.display_name] = cls
    return cls


class BaseConverter:
    """Преобразует один входной аудиофайл в выходной.

    Подкласс настраивает только codec-specific аргументы FFmpeg.
    Всё остальное (map, metadata, вывод) — в базовом классе.
    """

    display_name: str = "Unknown"
    extension: str = ".bin"

    def build_ffmpeg_command(
        self, input_path: Path, output_path: Path
    ) -> list[str]:
        return [
            "ffmpeg", "-y",
            "-i", str(input_path),
            "-map", "0:a",
            "-map_metadata", "0",
            *self.codec_args(),
            str(output_path),
        ]

    def codec_args(self) -> list[str]:
        raise NotImplementedError