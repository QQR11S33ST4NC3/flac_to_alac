#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FLAC → ALAC Converter with automatic cover art & metadata fetching.
Designed to be extensible for future output formats.
"""

from __future__ import annotations

import sys
import os
import subprocess
import importlib
import shutil
from pathlib import Path

# ----------------------------------------------------------------------
# 1. Auto-install missing Python packages
# ----------------------------------------------------------------------
REQUIRED_PACKAGES = {
    "PyQt6": "PyQt6",
    "mutagen": "mutagen",
    "musicbrainzngs": "musicbrainzngs",
}


def ensure_packages() -> None:
    missing = []
    for import_name, package_name in REQUIRED_PACKAGES.items():
        try:
            importlib.import_module(import_name)
        except ImportError:
            missing.append(package_name)

    if not missing:
        return

    if os.environ.get("_F2A_BOOTSTRAPPED") == "1":
        raise SystemExit(
            "Не удалось установить следующие пакеты:\n  "
            + "\n  ".join(missing)
            + f"\n\nУстановите вручную:\n  {sys.executable} -m pip install --user "
            + " ".join(missing)
        )

    print(f"Installing missing packages: {', '.join(missing)}")
    subprocess.check_call([
        sys.executable, "-m", "pip", "install",
        "--user", "--no-warn-script-location", *missing,
    ])

    os.environ["_F2A_BOOTSTRAPPED"] = "1"
    if sys.platform == "win32":
        rc = subprocess.call([sys.executable, *sys.argv])
        sys.exit(rc)
    else:
        os.execv(sys.executable, [sys.executable, *sys.argv])


ensure_packages()

# ----------------------------------------------------------------------
# 2. Third-party imports
# ----------------------------------------------------------------------
import musicbrainzngs
from mutagen.flac import FLAC
from mutagen.mp4 import MP4, MP4Cover
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QFileDialog, QListWidget, QProgressBar,
    QLabel, QMessageBox, QComboBox, QLineEdit, QCheckBox,
)
from PyQt6.QtCore import QThread, pyqtSignal

# ----------------------------------------------------------------------
# 3. MusicBrainz setup
# ----------------------------------------------------------------------
musicbrainzngs.set_useragent(
    "FlacToAlacApp", "1.0",
    "https://example.com/contact"
)

# ----------------------------------------------------------------------
# 4. Domain / conversion logic (extensible)
# ----------------------------------------------------------------------
class AudioConverter:
    display_name = "Unknown"
    extension = ".bin"

    def build_ffmpeg_command(self, input_path: Path, output_path: Path) -> list[str]:
        # FIXED: unpack _codec_args() with *
        return [
            "ffmpeg", "-y",
            "-i", str(input_path),
            "-map", "0:a",
            "-map_metadata", "0",
            *self._codec_args(),
            str(output_path),
        ]

    def _codec_args(self) -> list[str]:
        raise NotImplementedError


class AlacConverter(AudioConverter):
    display_name = "Apple Lossless (ALAC)"
    extension = ".m4a"

    def _codec_args(self) -> list[str]:
        return ["-c:a", "alac"]


CONVERTERS: dict[str, AudioConverter] = {
    "ALAC (.m4a)": AlacConverter(),
    # "MP3 (.mp3)": Mp3Converter(),
    # "AAC (.m4a)": AacConverter(),
}

# ----------------------------------------------------------------------
# 5. Metadata & cover-art helper
# ----------------------------------------------------------------------
class MetadataHelper:
    # Class-level cache so we look up each album only once per session.
    _album_cache: dict[tuple, dict | None] = {}

    # ---------- FLAC reading ----------
    @staticmethod
    def read_flac_metadata(file_path: Path) -> dict:
        audio = FLAC(file_path)
        tags = audio.tags or {}

        def first(*keys):
            for k in keys:
                vals = tags.get(k)
                if vals:
                    return vals[0]
            return None

        artwork = None
        if audio.pictures:
            artwork = audio.pictures[0].data

        return {
            "title":       first("title"),
            "artist":      first("artist"),
            "album":       first("album"),
            "albumartist": first("albumartist", "album artist", "album_artist"),
            "date":        first("date", "year"),
            "genre":       first("genre"),
            "tracknumber": first("tracknumber", "track"),
            "tracktotal":  first("tracktotal", "totaltracks"),
            "discnumber":  first("discnumber", "disc"),
            "disctotal":   first("disctotal", "totaldiscs"),
            "composer":    first("composer"),
            "compilation": first("compilation"),
            "artwork":     artwork,
        }

    # ---------- Image validation ----------
    @staticmethod
    def is_valid_image(data: bytes) -> str | None:
        if not data or len(data) < 12:
            return None
        if data[:3] == b"\xff\xd8\xff":
            return "jpeg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "png"
        return None

    # ---------- Cover fetching ----------
    @staticmethod
    def fetch_cover_art(title, artist, album) -> bytes | None:
        strategies = []
        if artist and album:
            strategies.append(f'artist:"{artist}" AND release:"{album}"')
        if album:
            strategies.append(f'release:"{album}"')
        if artist and title:
            strategies.append(f'artist:"{artist}" AND recording:"{title}"')
        if title:
            strategies.append(f'recording:"{title}"')

        if not strategies:
            print("  [cover] no usable metadata for search")
            return None

        for query in strategies:
            try:
                print(f"  [cover] search: {query}")
                result = musicbrainzngs.search_releases(query=query, limit=5)
                for release in result.get("release-list", []):
                    rid = release["id"]
                    try:
                        data = musicbrainzngs.get_image_front(rid)
                    except Exception as exc:
                        print(f"  [cover] release {rid}: {exc}")
                        continue
                    fmt = MetadataHelper.is_valid_image(data)
                    if fmt:
                        print(f"  [cover] found ({fmt}, {len(data)} bytes) via {rid}")
                        return data
                    else:
                        print(f"  [cover] release {rid}: not a valid image")
            except Exception as exc:
                print(f"  [cover] query failed: {exc}")

        print("  [cover] no cover found")
        return None

    # ---------- MusicBrainz metadata enrichment ----------
    @staticmethod
    def _get_album_info(artist: str, album: str) -> dict | None:
        """Fetch full release info from MusicBrainz. Cached per (artist, album)."""
        key = (
            (artist or "").lower().strip(),
            (album or "").lower().strip(),
        )
        if key in MetadataHelper._album_cache:
            return MetadataHelper._album_cache[key]

        if not (artist and album):
            MetadataHelper._album_cache[key] = None
            return None

        try:
            query = f'artist:"{artist}" AND release:"{album}"'
            print(f"  [metadata] search: {query}")
            result = musicbrainzngs.search_releases(query=query, limit=3)
            releases = result.get("release-list", [])
            if not releases:
                MetadataHelper._album_cache[key] = None
                return None

            release_id = releases[0]["id"]
            detail = musicbrainzngs.get_release_by_id(
                release_id,
                includes=[
                    "artist-credits",
                    "recordings",
                    "genres",
                    "tags",
                    "release-groups",
                ],
            )
            rel = detail.get("release", {})
            MetadataHelper._album_cache[key] = rel
            print(f"  [metadata] found release {release_id}")
            return rel

        except Exception as exc:
            print(f"  [metadata] album lookup failed: {exc}")
            MetadataHelper._album_cache[key] = None
            return None

    @staticmethod
    def fetch_metadata_from_internet(title: str, artist: str, album: str) -> dict:
        """Return dict of enriched tags (only keys with real values)."""
        rel = MetadataHelper._get_album_info(artist, album)
        if not rel:
            return {}

        enriched: dict[str, str] = {}

        # Album artist from artist-credit
        artist_credit = rel.get("artist-credit", [])
        if artist_credit:
            albumartist = "".join(
                (a.get("name", "") or "") + (a.get("joinphrase", "") or "")
                for a in artist_credit
            ).strip()
            if albumartist:
                enriched["albumartist"] = albumartist

        # Date
        if rel.get("date"):
            enriched["date"] = rel["date"]

        # Genre (from tags, sorted by popularity)
        tags = rel.get("tag-list", [])
        if tags:
            tags_sorted = sorted(
                tags, key=lambda t: int(t.get("count", 0)), reverse=True
            )
            enriched["genre"] = tags_sorted[0].get("name", "").title()

        # Mediums (discs) and tracks
        medium_list = rel.get("medium-list", [])
        if medium_list:
            enriched["disctotal"] = str(len(medium_list))
            total_tracks = sum(len(m.get("track-list", [])) for m in medium_list)
            if total_tracks:
                enriched["tracktotal"] = str(total_tracks)

            # Match this specific track by title
            title_lower = (title or "").lower().strip()
            if title_lower:
                for medium_idx, medium in enumerate(medium_list, 1):
                    for track in medium.get("track-list", []):
                        rec_title = (
                            track.get("recording", {}).get("title", "") or ""
                        ).lower().strip()
                        if rec_title == title_lower:
                            enriched["tracknumber"] = track.get("number", "")
                            enriched["discnumber"] = str(medium_idx)
                            break

        return enriched

    # ---------- M4A writing ----------
    @staticmethod
    def write_m4a_tags(
        m4a_path: Path,
        meta: dict,
        cover_bytes: bytes | None,
        cover_format: str | None,
    ) -> None:
        audio = MP4(m4a_path)

        if meta.get("title"):
            audio["\xa9nam"] = [str(meta["title"])]
        if meta.get("artist"):
            audio["\xa9ART"] = [str(meta["artist"])]
        if meta.get("album"):
            audio["\xa9alb"] = [str(meta["album"])]
        if meta.get("date"):
            audio["\xa9day"] = [str(meta["date"])]
        if meta.get("genre"):
            audio["\xa9gen"] = [str(meta["genre"])]
        if meta.get("composer"):
            audio["\xa9wrt"] = [str(meta["composer"])]

        # Album Artist: critical for Apple Music grouping
        album_artist = meta.get("albumartist") or meta.get("artist")
        if album_artist:
            audio["aART"] = [str(album_artist)]

        trkn = MetadataHelper._parse_pair(
            meta.get("tracknumber"), meta.get("tracktotal")
        )
        if trkn:
            audio["trkn"] = [trkn]

        disk = MetadataHelper._parse_pair(
            meta.get("discnumber"), meta.get("disctotal")
        )
        if disk:
            audio["disk"] = [disk]

        comp = (meta.get("compilation") or "").lower()
        if comp in ("1", "true", "yes"):
            audio["cpil"] = True

        if cover_bytes and cover_format:
            fmt = (
                MP4Cover.FORMAT_PNG if cover_format == "png"
                else MP4Cover.FORMAT_JPEG
            )
            audio["covr"] = [MP4Cover(cover_bytes, imageformat=fmt)]

        audio.save()

    @staticmethod
    def _parse_pair(number, total) -> tuple[int, int] | None:
        if not number:
            return None
        try:
            s = str(number)
            if "/" in s:
                n, t = s.split("/", 1)
                return (int(n), int(t))
            n = int(s)
            t = int(total) if total else 0
            return (n, t)
        except (ValueError, TypeError):
            return None


# ----------------------------------------------------------------------
# 6. Worker thread
# ----------------------------------------------------------------------
class ConversionWorker(QThread):
    progress = pyqtSignal(int, int)
    file_done = pyqtSignal(str, bool, str)
    finished = pyqtSignal()

    def __init__(
        self,
        files,
        output_dir: Path,
        converter: AudioConverter,
        use_existing_cover: bool = True,
        fetch_missing_cover: bool = True,
        enrich_metadata: bool = True,
    ):
        super().__init__()
        self.files = files
        self.output_dir = output_dir
        self.converter = converter
        self.use_existing_cover = use_existing_cover
        self.fetch_missing_cover = fetch_missing_cover
        self.enrich_metadata = enrich_metadata

    def run(self):
        total = len(self.files)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        for idx, flac_path in enumerate(self.files, 1):
            self.progress.emit(idx, total)
            print(f"\n[{idx}/{total}] {flac_path.name}")
            try:
                self._process_one(flac_path)
                self.file_done.emit(flac_path.name, True, "")
            except Exception as exc:
                print(f"  ERROR: {exc}")
                self.file_done.emit(flac_path.name, False, str(exc))

        self.finished.emit()

    def _process_one(self, flac_path: Path):
        output_path = self.output_dir / (flac_path.stem + self.converter.extension)

        # 1. Read FLAC tags
        meta = MetadataHelper.read_flac_metadata(flac_path)
        print(
            f"  title={meta['title']!r} album={meta['album']!r} "
            f"artist={meta['artist']!r} albumartist={meta['albumartist']!r}"
        )

        # 2. Optionally enrich from MusicBrainz
        if self.enrich_metadata:
            enriched = MetadataHelper.fetch_metadata_from_internet(
                meta.get("title"), meta.get("artist"), meta.get("album")
            )
            if enriched:
                # Fill gaps only — existing FLAC tags win
                for k, v in enriched.items():
                    if not meta.get(k):
                        meta[k] = v
                print(f"  [metadata] enriched: {enriched}")

        # 3. Determine cover
        cover_bytes = None
        cover_format = None

        if self.use_existing_cover and meta.get("artwork"):
            fmt = MetadataHelper.is_valid_image(meta["artwork"])
            if fmt:
                cover_bytes = meta["artwork"]
                cover_format = fmt
                print(f"  cover: embedded ({fmt})")

        if cover_bytes is None and self.fetch_missing_cover:
            fetched = MetadataHelper.fetch_cover_art(
                meta.get("title"), meta.get("artist"), meta.get("album")
            )
            if fetched:
                fmt = MetadataHelper.is_valid_image(fetched)
                if fmt:
                    cover_bytes = fetched
                    cover_format = fmt

        # 4. Convert audio via FFmpeg
        if output_path.exists():
            output_path.unlink()

        cmd = self.converter.build_ffmpeg_command(flac_path, output_path)
        print(f"  ffmpeg: {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            err = proc.stderr.strip().splitlines()[-1] if proc.stderr else "ffmpeg error"
            raise RuntimeError(err)
        if not output_path.exists():
            raise RuntimeError("ffmpeg finished but output file missing")

        # 5. Write correct iTunes atoms + cover
        MetadataHelper.write_m4a_tags(output_path, meta, cover_bytes, cover_format)
        print(f"  wrote tags: {output_path.name}")

        # 6. Save cover file alongside M4A
        if cover_bytes and cover_format:
            ext = ".png" if cover_format == "png" else ".jpg"
            cover_file = output_path.with_suffix(ext)
            cover_file.write_bytes(cover_bytes)
            print(f"  saved cover: {cover_file.name}")


# ----------------------------------------------------------------------
# 7. Main GUI
# ----------------------------------------------------------------------
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FLAC → ALAC Converter")
        self.resize(780, 600)
        self.input_dir: Path | None = None
        self.output_dir: Path | None = None
        self.worker: ConversionWorker | None = None

        self._check_ffmpeg()
        self._build_ui()

    def _check_ffmpeg(self):
        if shutil.which("ffmpeg") is None:
            QMessageBox.critical(
                self, "FFmpeg not found",
                "FFmpeg is required but was not found in PATH.\n"
                "Please install FFmpeg and restart the app.\n\n"
                "macOS:   brew install ffmpeg\n"
                "Windows: https://ffmpeg.org/download.html"
            )

    def _build_ui(self):
        layout = QVBoxLayout()

        # --- Input directory ---
        input_row = QHBoxLayout()
        self.input_label = QLineEdit()
        self.input_label.setPlaceholderText("Source folder with FLAC files…")
        self.input_label.setReadOnly(True)
        input_btn = QPushButton("Choose source folder")
        input_btn.clicked.connect(self._choose_input_dir)
        input_row.addWidget(QLabel("Source:"))
        input_row.addWidget(self.input_label, 1)
        input_row.addWidget(input_btn)
        layout.addLayout(input_row)

        # --- Output directory ---
        output_row = QHBoxLayout()
        self.output_label = QLineEdit()
        self.output_label.setPlaceholderText("Destination folder for ALAC files…")
        self.output_label.setReadOnly(True)
        output_btn = QPushButton("Choose output folder")
        output_btn.clicked.connect(self._choose_output_dir)
        output_row.addWidget(QLabel("Output:"))
        output_row.addWidget(self.output_label, 1)
        output_row.addWidget(output_btn)
        layout.addLayout(output_row)

        # --- Format selector ---
        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("Output format:"))
        self.format_combo = QComboBox()
        self.format_combo.addItems(list(CONVERTERS.keys()))
        format_row.addWidget(self.format_combo)
        format_row.addStretch()
        layout.addLayout(format_row)

        # --- Cover art options ---
        cover_row = QHBoxLayout()
        self.keep_embedded = QComboBox()
        self.keep_embedded.addItems(
            ["Keep embedded cover if present", "Ignore embedded cover"]
        )
        self.fetch_missing = QComboBox()
        self.fetch_missing.addItems(
            ["Fetch missing cover from internet", "Do not fetch cover"]
        )
        cover_row.addWidget(QLabel("Cover:"))
        cover_row.addWidget(self.keep_embedded)
        cover_row.addWidget(self.fetch_missing)
        layout.addLayout(cover_row)

        # --- Metadata enrichment option ---
        meta_row = QHBoxLayout()
        self.enrich_meta = QCheckBox(
            "Enrich metadata from MusicBrainz (Album Artist, Year, Genre, Track/Disc numbers)"
        )
        self.enrich_meta.setChecked(True)
        meta_row.addWidget(self.enrich_meta)
        layout.addLayout(meta_row)

        # --- File list ---
        layout.addWidget(QLabel("FLAC files found:"))
        self.file_list = QListWidget()
        layout.addWidget(self.file_list, 1)

        # --- Progress ---
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        layout.addWidget(self.progress)

        # --- Convert button ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.convert_btn = QPushButton("▶ Convert")
        self.convert_btn.clicked.connect(self._start_conversion)
        self.convert_btn.setEnabled(False)
        btn_row.addWidget(self.convert_btn)
        layout.addLayout(btn_row)

        self.setLayout(layout)

    def _choose_input_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose source folder")
        if not folder:
            return
        self.input_dir = Path(folder)
        self.input_label.setText(folder)
        self._scan_input_dir()

    def _choose_output_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder")
        if not folder:
            return
        self.output_dir = Path(folder)
        self.output_label.setText(folder)
        self._update_convert_button()

    def _scan_input_dir(self):
        self.file_list.clear()
        if not self.input_dir:
            return
        for f in sorted(self.input_dir.rglob("*.flac")):
            self.file_list.addItem(str(f.relative_to(self.input_dir)))
        self._update_convert_button()

    def _update_convert_button(self):
        self.convert_btn.setEnabled(
            self.file_list.count() > 0 and self.output_dir is not None
        )

    def _start_conversion(self):
        if not self.input_dir or not self.output_dir:
            return

        files = [
            self.input_dir / self.file_list.item(i).text()
            for i in range(self.file_list.count())
        ]

        converter = CONVERTERS[self.format_combo.currentText()]
        use_embedded = self.keep_embedded.currentIndex() == 0
        fetch_missing = self.fetch_missing.currentIndex() == 0
        enrich_meta = self.enrich_meta.isChecked()

        self.worker = ConversionWorker(
            files=files,
            output_dir=self.output_dir,
            converter=converter,
            use_existing_cover=use_embedded,
            fetch_missing_cover=fetch_missing,
            enrich_metadata=enrich_meta,
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.file_done.connect(self._on_file_done)
        self.worker.finished.connect(self._on_finished)

        self.convert_btn.setEnabled(False)
        self.progress.setMaximum(len(files))
        self.progress.setValue(0)
        self.worker.start()

    def _on_progress(self, current: int, total: int):
        self.progress.setValue(current)

    def _on_file_done(self, filename: str, success: bool, message: str):
        status = "✅" if success else "❌"
        print(f"{status} {filename} — {message}")

    def _on_finished(self):
        self.convert_btn.setEnabled(True)
        QMessageBox.information(
            self, "Done", "Conversion finished. Check console for details."
        )


# ----------------------------------------------------------------------
# 8. Entry point
# ----------------------------------------------------------------------
def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()