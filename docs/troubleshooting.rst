Troubleshooting
===============

The search finds no images
   Check the area on the map, extend the period and raise the maximum cloud
   cover. Also check whether :ref:`filters <filters>` are active: the filter
   button stays pressed.

"The map is empty"
   The search by map extent needs a layer. Add a basemap and zoom to the area.

The eye icon or Add to map is disabled
   The image is not a COG and must be downloaded first, or it lacks the bands
   for natural color. See :ref:`cog`.

"Credentials required"
   The provider refused access to the file. Click :guilabel:`Edit connection`
   and set the authentication. See :ref:`authentication`.

A composition or an index is not in the list
   The image does not have all the bands it needs, or the entry is hidden in
   the :doc:`settings`.

The image takes long to appear or QGIS freezes
   The file is not suited to remote access. Download it.

A layer stopped working
   Its file may have been removed from the cache or download folder. Add the
   image again.

The catalog does not filter or sort
   Some catalogs do not support these functions. The plugin then filters and
   sorts by itself, only the images already loaded, and a page may have fewer
   images than expected.

If the problem continues, open :menuselection:`View --> Panels --> Log
Messages` in QGIS, check the EmiSTAC tab and `report the problem
<https://github.com/alexandreparente/emi_stac/issues>`_ with the messages
shown there.
