# EmiSTAC

QGIS plugin to search, preview, download and load assets from STAC catalogs,
using the STAC connections already configured in QGIS. Works with QGIS 3.44
(Qt 5.15) and QGIS 4.x (Qt 6) from a single code base.

## Screenshots

### Image Search
![Main image search screen](site/screenshot/main.png)

### Image Download
![Image download screen](site/screenshot/download.png)


## Usage

1. Create a STAC connection in QGIS (Data Source Manager → STAC), or press
   **+** in the dock, which opens that page.
2. Open the dock with the emiSTAC toolbar button (also under *Web → emiSTAC*).
3. Choose the connection, the collection, the period (leave a date empty for an
   open interval), the maximum cloud cover and the area of interest, then
   **Search**.
4. Each result card shows the preview, scene, date, sensor and cloud cover.
   The eye icon adds a natural color layer; the arrow downloads the image.
   Double-click a card to open its details.
5. In the details page check images, compositions, indices or resources and use
   **Download** or **Add to map**.

Tested catalogs: Copernicus Data Space, Earth Search, INPE Brazil Data Cube and
Microsoft Planetary Computer (asset URLs are signed automatically).

## Development

```
python helper.py install 3|4     # symlink into the QGIS profile
python helper.py pytest all      # tests on QGIS 3.44 and 4.x (Docker)
python helper.py pre-commit all  # Ruff and file checks
python helper.py translate pt_BR # update and compile translations
python helper.py package         # build/emi_stac-<version>.zip
```

License: GPL-2.0-or-later.
