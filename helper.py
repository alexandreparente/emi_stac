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
PLUGIN_DISPLAY = "emiSTAC"

# ── QGIS Docker image tags ───────────────────────────────────────────────────
QGIS_TEST_VERSION = "latest"
QGIS_MINIMUM_VERSION = "3.44"
QGIS_MAXIMUM_VERSION = "latest"

# Flat layout: the repo root is the plugin package.
REPO_ROOT = os.path.dirname(os.path.abspath(__file__))

BUILD_DIR = os.path.join(REPO_ROOT, "build")

PACKAGE_EXCLUDES = {
    "tests",
    "help",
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

    if locale:
        ts_files = glob.glob(os.path.join(i18n_dir, f"{PLUGIN_DISPLAY}_{locale}.ts"))
        if not ts_files:
            print(f"Error: No .ts file found for locale '{locale}' in {i18n_dir}")
            return
    else:
        ts_files = glob.glob(os.path.join(i18n_dir, f"{PLUGIN_DISPLAY}_*.ts"))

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


# ── CLI ──────────────────────────────────────────────────────────────────────


USAGE = [
    ("install [3|4] [flatpak|native]", "Install in local QGIS (default: 3)"),
    ("translate [LOCALE]", "Update .ts and compile .qm files"),
    ("pytest [QGIS_VERSION] [PYTEST_ARGS]", "Run tests in Docker (default: latest)"),
    ("pre-commit [all]", "Run pre-commit hooks (default: all files)"),
    ("package", f"Build build/{PLUGIN_NAME}-<version>.zip"),
    ("publish ARCHIVE", "Upload zip to plugins.qgis.org"),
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
elif args[0] == "pytest":
    run_tests(*args[1:])
elif args[0] == "pre-commit":
    pre_commit(*args[1:2])
elif args[0] == "package":
    package()
elif args[0] == "publish" and args[1:]:
    publish(args[1])
else:
    usage()
