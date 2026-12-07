# -*- coding: utf-8 -*-
"""QThread-обёртка вокруг ConversionService."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.conversion_service import ConversionService


class ConversionWorker(QThread):
    progress = pyqtSignal(int, int)
    file_done = pyqtSignal(str, bool, str)
    finished = pyqtSignal()

    def __init__(self, files: list[Path], service: ConversionService):
        super().__init__()
        self.files = files
        self.service = service

    def run(self) -> None:
        total = len(self.files)
        for idx, f in enumerate(self.files, 1):
            self.progress.emit(idx, total)
            print(f"\n[{idx}/{total}] {f.name}")
            try:
                self.service.process_file(f)
                self.file_done.emit(f.name, True, "")
            except Exception as exc:
                print(f"  ERROR: {exc}")
                self.file_done.emit(f.name, False, str(exc))
        self.finished.emit()