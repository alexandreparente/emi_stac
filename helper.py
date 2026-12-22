#!/usr/bin/env python3

"""
/***************************************************************************
 EmiSTAC
                                 A QGIS plugin
 Search, preview, download and load STAC catalog assets

                              -------------------
        begin                : 2026-12-15
        copyright            : (C) 2026 by Alexandre Parente Lima
        email                : alexandre.parente@gmail.com


 This file was derived and modified from the kart-qgis-plugin
 Original copyright   : (C) 2026 by Koordinates
 Original source      : https://github.com/koordinates/kart-qgis-plugin

 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

import fnmatch
import glob
import os
import re
import shutil
import subprocess
import sys
import xmlrpc.client
import zipfile
from configparser import ConfigParser

# ── Plugin identity ──────────────────────────────────────────────────────────
PLUGIN_NAME = "emi_stac"
PLUGIN_DISPLAY = "EmiSTAC"

# ── QGIS Docker image tags ───────────────────────────────────────────────────
QGIS_TEST_VERSION = "latest"
QGIS_MINIMUM_VERSION = "3.44"
QGIS_MAXIMUM_VERSION = "latest"

# Flat layout: the repo root is the plugin package.
REPO_ROOT = os.path.dirname(os.path.abspath(__file__))

BUILD_DIR = os.path.join(REPO_ROOT, "build")

PACKAGE_EXCLUDES = {
    "tests",
    "docs",
    "build",
    "zip_build",
    ".git",
    ".venv",
    ".github",
    ".idea",
    ".ruff_cache",
    ".pre-commit-config.yaml",
    "screenshot",
    "pb_tool.cfg",
    "Makefile",
    "helper.py",
    "pytest.ini",
    "pyproject.toml",
    "plano*",
    "README.md",
    "*.ts",
    "*.pyc",
    "__pycache__",
    ".*",
    "test",
    "*.sh",
    "screenshots",
    "pyqt5_to_pyqt6.py",
}


# ── shared helpers ───────────────────────────────────────────────────────────


def _is_excluded(name):
    return any(fnmatch.fnmatch(name, p) for p in PACKAGE_EXCLUDES)


def find_source_files():
    """Plugin .py files, without excluded paths."""
    source_files = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if not _is_excluded(d)]
        source_files.extend(
            os.path.join(root, f)
            for f in files
            if f.endswith(".py") and not _is_excluded(f)
        )
    return sorted(source_files)


def _first_tool(*names):
    """First executable found in PATH, or None."""
    return next((n for n in names if shutil.which(n)), None)


# ── translate ────────────────────────────────────────────────────────────────


def translate(locale=None):
    """
    Update translation sources (.ts) and compile them to .qm files.

    :param locale: Locale to process (e.g., 'en', 'pt_BR').
                   Omit to process all locales.

    Examples:
      python helper.py translate
      python helper.py translate pt_BR
    """
    print("Updating translation files...")

    i18n_dir = os.path.join(REPO_ROOT, "i18n")
    # .ts files may be named after the package (PLUGIN_NAME) or the display name
    prefixes = dict.fromkeys([PLUGIN_NAME, PLUGIN_DISPLAY])

    def _find_ts(pattern):
        return sorted(
            {
                f
                for p in prefixes
                for f in glob.glob(os.path.join(i18n_dir, f"{p}_{pattern}.ts"))
            }
        )

    if locale:
        ts_files = _find_ts(locale)
        if not ts_files:
            print(f"Error: No .ts file found for locale '{locale}' in {i18n_dir}")
            return
    else:
        ts_files = _find_ts("*")

    if not ts_files:
        print(f"Error: No .ts files found in {i18n_dir}")
        return

    source_files = find_source_files()

    # pylupdate6 (Qt6) and pylupdate5 (Qt5) have different CLIs.
    lupdate = _first_tool("pylupdate6", "pylupdate5")
    lrelease = _first_tool("lrelease", "lrelease-qt6", "lrelease6", "lrelease-qt5")
    if not lupdate or not lrelease:
        print("Error: pylupdate5/6 or lrelease not found. Install Qt tools first.")
        return

    if lupdate == "pylupdate6":
        lupdate_cmd = [lupdate, "--no-obsolete"]
        for ts in ts_files:
            lupdate_cmd += ["--ts", ts]
        lupdate_cmd += source_files
    else:
        lupdate_cmd = [lupdate, "-noobsolete", *source_files, "-ts", *ts_files]

    try:
        if source_files:
            subprocess.run(lupdate_cmd, check=True)
        subprocess.run([lrelease, *ts_files], check=True)
        print(f"Success: {len(ts_files)} translation file(s) updated.")

    except FileNotFoundError as e:
        print(f"Error: '{e.filename}' not found. Install Qt tools first.")
    except subprocess.CalledProcessError as e:
        print(f"Error during translation process: {e}")


# ── docs ─────────────────────────────────────────────────────────────────────

DOCS_DIR = os.path.join(REPO_ROOT, "docs")
HELP_DIR = os.path.join(REPO_ROOT, "help")
HELP_SOURCE_LANGUAGE = "en"
HELP_FONTS = (
    "lato-normal.woff2",
    "lato-normal-italic.woff2",
    "lato-bold.woff2",
    "fontawesome-webfont.woff2",
)


def _install_help(html_dir, language):
    """Copy the pages the plugin needs to help/<language>, with shared fonts."""
    target = os.path.join(HELP_DIR, language)
    shutil.copytree(
        html_dir,
        target,
        ignore=shutil.ignore_patterns(".*", "objects.inv", "fonts"),
    )
    fonts_dir = os.path.join(HELP_DIR, "fonts")
    os.makedirs(fonts_dir, exist_ok=True)
    css_dir = os.path.join("_static", "css")
    for font in HELP_FONTS:
        shutil.copy(os.path.join(html_dir, css_dir, "fonts", font), fonts_dir)
    theme_css = os.path.join(target, css_dir, "theme.css")
    with open(theme_css, encoding="utf-8") as f:
        css = f.read()
    with open(theme_css, "w", encoding="utf-8") as f:
        f.write(css.replace("url(fonts/", "url(../../../fonts/"))


def docs():
    """
    Update the help translations (.po) and build the HTML help in help/.

    The sources are in docs/, in English; docs/locale/<language> has the
    translations. New or changed texts are left empty or fuzzy in the .po files
    and stay in English until they are translated.

    Requires: pip install sphinx sphinx_rtd_theme sphinx-intl

    Example:
      python helper.py docs
    """
    if not shutil.which("sphinx-build") or not shutil.which("sphinx-intl"):
        print("Error: run 'pip install sphinx sphinx_rtd_theme sphinx-intl' first.")
        sys.exit(1)

    locale_dir = os.path.join(DOCS_DIR, "locale")
    translations = sorted(
        d for d in os.listdir(locale_dir) if os.path.isdir(os.path.join(locale_dir, d))
    )
    work_dir = os.path.join(BUILD_DIR, "docs")
    shutil.rmtree(work_dir, ignore_errors=True)
    pot_dir = os.path.join(work_dir, "gettext")
    build = ["sphinx-build", "-q", "-W", "--keep-going", "-E"]
    subprocess.run([*build, "-b", "gettext", DOCS_DIR, pot_dir], check=True)
    update = ["sphinx-intl", "update", "-p", pot_dir, "-d", locale_dir]
    for language in translations:
        update += ["-l", language]
    subprocess.run(update, check=True)

    languages = [HELP_SOURCE_LANGUAGE, *translations]
    for language in languages:
        html_dir = os.path.join(work_dir, language)
        subprocess.run(
            [*build, "-b", "html", "-D", f"language={language}", DOCS_DIR, html_dir],
            check=True,
        )

    # Replaced only after every language was built.
    shutil.rmtree(HELP_DIR, ignore_errors=True)
    for language in languages:
        _install_help(os.path.join(work_dir, language), language)
    shutil.copy(os.path.join(DOCS_DIR, "THIRD_PARTY.txt"), HELP_DIR)
    print(f"Help built in help/: {', '.join(languages)}")


# ── run_tests ────────────────────────────────────────────────────────────────


def run_tests(qgis_version=QGIS_TEST_VERSION, *pytest_args):
    """
    Run the test suite inside a QGIS Docker container.

    :param qgis_version: Docker tag — 'latest', 'release-3_44', or 'all'.
                         'all' runs QGIS_MINIMUM_VERSION and QGIS_MAXIMUM_VERSION.
    :param pytest_args:  Extra arguments forwarded to pytest.

    Examples:
      python helper.py pytest
      python helper.py pytest release-3_44
      python helper.py pytest all
      python helper.py pytest latest -k test_init -vv
    """
    versions = (
        [QGIS_MINIMUM_VERSION, QGIS_MAXIMUM_VERSION]
        if qgis_version == "all"
        else [qgis_version]
    )

    for version in versions:
        image = f"qgis/qgis:{version}"
        print(f"\n Running tests in Docker ({image}) ...")

        result = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{REPO_ROOT}:/src",
                "--user",
                f"{os.getuid()}:{os.getgid()}",
                "-e",
                "HOME=/tmp",
                image,
                "bash",
                "/src/.docker/run-docker-tests.sh",
                *pytest_args,
            ],
            check=False,
        )

        if result.returncode != 0:
            sys.exit(result.returncode)


# ── pre_commit ───────────────────────────────────────────────────────────────


def pre_commit(scope="all"):
    """
    Run pre-commit hooks.

    :param scope: 'all' to check all files (default), or omit for staged files only.

    Examples:
      python helper.py pre-commit        # staged files only
      python helper.py pre-commit all    # all files in the repo
    """
    cmd = ["pre-commit", "run"]
    if scope == "all":
        cmd.append("--all-files")

    label = "all files" if scope == "all" else "staged files"
    print(f"▶  Running pre-commit on {label} ...")

    result = subprocess.run(cmd, cwd=REPO_ROOT, check=False)
    if result.returncode not in (0, 1):  # 1: hooks fixed or failed
        sys.exit(result.returncode)


# ── package ──────────────────────────────────────────────────────────────────

REQUIRED_FILES = ["metadata.txt", "__init__.py"]

REQUIRED_METADATA_KEYS = [
    "name",
    "qgisMinimumVersion",
    "description",
    "about",
    "version",
    "author",
    "email",
    "repository",
    "qgisMaximumVersion",
]

LICENSE_CANDIDATES = ["LICENSE", "LICENSE.txt", "LICENSE.md", "LICENSE.rst"]


def read_metadata():
    """Read metadata.txt and return a ConfigParser (exits if the file is missing)."""
    metadata_path = os.path.join(REPO_ROOT, "metadata.txt")
    if not os.path.isfile(metadata_path):
        print("Error: metadata.txt not found in the repository root.")
        sys.exit(1)

    cfg = ConfigParser(interpolation=None)
    cfg.optionxform = str  # keep key case (qgisMinimumVersion)
    cfg.read(metadata_path, encoding="utf-8")
    return cfg


def validate_package_files(cfg):
    """Return problems that would block publishing (empty if none)."""
    errors = []

    errors.extend(
        f"Missing required file: {fname}"
        for fname in REQUIRED_FILES
        if not os.path.isfile(os.path.join(REPO_ROOT, fname))
    )

    if not any(
        os.path.isfile(os.path.join(REPO_ROOT, name)) for name in LICENSE_CANDIDATES
    ):
        errors.append(
            "Missing license file (expected one of: "
            + ", ".join(LICENSE_CANDIDATES)
            + ")"
        )

    if not cfg.has_section("general"):
        errors.append("metadata.txt is missing the [general] section")
        return errors

    errors.extend(
        f"metadata.txt: required field missing or empty: {key}"
        for key in REQUIRED_METADATA_KEYS
        if not cfg.get("general", key, fallback="").strip()
    )

    icon = cfg.get("general", "icon", fallback="").strip()
    if icon and not os.path.isfile(os.path.join(REPO_ROOT, icon)):
        errors.append(f"Icon referenced in metadata.txt does not exist: {icon}")

    return errors


def package():
    """
    Build a distributable .zip ready to install in QGIS.

    The version is read from metadata.txt and used in the file name
    (e.g., build/emi_stac-1.2.0.zip). Before packaging, the existence of the
    files required by QGIS (LICENSE, __init__.py, metadata.txt, ...) is checked.

    Plugin files at the repo root are zipped under emi_stac/. The archive is
    written to the build/ folder, which is excluded from the package.

    Example:
      python helper.py package
    """
    cfg = read_metadata()

    errors = validate_package_files(cfg)
    if errors:
        print("Could not build the package:")
        for err in errors:
            print(f"  ✗ {err}")
        sys.exit(1)

    version = re.sub(r"^v", "", cfg.get("general", "version").strip())
    print(f"Version (metadata.txt): {version}")

    translate()

    os.makedirs(BUILD_DIR, exist_ok=True)
    archive = os.path.join(BUILD_DIR, f"{PLUGIN_NAME}-{version}.zip")
    print(f"Creating {os.path.relpath(archive, REPO_ROOT)} ...")

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(REPO_ROOT):
            dirs[:] = [d for d in dirs if not _is_excluded(d)]

            for fname in files:
                if _is_excluded(fname):
                    continue
                abs_path = os.path.join(root, fname)
                rel_to_repo = os.path.relpath(abs_path, REPO_ROOT)
                zf.write(abs_path, os.path.join(PLUGIN_NAME, rel_to_repo))

    print(f"Build complete: {os.path.relpath(archive, REPO_ROOT)}")


# ── install ──────────────────────────────────────────────────────────────────


def install(qgis_version="3", target=None):
    """
    Install the plugin into your local QGIS profile via symlink (copy on Windows).

    The repo root is linked/copied as emi_stac/ inside the QGIS plugins folder.

    :param qgis_version: '3' or '4' (default: '3').
    :param target: 'flatpak' to force the Flatpak profile path, 'native' to
                   force the standard (non-Flatpak) path. Omit to auto-detect
                   — auto-detection only picks Flatpak if the QGIS Flatpak app
                   is actually installed.

    Examples:
      python helper.py install
      python helper.py install 4
      python helper.py install 3 flatpak
      python helper.py install 3 native
    """
    qgis_folder = f"QGIS{qgis_version}"

    if os.name == "nt":
        base = f"~/AppData/Roaming/QGIS/{qgis_folder}/profiles/default/python/plugins"
    elif sys.platform == "darwin":
        base = (
            f"~/Library/Application Support/QGIS/{qgis_folder}"
            "/profiles/default/python/plugins"
        )
    else:
        flatpak_base = (
            f"~/.var/app/org.qgis.qgis/data/QGIS/{qgis_folder}"
            "/profiles/default/python/plugins"
        )
        native_base = (
            f"~/.local/share/QGIS/{qgis_folder}/profiles/default/python/plugins"
        )

        if target == "flatpak":
            base = flatpak_base
        elif target == "native":
            base = native_base
        elif target is not None:
            print(f"Error: unknown target '{target}' (use 'flatpak' or 'native').")
            sys.exit(2)
        else:
            flatpak_app_installed = (
                shutil.which("flatpak") is not None
                and subprocess.run(
                    ["flatpak", "info", "org.qgis.qgis"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                ).returncode
                == 0
            )
            base = flatpak_base if flatpak_app_installed else native_base

    plugins_dir = os.path.expanduser(base)
    os.makedirs(plugins_dir, exist_ok=True)
    dst = os.path.join(plugins_dir, PLUGIN_NAME)

    print(f"Installing to {dst} ...")

    if os.path.exists(dst) or os.path.islink(dst):
        try:
            os.remove(dst)
        except IsADirectoryError:
            shutil.rmtree(dst)

    if hasattr(os, "symlink"):
        os.symlink(REPO_ROOT, dst, target_is_directory=True)
        print("Symlink created — source changes are reflected immediately.")
    else:
        shutil.copytree(REPO_ROOT, dst)
        print("Directory copied.")


# ── publish ──────────────────────────────────────────────────────────────────


def publish(archive):
    """
    Upload the plugin zip to plugins.qgis.org via XML-RPC.

    Requires QGIS_CREDENTIALS=user:password in the environment.

    Example:
      QGIS_CREDENTIALS=myuser:mypass python helper.py publish build/emi_stac-1.2.0.zip
    """
    try:
        creds = os.environ["QGIS_CREDENTIALS"]
    except KeyError:
        print("Error: QGIS_CREDENTIALS not set (expected 'user:password').")
        sys.exit(2)

    url = f"https://{creds}@plugins.qgis.org/plugins/RPC2/"
    conn = xmlrpc.client.ServerProxy(url)
    print(f"Uploading {archive} to https://plugins.qgis.org ...")
    with open(archive, "rb") as fd:
        conn.plugin.upload(xmlrpc.client.Binary(fd.read()))
    print("Upload complete.")


# ── init ─────────────────────────────────────────────────────────────────────
# Standard project infrastructure (model: EmiStac + VariablePanel).
# Placeholders: @@NAME@@ (package), @@DISPLAY@@ (display name), @@QGIS_MIN@@ (Docker tag).

INIT_TEMPLATES = {
    "pyproject.toml": r"""[project]
