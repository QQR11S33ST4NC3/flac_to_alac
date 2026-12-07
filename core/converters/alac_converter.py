# -*- coding: utf-8 -*-
"""FLAC → ALAC (.m4a, Apple Lossless)."""

from core.base_converter import BaseConverter, register_converter


@register_converter
class AlacConverter(BaseConverter):
    display_name = "Apple Lossless (ALAC)"
    extension = ".m4a"

    def codec_args(self) -> list[str]:
        return ["-c:a", "alac"]