# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, QLocale, QTranslator

I18N_DIR = Path(__file__).resolve().parent.parent / "i18n"
# Published from docs/ by .github/workflows/pages.yml.
HELP_SITE = "https://alexandreparente.github.io/emi_stac/"
HELP_LANGUAGES = ("en", "pt_BR")


class TranslatableMixin:
    """self.tr() with the class name as context, as pylupdate extracts it.

    PyQt's own QObject.tr() does not find these messages for Python subclasses.
    """

    def tr(self, text: str) -> str:
        return QCoreApplication.translate(type(self).__name__, text)


def _locale_names() -> tuple[str, str]:
    """Interface language of QGIS, e.g. ("pt_BR", "pt")."""
    locale = QgsSettings().value("locale/userLocale", "") or QLocale().name()
    return locale, locale[:2]


def help_url() -> str:
    """User help on the web, in English when there is no translation."""
    language = next((n for n in _locale_names() if n in HELP_LANGUAGES), "en")
    return f"{HELP_SITE}{language}/index.html"


def install_translator() -> QTranslator | None:
    for name in _locale_names():
        qm = I18N_DIR / f"EmiSTAC_{name}.qm"
        if qm.is_file():
            translator = QTranslator()
            if translator.load(str(qm)):
                QCoreApplication.installTranslator(translator)
                return translator
    return None


def remove_translator(translator: QTranslator | None) -> None:
    if translator is not None:
        QCoreApplication.removeTranslator(translator)
