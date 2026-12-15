# emiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-2.0-or-later

from pathlib import Path

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, QLocale, QTranslator

CONTEXT = "emiSTAC"
I18N_DIR = Path(__file__).resolve().parent.parent / "i18n"


class TranslatableMixin:
    """self.tr() with the class name as context, as pylupdate extracts it.

    PyQt's own QObject.tr() does not find these messages for Python subclasses.
    """

    def tr(self, text: str) -> str:
        return QCoreApplication.translate(type(self).__name__, text)


def install_translator() -> QTranslator | None:
    locale = QgsSettings().value("locale/userLocale", "") or QLocale().name()
    for name in (locale, locale[:2]):
        qm = I18N_DIR / f"emiSTAC_{name}.qm"
        if qm.is_file():
            translator = QTranslator()
            if translator.load(str(qm)):
                QCoreApplication.installTranslator(translator)
                return translator
    return None


def remove_translator(translator: QTranslator | None) -> None:
    if translator is not None:
        QCoreApplication.removeTranslator(translator)