name = "@@NAME@@"
requires-python = ">=3.10"

[tool.ruff]
line-length = 88
target-version = "py310"
extend-exclude = ["tests/fixtures", "build", "zip_build", "pyqt5_to_pyqt6.py"]

[tool.ruff.format]
docstring-code-format = true
docstring-code-line-length = 80

[tool.ruff.lint]
# Typographic characters used on purpose in user-facing text and formulas.
allowed-confusables = ["–", "’", "‘", "×", "−", "ℹ", "ρ"]
# Based on ruff_defaults.toml: TCH* renamed to TC*, rules removed in ruff 0.15 dropped.
select = [
    "A001", "A002", "A003", "ARG001", "ARG002", "ARG003", "ARG004",
    "ARG005", "ASYNC210", "ASYNC220", "ASYNC221", "ASYNC230", "ASYNC251", "B002",
    "B003", "B004", "B005", "B006", "B007", "B008", "B009",
    "B010", "B011", "B012", "B013", "B014", "B015", "B016",
    "B017", "B018", "B019", "B020", "B021", "B022", "B023",
    "B024", "B025", "B026", "B028", "B029", "B030", "B031",
    "B032", "B033", "B034", "B035", "B904", "B905", "BLE001",
    "C400", "C401", "C402", "C403", "C404", "C405", "C406",
    "C408", "C409", "C410", "C411", "C413", "C414", "C415",
    "C416", "C417", "C418", "C419", "COM818", "DTZ001", "DTZ002",
    "DTZ003", "DTZ004", "DTZ005", "DTZ006", "DTZ007", "DTZ011", "DTZ012",
    "E101", "E401", "E402", "E501", "E701", "E702", "E703",
    "E711", "E712", "E713", "E714", "E721", "E722", "E731",
    "E741", "E742", "E743", "E902", "EM101", "EM102", "EM103",
    "EXE001", "EXE002", "EXE003", "EXE004", "EXE005", "F401", "F402",
    "F403", "F404", "F405", "F406", "F407", "F501", "F502",
    "F503", "F504", "F505", "F506", "F507", "F508", "F509",
    "F521", "F522", "F523", "F524", "F525", "F541", "F601",
    "F602", "F621", "F622", "F631", "F632", "F633", "F634",
    "F701", "F702", "F704", "F706", "F707", "F722", "F811",
    "F821", "F822", "F823", "F841", "F842", "F901", "FA100",
    "FA102", "FBT001", "FBT002", "FLY002", "G001", "G002", "G003",
    "G004", "G010", "G101", "G201", "G202", "I001", "I002",
    "ICN001", "ICN002", "ICN003", "INP001", "INT001", "INT002", "INT003",
    "ISC003", "N801", "N802", "N803", "N804", "N805", "N806",
    "N807", "N811", "N812", "N813", "N814", "N815", "N816",
    "N817", "N818", "N999", "PERF101", "PERF102", "PERF401", "PERF402",
    "PGH005", "PIE790", "PIE794", "PIE796", "PIE800", "PIE804", "PIE807",
    "PIE808", "PIE810", "PLC0105", "PLC0131", "PLC0132", "PLC0205", "PLC0208",
    "PLC0414", "PLC3002", "PLE0100", "PLE0101", "PLE0116", "PLE0117", "PLE0118",
    "PLE0241", "PLE0302", "PLE0307", "PLE0604", "PLE0605", "PLE1142", "PLE1205",
    "PLE1206", "PLE1300", "PLE1307", "PLE1310", "PLE1507", "PLE1700", "PLE2502",
    "PLE2510", "PLE2512", "PLE2513", "PLE2514", "PLE2515", "PLR0124", "PLR0133",
    "PLR0206", "PLR0402", "PLR1711", "PLR1714", "PLR1722", "PLR2004", "PLR5501",
    "PLW0120", "PLW0127", "PLW0129", "PLW0131", "PLW0406", "PLW0602", "PLW0603",
    "PLW0711", "PLW1508", "PLW1509", "PLW1510", "PLW2901", "PLW3301", "PT001",
    "PT002", "PT003", "PT006", "PT007", "PT008", "PT009", "PT010",
    "PT011", "PT012", "PT013", "PT014", "PT015", "PT016", "PT017",
    "PT018", "PT019", "PT020", "PT021", "PT022", "PT023", "PT024",
    "PT025", "PT026", "PT027", "PYI001", "PYI002", "PYI003", "PYI004",
    "PYI005", "PYI006", "PYI007", "PYI008", "PYI009", "PYI010", "PYI011",
    "PYI012", "PYI013", "PYI014", "PYI015", "PYI016", "PYI017", "PYI018",
    "PYI019", "PYI020", "PYI021", "PYI024", "PYI025", "PYI026", "PYI029",
    "PYI030", "PYI032", "PYI033", "PYI034", "PYI035", "PYI036", "PYI041",
    "PYI042", "PYI043", "PYI044", "PYI045", "PYI046", "PYI047", "PYI048",
    "PYI049", "PYI050", "PYI051", "PYI052", "PYI053", "PYI054", "PYI055",
    "PYI056", "RET503", "RET504", "RET505", "RET506", "RET507", "RET508",
    "RSE102", "RUF001", "RUF002", "RUF003", "RUF005", "RUF006", "RUF007",
    "RUF008", "RUF009", "RUF010", "RUF012", "RUF013", "RUF015", "RUF016",
    "RUF100", "RUF200", "S101", "S102", "S103", "S104", "S105",
    "S106", "S107", "S108", "S110", "S112", "S113", "S301",
    "S302", "S303", "S304", "S305", "S306", "S307", "S308",
    "S310", "S311", "S312", "S313", "S314", "S315", "S316",
    "S317", "S318", "S319", "S321", "S323", "S324", "S501",
    "S506", "S508", "S509", "S601", "S602", "S604", "S605",
    "S606", "S607", "S608", "S609", "S612", "S701", "SIM101",
    "SIM102", "SIM103", "SIM105", "SIM107", "SIM108", "SIM109", "SIM110",
    "SIM112", "SIM114", "SIM115", "SIM116", "SIM117", "SIM118", "SIM201",
    "SIM202", "SIM208", "SIM210", "SIM211", "SIM212", "SIM220", "SIM221",
    "SIM222", "SIM223", "SIM300", "SIM910", "SLF001", "SLOT000", "SLOT001",
    "SLOT002", "T100", "T201", "T203", "TC001", "TC002", "TC003",
    "TC004", "TC005", "TD004", "TD005", "TD006", "TD007", "TID251",
    "TID252", "TID253", "TRY002", "TRY003", "TRY004", "TRY201", "TRY203",
    "TRY300", "TRY301", "TRY400", "TRY401", "UP001", "UP003", "UP004",
    "UP005", "UP006", "UP007", "UP008", "UP009", "UP010", "UP011",
    "UP012", "UP013", "UP014", "UP015", "UP017", "UP018", "UP019",
    "UP020", "UP021", "UP022", "UP023", "UP024", "UP025", "UP026",
    "UP028", "UP029", "UP030", "UP031", "UP032", "UP033", "UP034",
    "UP035", "UP036", "UP037", "UP039", "UP040", "W291", "W292",
    "W293", "W505", "W605", "YTT101", "YTT102", "YTT103", "YTT201",
    "YTT202", "YTT203", "YTT204", "YTT301", "YTT302", "YTT303",
]
# Qt/QGIS API names are camelCase (initGui, closeEvent, pyqtSignal attributes).
# N999: the checkout folder name may differ from the package name; the
# plugin is installed as @@NAME@@.
ignore = ["N802", "N815", "N999"]

