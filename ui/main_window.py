# -*- coding: utf-8 -*-
"""Главное окно. Только UI — вся логика в core/."""

from __future__ import annotations

import shutil
from pathlib import Path

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QFileDialog, QListWidget, QProgressBar,
    QLabel, QMessageBox, QComboBox, QLineEdit, QCheckBox,
)

from config import INPUT_EXTENSIONS, FFMPEG_MACOS_HINT, FFMPEG_WINDOWS_HINT
from core.base_converter import CONVERTERS
from core.conversion_service import ConversionService
from ui.worker import ConversionWorker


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

    # ---------------- FFmpeg ----------------
    def _check_ffmpeg(self) -> None:
        if shutil.which("ffmpeg") is None:
            QMessageBox.critical(
                self, "FFmpeg not found",
                "FFmpeg is required but was not found in PATH.\n"
                "Please install FFmpeg and restart the app.\n\n"
                f"macOS:   {FFMPEG_MACOS_HINT}\n"
                f"Windows: {FFMPEG_WINDOWS_HINT}",
            )

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout()

        # --- Source ---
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

        # --- Destination ---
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

        # --- Format ---
        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("Output format:"))
        self.format_combo = QComboBox()
        self.format_combo.addItems(list(CONVERTERS.keys()))
        format_row.addWidget(self.format_combo)
        format_row.addStretch()
        layout.addLayout(format_row)

        # --- Cover options ---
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

        # --- Metadata enrichment ---
        meta_row = QHBoxLayout()
        self.enrich_meta = QCheckBox(
            "Enrich metadata from MusicBrainz "
            "(Album Artist, Year, Genre, Track/Disc numbers)"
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

        # --- Convert ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.convert_btn = QPushButton("▶ Convert")
        self.convert_btn.clicked.connect(self._start_conversion)
        self.convert_btn.setEnabled(False)
        btn_row.addWidget(self.convert_btn)
        layout.addLayout(btn_row)

        self.setLayout(layout)

    # ---------------- Directory pickers ----------------
    def _choose_input_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose source folder")
        if not folder:
            return
        self.input_dir = Path(folder)
        self.input_label.setText(folder)
        self._scan_input_dir()

    def _choose_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder")
        if not folder:
            return
        self.output_dir = Path(folder)
        self.output_label.setText(folder)
        self._update_convert_button()

    def _scan_input_dir(self) -> None:
        self.file_list.clear()
        if not self.input_dir:
            return
        files: list[Path] = []
        for ext in INPUT_EXTENSIONS:
            files.extend(self.input_dir.rglob(f"*{ext}"))
        for f in sorted(files):
            self.file_list.addItem(str(f.relative_to(self.input_dir)))
        self._update_convert_button()

    def _update_convert_button(self) -> None:
        self.convert_btn.setEnabled(
            self.file_list.count() > 0 and self.output_dir is not None
        )

    # ---------------- Conversion ----------------
    def _start_conversion(self) -> None:
        if not self.input_dir or not self.output_dir:
            return

        files = [
            self.input_dir / self.file_list.item(i).text()
            for i in range(self.file_list.count())
        ]

        converter = CONVERTERS[self.format_combo.currentText()]()

        service = ConversionService(
            converter=converter,
            output_dir=self.output_dir,
            use_existing_cover=self.keep_embedded.currentIndex() == 0,
            fetch_missing_cover=self.fetch_missing.currentIndex() == 0,
            enrich_metadata=self.enrich_meta.isChecked(),
        )

        self.worker = ConversionWorker(files=files, service=service)
        self.worker.progress.connect(self._on_progress)
        self.worker.file_done.connect(self._on_file_done)
        self.worker.finished.connect(self._on_finished)

        self.convert_btn.setEnabled(False)
        self.progress.setMaximum(len(files))
        self.progress.setValue(0)
        self.worker.start()

    def _on_progress(self, current: int, total: int) -> None:
        self.progress.setValue(current)

    def _on_file_done(self, filename: str, success: bool, message: str) -> None:
        status = "✅" if success else "❌"
        print(f"{status} {filename} — {message}")

    def _on_finished(self) -> None:
        self.convert_btn.setEnabled(True)
        QMessageBox.information(
            self, "Done", "Conversion finished. Check console for details."
        )