# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sphinx configuration of the user help; build with "python helper.py docs"."""

project = "EmiSTAC"
author = "Alexandre Parente Lima"
copyright = "2026, Alexandre Parente Lima"  # noqa: A001

extensions = ["sphinx_rtd_theme"]
exclude_patterns = ["locale", "site", "templates"]
templates_path = ["templates"]
language = "en"
locale_dirs = ["locale"]
gettext_compact = "help"
# Screenshots per language: images/<language>/<name>.png
figure_language_filename = "{path}{language}/{basename}{ext}"

rst_prolog = "\n".join(
    f".. |{name}| image:: /../{path}.svg\n   :class: icon\n   :alt: {name}"
    for name, path in (
        ("add", "icons/add"),
        ("back", "icons/back"),
        ("cloud", "icons/cloud"),
        ("download", "icons/download"),
        ("eye", "icons/eye"),
        ("hidden", "icons/eye-slash"),
        ("filter", "icons/filter"),
        ("footprint", "icons/footprint"),
        ("lock", "icons/lock"),
        ("more", "icons/more"),
        ("refresh", "icons/refresh"),
        ("search_id", "icons/search_id"),
        ("search_like", "icons/search_like"),
        ("search_location", "icons/search_location"),
        ("sort", "icons/short"),
        ("down", "vendor/font/chevron-down"),
        ("up", "vendor/font/chevron-up"),
        ("edit", "vendor/font/edit"),
        ("redo", "vendor/font/redo"),
        ("restore", "vendor/font/restore"),
        ("trash", "vendor/font/trash"),
    )
)

html_theme = "sphinx_rtd_theme"
html_title = "EmiSTAC"
html_logo = "../icon.svg"
html_static_path = ["static"]
html_css_files = ["emistac.css"]
html_show_sourcelink = False
html_copy_source = False
html_context = {"help_languages": [("en", "English"), ("pt_BR", "Português")]}
html_theme_options = {"navigation_depth": 2, "collapse_navigation": False}
