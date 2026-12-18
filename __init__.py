# EmiSTAC - search, preview, download and load STAC assets in QGIS
# Copyright (C) 2026 Alexandre Parente Lima
# SPDX-License-Identifier: GPL-3.0-or-later


def classFactory(iface):
    from emi_stac.plugin import EmiStacPlugin

    return EmiStacPlugin(iface)
