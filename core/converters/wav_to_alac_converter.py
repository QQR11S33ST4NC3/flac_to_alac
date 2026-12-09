# -*- coding: utf-8 -*-
"""WAV → ALAC (.m4a, Apple Lossless)."""

from core.base_converter import BaseConverter, register_converter


@register_converter
class WavToAlacConverter(BaseConverter):
    display_name = "WAV → ALAC (.m4a)"
    extension = ".m4a"
    input_extensions = [".wav"]

    def codec_args(self) -> list[str]:
        return ["-c:a", "alac"]