[tool.ruff.lint.per-file-ignores]
"helper.py" = ["E501", "T201", "S603", "S607"]
"**/scripts/*" = ["INP001", "T201"]
"tests/integration/*" = ["T201", "BLE001"]
"**/tests/**/*" = [
    "PLC1901", "PLR2004", "PLR6301", "S", "TID252",
    "SLF001", "PT009", "PT027", "ARG001", "ARG002", "ARG005", "FBT001", "FBT002", "N802", "E402",
    "INP001", "T201",
]

[tool.ruff.lint.isort]
known-first-party = ["@@NAME@@"]

[tool.ruff.lint.flake8-tidy-imports]
ban-relative-imports = "all"

[tool.ruff.lint.flake8-pytest-style]
fixture-parentheses = false
mark-parentheses = false

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-v --tb=short"
""",
    ".pre-commit-config.yaml": r"""exclude: "^(\\.venv|build|zip_build|tests/fixtures)/"
fail_fast: false
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v6.0.0
    hooks:
      - id: check-added-large-files
        args:
          - --maxkb=500
      - id: check-case-conflict
      - id: check-illegal-windows-names
      - id: check-json
      - id: check-toml
      - id: check-xml
      - id: check-yaml
      - id: detect-private-key
      - id: end-of-file-fixer
      - id: fix-byte-order-marker
      - id: mixed-line-ending
        args:
          - --fix=lf
      - id: trailing-whitespace
        args:
          - --markdown-linebreak-ext=md

  # Ruff is the only linter/formatter/import sorter (replaces black and isort).
  # Settings live in pyproject.toml.
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.15.8
    hooks:
      - id: ruff-check
        args:
          - --fix
      - id: ruff-format
