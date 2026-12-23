# EmiSTAC

QGIS plugin to search, preview, download and load assets from STAC catalogs,
using the STAC connections already configured in QGIS. Works with QGIS 3.44
(Qt 5.15) and QGIS 4.x (Qt 6) from a single code base.

## Screenshots

### Image Search
![Main image search screen](site/screenshot/main.png)

### Image Download
![Image download screen](site/screenshot/download.png)

### Settings: General
![General settings](site/screenshot/settings_general.png)

### Settings: Compositions
![Composition settings](site/screenshot/settings_compositions.png)

### Settings: Indices
![Index settings](site/screenshot/settings_indices.png)

### Image filters
![imagem_filter](site/screenshot/filters.png)

## Installation

1. Download the plugin ZIP file from the
   [EmiSTAC releases page](https://github.com/alexandreparente/emi_stac/releases/).
2. In QGIS, open *Plugins → Manage and Install Plugins… → Install from ZIP* and
   select the downloaded file.
3. Enable the plugin in the *Installed* tab by checking **EmiSTAC**.

## Usage

After installation, EmiSTAC is available on its own **EmiSTAC** toolbar, and
its *Settings*, *Help* and *About* entries are under *Plugins → EmiSTAC*.

On first load the plugin adds these catalogs as QGIS STAC connections, unless a
connection with the same name or URL already exists: Copernicus Data Space,
Earth Search, INPE Data Cube and Planetary Computer.

1. Open the dock with the EmiSTAC toolbar button.
2. Choose the connection, the collection, the period (leave a date empty for an
   open interval), the maximum cloud cover and the area of interest, then
   **Search**.
3. Each result card shows the preview, scene, date, sensor and cloud cover. The
   eye icon adds a natural color layer to the map; the download icon, or a
   double-click, opens the image details.
4. In the details page, check images, compositions, indices or resources, then
   use **Download** (you choose the destination folder) or **Add to map**.

By default, images the catalog does not declare as COG (Cloud Optimized GeoTIFF)
must be downloaded before they are added to the map. The **General** tab of the
settings has an option to allow opening them remotely.

New STAC connections can be created with **+** in the dock, which opens the STAC
page of the Data Source Manager.

## Documentation

The full user guide is available online at
[alexandreparente.github.io/emi_stac](https://alexandreparente.github.io/emi_stac/),
in English and Portuguese. It covers connections, searching, results, image
details, compositions and indices, downloads, settings and troubleshooting.

In QGIS, you can also open it from **Plugins > EmiSTAC > Help**.

## Requirements

- QGIS 3.44 or later, including QGIS 4.x (Qt 5.15 and Qt 6).
- Python 3.10 or later (bundled with QGIS).

## Contributing

Feel free to fork the repository and contribute improvements or new features.
Bug reports and suggestions are welcome on the
[issue tracker](https://github.com/alexandreparente/emi_stac/issues).

Development commands:

```
python helper.py install 3|4     # symlink into the QGIS profile
python helper.py pytest all      # tests on QGIS 3.44 and 4.x (Docker)
python helper.py pre-commit all  # Ruff and file checks
python helper.py translate pt_BR # update and compile translations
python helper.py docs            # build the help site from docs/ (Sphinx)
python helper.py package         # build/emi_stac-<version>.zip
```

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

<br>

> [!WARNING]
> This application was developed with the assistance of artificial intelligence tools. Although testing and verification have been carried out, limitations or inconsistencies may occur in the results. Reviewing the generated information before using it in your work is recommended.
