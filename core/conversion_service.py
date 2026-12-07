
# -*- coding: utf-8 -*-
"""Оркестрация конвертации одного файла: чтение тегов → обогащение →
обложка → ffmpeg → запись атомов → сохранение картинки рядом."""

from __future__ import annotations

import subprocess
from pathlib import Path

from core.base_converter import BaseConverter
from core.metadata_helper import MetadataHelper


class ConversionService:
    def __init__(
        self,
        converter: BaseConverter,
        output_dir: Path,
        use_existing_cover: bool = True,
        fetch_missing_cover: bool = True,
        enrich_metadata: bool = True,
    ):
        self.converter = converter
        self.output_dir = output_dir
        self.use_existing_cover = use_existing_cover
        self.fetch_missing_cover = fetch_missing_cover
        self.enrich_metadata = enrich_metadata
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def process_file(self, input_path: Path) -> Path:
        output_path = self.output_dir / (
            input_path.stem + self.converter.extension
        )

        meta = MetadataHelper.read_flac_metadata(input_path)
        print(
            f"  title={meta['title']!r} album={meta['album']!r} "
            f"artist={meta['artist']!r} albumartist={meta['albumartist']!r}"
        )

        if self.enrich_metadata:
            enriched = MetadataHelper.fetch_metadata_from_internet(
                meta.get("title"), meta.get("artist"), meta.get("album")
            )
            if enriched:
                for k, v in enriched.items():
                    if not meta.get(k):
                        meta[k] = v
                print(f"  [metadata] enriched: {enriched}")

        cover_bytes, cover_format = self._resolve_cover(meta)

        if output_path.exists():
            output_path.unlink()

        cmd = self.converter.build_ffmpeg_command(input_path, output_path)
        print(f"  ffmpeg: {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            err = (
                proc.stderr.strip().splitlines()[-1]
                if proc.stderr else "ffmpeg error"
            )
            raise RuntimeError(err)
        if not output_path.exists():
            raise RuntimeError("ffmpeg finished but output missing")

        MetadataHelper.write_m4a_tags(
            output_path, meta, cover_bytes, cover_format
        )
        print(f"  wrote tags: {output_path.name}")

        if cover_bytes and cover_format:
            ext = ".png" if cover_format == "png" else ".jpg"
            cover_file = output_path.with_suffix(ext)
            cover_file.write_bytes(cover_bytes)
            print(f"  saved cover: {cover_file.name}")

        return output_path

    def _resolve_cover(self, meta: dict) -> tuple[bytes | None, str | None]:
        if self.use_existing_cover and meta.get("artwork"):
            fmt = MetadataHelper.is_valid_image(meta["artwork"])
            if fmt:
                print(f"  cover: embedded ({fmt})")
                return meta["artwork"], fmt

        if self.fetch_missing_cover:
            fetched = MetadataHelper.fetch_cover_art(
                meta.get("title"), meta.get("artist"), meta.get("album")
            )
            if fetched:
                fmt = MetadataHelper.is_valid_image(fetched)
                if fmt:
                    return fetched, fmt

        return None, None