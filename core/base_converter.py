# -*- coding: utf-8 -*-
"""Базовый класс конвертера и реестр."""

from __future__ import annotations

from pathlib import Path


CONVERTERS: dict[str, type["BaseConverter"]] = {}


def register_converter(cls: type["BaseConverter"]) -> type["BaseConverter"]:
    CONVERTERS[cls.display_name] = cls
    return cls


class BaseConverter:
    display_name: str = "Unknown"
    extension: str = ".bin"

    # Какие входные расширения принимает этот конвертер.
    # Пустой список = «любое, что умеет FFmpeg».
    input_extensions: list[str] = []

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

    def validate_input(self, path: Path) -> None:
        if self.input_extensions and path.suffix.lower() not in self.input_extensions:
            raise ValueError(
                f"{self.display_name} принимает только "
                f"{', '.join(self.input_extensions)}; "
                f"получено: {path.suffix}"
            )