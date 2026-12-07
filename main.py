#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа. Сначала bootstrap, потом UI."""

from bootstrap import ensure_packages

ensure_packages()

# --- Теперь безопасно импортировать PyQt и прочее ---
import sys
from PyQt6.QtWidgets import QApplication

import core.converters  # noqa: F401 — триггерит регистрацию конвертеров
from ui.main_window import MainWindow


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()