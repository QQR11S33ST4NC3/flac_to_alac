# -*- coding: utf-8 -*-
"""Автоустановка недостающих пакетов. Работает до импорта тяжёлых модулей."""

import os
import sys
import subprocess
import importlib

from config import REQUIRED_PACKAGES


def ensure_packages() -> None:
    missing: list[str] = []
    for import_name, package_name in REQUIRED_PACKAGES.items():
        try:
            importlib.import_module(import_name)
        except ImportError:
            missing.append(package_name)

    if not missing:
        return

    if os.environ.get("_F2A_BOOTSTRAPPED") == "1":
        raise SystemExit(
            "Не удалось установить пакеты:\n  "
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
        sys.exit(subprocess.call([sys.executable, *sys.argv]))
    else:
        os.execv(sys.executable, [sys.executable, *sys.argv])