""",
    ".docker/run-docker-tests.sh": r"""#!/usr/bin/env bash
# Runs the pytest suite.
#  - Inside the qgis/qgis Docker images (make test-docker-*), the repo is mounted at /src.
#  - Locally (make test), SRC_DIR points at the checkout and the system QGIS is used.
# The repo is linked as @@NAME@@/ so the plugin can be imported by its package name
# (the checkout folder name may differ, e.g. a flat layout cloned as another name).
set -euo pipefail

PLUGIN_NAME=@@NAME@@
SRC_DIR="${SRC_DIR:-/src}"
PLUGINS_DIR="${PLUGINS_DIR:-/tmp/qgis-test-plugins}"
mkdir -p "$PLUGINS_DIR"
ln -sfn "$SRC_DIR" "$PLUGINS_DIR/$PLUGIN_NAME"

QGIS_PYTHON=/usr/share/qgis/python
export PYTHONPATH="$PLUGINS_DIR:$QGIS_PYTHON${PYTHONPATH:+:$PYTHONPATH}"
export QT_QPA_PLATFORM=offscreen

python3 -m pytest --version >/dev/null 2>&1 \
  || python3 -m pip install --user --quiet --break-system-packages pytest

cd "$PLUGINS_DIR/$PLUGIN_NAME"
# -P: keep the plugin folder off sys.path so "import <plugin>" finds the package, not <plugin>.py
python3 -P -m pytest -p no:cacheprovider tests "$@"
""",
    "Makefile": r"""# @@DISPLAY@@ — Makefile de desenvolvimento
