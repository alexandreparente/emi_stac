Image details
=============

The details page lists everything the catalog offers for an image. Click
|back| to return to the results.

.. figure:: images/details.png
   :alt: Details of an image

   Details of a Sentinel-2 image, with a composition and an index checked

:guilabel:`Images`
   Raster files of the provider: the bands, a ready natural color image and
   others.

:guilabel:`Compositions`
   Color images built from three bands.

:guilabel:`Indices`
   Results of a formula applied to the bands, shown with a color ramp.

:guilabel:`Resources`
   Other files, such as metadata and previews.

:guilabel:`Details` and :guilabel:`All properties`
   Information about the image, as published in the catalog.

Check one or more entries, then click :guilabel:`Add to map` or
:guilabel:`Download`. Compositions and indices appear only when the image has
the bands they need.

The |more| menu zooms to the footprint, copies the address of the item and
shows its STAC JSON.

Built-in compositions
---------------------

.. list-table::
   :header-rows: 1
   :widths: 34 33 33

   * - Composition
     - Bands (R, G, B)
     - Typical use
   * - Natural color
     - red, green, blue
     - The image as the eye would see it
   * - False color (infrared)
     - nir, red, green
     - Vegetation in red tones
   * - Short-wave infrared
     - swir22, nir, red
     - Burned areas, bare soil and moisture
   * - Vegetation analysis
     - swir16, nir, red
     - Vegetation in green and bare soil in magenta
   * - Agriculture
     - swir16, nir, blue
     - Crops and their vigor
   * - False color (urban)
     - swir22, swir16, red
     - Urban areas

Built-in indices
----------------

.. list-table::
   :header-rows: 1
   :widths: 14 44 42

   * - Index
     - Formula
     - Highlights
   * - NDVI
     - ``(nir - red) / (nir + red)``
     - Vegetation
   * - NDWI
     - ``(green - nir) / (green + nir)``
     - Open water
   * - NDMI
     - ``(nir - swir16) / (nir + swir16)``
     - Moisture in vegetation
   * - NBR
     - ``(nir - swir22) / (nir + swir22)``
     - Burned areas
   * - NBR2
     - ``(swir16 - swir22) / (swir16 + swir22)``
     - Burned areas and post-fire recovery
   * - MIRBI
     - ``10 * swir22 - 9.8 * swir16 + 2``
     - Burned areas in savannas and grasslands
   * - NDBI
     - ``(swir16 - nir) / (swir16 + nir)``
     - Built-up areas

The band names are the common names of the STAC standard: ``nir`` is the near
infrared, and ``swir16`` and ``swir22`` are the short-wave infrared around 1.6
and 2.2 µm. You can change this list and create your own in the
:doc:`settings`.

.. _cog:

Remote access and COG images
----------------------------

A COG (Cloud Optimized GeoTIFF) is organized so that QGIS reads only the part
shown on the map. These images open directly from the internet.

Other formats, such as JP2 (JPEG 2000) and plain GeoTIFF, can be very slow
this way and even freeze QGIS. So, by default, they must be downloaded before
they are added to the map: use :guilabel:`Download`, and the plugin adds the
selection to the map when the download ends.

If you prefer to open them from the internet anyway, uncheck
:guilabel:`Disable remote access to non-COG images` in the :doc:`settings`. The
plugin then asks before opening a slow image:

.. figure:: images/notice.png
   :alt: Notice about an image not optimized for remote access

   Notice about an image that is slow to open remotely

With :guilabel:`Download` in this notice, the file goes to the cache folder and
is then added to the map.