# ─────────────────────────────────────────────────────────────────────────────
#   make test                Testes com o QGIS instalado na máquina
#   make test-docker         Testes na imagem Docker da versão mínima do QGIS
#   make test-docker-min     Igual ao anterior (versão mínima, metadata.txt)
#   make test-docker-latest  Testes na imagem Docker qgis/qgis:latest
#   make test-docker-all     Versão mínima e latest
#   make lint                pre-commit em todos os arquivos (ruff + higiene)
#   make format              ruff check --fix e ruff format
#   make clean               Remove caches
# Argumentos extras do pytest: make test-docker ARGS="-k nome_do_teste"

PLUGIN_NAME := @@NAME@@
QGIS_MIN    := qgis/qgis:@@QGIS_MIN@@
QGIS_LATEST := qgis/qgis:latest
ARGS        ?=

DOCKER_RUN = docker run --rm \
	-v "$(CURDIR):/src" \
	--user $(shell id -u):$(shell id -g) \
	-e HOME=/tmp

.PHONY: test test-docker test-docker-min test-docker-latest test-docker-all lint format clean

test:
	SRC_DIR="$(CURDIR)" bash .docker/run-docker-tests.sh $(ARGS)

test-docker: test-docker-min

test-docker-min:
	@echo "▶  Testes em $(QGIS_MIN)..."
	$(DOCKER_RUN) $(QGIS_MIN) bash /src/.docker/run-docker-tests.sh $(ARGS)

test-docker-latest:
	@echo "▶  Testes em $(QGIS_LATEST)..."
	$(DOCKER_RUN) $(QGIS_LATEST) bash /src/.docker/run-docker-tests.sh $(ARGS)

test-docker-all: test-docker-min test-docker-latest

lint:
	pre-commit run --all-files

format:
	ruff check --fix .
	ruff format .

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache .coverage coverage.xml
""",
    ".github/workflows/tests.yml": r"""name: Tests

on:
  push:
  pull_request:
  workflow_dispatch:

env:
  FORCE_JAVASCRIPT_ACTIONS_TO_NODE24: true

jobs:
  lint:
    name: Lint (pre-commit)
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Run pre-commit
        run: |
          pip install pre-commit
          pre-commit run --all-files --show-diff-on-failure

  test:
    name: QGIS ${{ matrix.target }}
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        target: [min, latest]
    steps:
      - uses: actions/checkout@v4
      - name: Run tests
        run: make test-docker-${{ matrix.target }}
""",
    ".gitignore": r"""# Python
__pycache__/
*.py[cod]

# Test / lint caches
.pytest_cache/
.ruff_cache/
.coverage
coverage.xml

# Virtual environment
.venv/

# Plugin builds
build/
zip_build/
*.zip

# IDE
.idea/
.vscode/
""",
    "tests/__init__.py": r"""""",
    "tests/conftest.py": r'''"""Shared pytest fixtures: one headless QgsApplication for the whole session."""

import pytest
from qgis.core import QgsApplication

_APP = None


@pytest.fixture(scope="session", autouse=True)
def qgis_app():
    global _APP  # noqa: PLW0603
    if QgsApplication.instance() is None:
        _APP = QgsApplication([], False)
        _APP.initQgis()
    return QgsApplication.instance()
''',
    "tests/test_plugin_smoke.py": r'''"""Smoke tests: metadata.txt is complete and the plugin entry point exists."""

import importlib
from configparser import ConfigParser
from pathlib import Path

import pytest

PLUGIN_NAME = "@@NAME@@"
METADATA = Path(__file__).resolve().parent.parent / "metadata.txt"
REQUIRED = [
    "name",
    "description",
    "version",
    "qgisMinimumVersion",
    "author",
    "email",
    "about",
    "repository",
]


@pytest.fixture(scope="module")
def metadata():
    parser = ConfigParser()
    parser.optionxform = str
    parser.read(METADATA, encoding="utf-8")
    return dict(parser["general"])


@pytest.mark.parametrize("field", REQUIRED)
def test_metadata_has_required_field(metadata, field):
    assert metadata.get(field, "").strip(), f"metadata.txt is missing {field}"


def test_class_factory_is_exposed():
    plugin = importlib.import_module(PLUGIN_NAME)
    assert callable(plugin.classFactory)
''',
}


def _qgis_min_tag(metadata_path):
    """Docker tag for the qgisMinimumVersion in metadata.txt (e.g. 3.44 -> 3.44)."""
    cfg = ConfigParser()
    cfg.optionxform = str
    if cfg.read(metadata_path, encoding="utf-8") and cfg.has_option(
        "general", "qgisMinimumVersion"
    ):
        major, minor = cfg.get("general", "qgisMinimumVersion").strip().split(".")[:2]
        return f"{major}.{minor}"
    return "latest"


def init(*opts):
    """
    Create the standard infrastructure in a plugin folder.

    Writes pyproject.toml (ruff + pytest), tests/ (conftest + smoke test),
    .pre-commit-config.yaml, .docker/run-docker-tests.sh, Makefile,
    .github/workflows/tests.yml and .gitignore. When TARGET is another folder,
    helper.py itself is copied there with PLUGIN_NAME/PLUGIN_DISPLAY adjusted.

    Existing files are kept (use --force to overwrite); missing .gitignore
    lines are appended.

    Examples:
      python helper.py init                              (this repository)
      python helper.py init ../my_plugin --name my_plugin --display "My Plugin"
      python helper.py init --force
    """
    opts = list(opts)
    force = "--force" in opts
    opts = [o for o in opts if o != "--force"]
    named = {}
    for key in ("--name", "--display"):
        if key in opts:
            i = opts.index(key)
            named[key] = opts[i + 1]
            del opts[i : i + 2]
    target = os.path.abspath(opts[0]) if opts else REPO_ROOT
    same_repo = os.path.samefile(target, REPO_ROOT) if os.path.isdir(target) else False

    default_name = (
        PLUGIN_NAME
        if same_repo
        else re.sub(r"\W+", "_", os.path.basename(target)).lower()
    )
    name = named.get("--name", default_name)
    display = named.get("--display", PLUGIN_DISPLAY if same_repo else name)
    qgis_min = _qgis_min_tag(os.path.join(target, "metadata.txt"))

    print(f"Init {target}  (package={name}, display={display}, QGIS min={qgis_min})")
    os.makedirs(target, exist_ok=True)

    def render(text):
        return (
            text.replace("@@NAME@@", name)
            .replace("@@DISPLAY@@", display)
            .replace("@@QGIS_MIN@@", qgis_min)
        )

    for rel, text in INIT_TEMPLATES.items():
        dest = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        content = render(text)

        if rel == ".gitignore" and os.path.exists(dest) and not force:
            with open(dest, encoding="utf-8") as fh:
                current = set(fh.read().splitlines())
            missing = [
                line
                for line in content.splitlines()
                if line and not line.startswith("#") and line not in current
            ]
            if missing:
                with open(dest, "a", encoding="utf-8") as fh:
                    fh.write(
                        "\n# standard infrastructure\n" + "\n".join(missing) + "\n"
                    )
                print(f"  updated  {rel} (+{len(missing)} lines)")
            else:
                print(f"  ok       {rel}")
            continue

        if os.path.exists(dest) and not force:
            print(f"  kept     {rel} (exists; --force to overwrite)")
            continue

        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(content)
        if rel.endswith(".sh"):
            os.chmod(dest, 0o755)  # noqa: S103
        print(f"  created  {rel}")

    if not same_repo:
        dest = os.path.join(target, "helper.py")
        if os.path.exists(dest) and not force:
            print("  kept     helper.py (exists; --force to overwrite)")
        else:
            with open(os.path.abspath(__file__), encoding="utf-8") as fh:
                src = fh.read()
            src = re.sub(
                r'^PLUGIN_NAME = ".*"',
                f'PLUGIN_NAME = "{name}"',
                src,
                count=1,
                flags=re.M,
            )
            src = re.sub(
                r'^PLUGIN_DISPLAY = ".*"',
                f'PLUGIN_DISPLAY = "{display}"',
                src,
                count=1,
                flags=re.M,
            )
            src = re.sub(
                r'^QGIS_MINIMUM_VERSION = ".*"',
                f'QGIS_MINIMUM_VERSION = "{qgis_min}"',
                src,
                count=1,
                flags=re.M,
            )
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(src)
            print("  created  helper.py")

    print("Done. Next: pre-commit install && make test-docker")


# ── CLI ──────────────────────────────────────────────────────────────────────


USAGE = [
    ("install [3|4] [flatpak|native]", "Install in local QGIS (default: 3)"),
    ("translate [LOCALE]", "Update .ts and compile .qm files"),
    ("docs", "Update the help translations and build help/"),
    ("pytest [QGIS_VERSION] [PYTEST_ARGS]", "Run tests in Docker (default: latest)"),
    ("pre-commit [all]", "Run pre-commit hooks (default: all files)"),
    ("package", f"Build build/{PLUGIN_NAME}-<version>.zip"),
    ("publish ARCHIVE", "Upload zip to plugins.qgis.org"),
    ("init [DIR] [--name N] [--force]", "Create standard infra (tests, CI, ...)"),
]


def usage():
    lines = [f"  {sys.argv[0]} {cmd:<38}{desc}" for cmd, desc in USAGE]
    print("Usage:", *lines, sep="\n", file=sys.stderr)
    sys.exit(2)


args = sys.argv[1:]

if not args:
    usage()
elif args[0] == "install":
    install(*args[1:3])
elif args[0] == "translate":
    translate(*args[1:2])
elif args[0] == "docs":
    docs()
elif args[0] == "pytest":
    run_tests(*args[1:])
elif args[0] == "pre-commit":
    pre_commit(*args[1:2])
elif args[0] == "init":
    init(*args[1:])
elif args[0] == "package":
    package()
elif args[0] == "publish" and args[1:]:
    publish(args[1])
else:
    usage()
