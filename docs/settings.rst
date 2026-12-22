Settings
========

Open the settings from :menuselection:`Plugins --> EmiSTAC --> Settings…` or
from the last button on the toolbar of the panel.
:guilabel:`Restore Defaults` applies only to the open tab.

General
-------

.. figure:: images/settings_general.png
   :alt: General tab of the settings

   General tab

:guilabel:`Cache folder`
   Where the plugin keeps the images downloaded only to be shown on the map and
   the VRT files of compositions and indices. Layers in your projects may use
   these files: if you delete them, those layers stop working.

:guilabel:`Simultaneous downloads`
   How many files are downloaded at the same time, from 1 to 8. Some providers
   limit or refuse many connections.

:guilabel:`Transparent black borders`
   Hides the black area around the images. It applies to layers added after the
   change.

:guilabel:`Disable remote access to non-COG images`
   Requires the download of images that are slow to open from the internet. See
   :ref:`cog`.

:guilabel:`Footprint color` and :guilabel:`Selected image color`
   Colors of the outlines on the map.

:guilabel:`Images per page`
   How many images each search page brings, up to 500.

.. _default-connections:

:guilabel:`Default connections`
   Click |redo| to restore a connection that was deleted. The icon is disabled
   when the connection already exists.

Compositions and indices
------------------------

These two tabs define what the :doc:`details of the image <details>` offer.

.. figure:: images/settings_compositions.png
   :alt: Compositions tab of the settings

   Compositions tab

To add a composition, enter the name, choose the three bands and click
:guilabel:`Add`.

.. figure:: images/settings_indices.png
   :alt: Indices tab of the settings

   Indices tab

To add an index, enter the name, the formula, the color ramp and the minimum
and maximum values of the ramp, then click :guilabel:`Add`.

The icons of each row:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Icon
     - Function
   * - |eye| |hidden|
     - Shows or hides the entry in the details of the image
   * - |up| |down|
     - Changes the order
   * - |edit|
     - Loads the entry in the form, to be changed with :guilabel:`Update`
   * - |trash|
     - Removes an entry you created
   * - |restore|
     - Undoes your changes to a built-in entry
   * - |lock|
     - Built-in entry with no changes; it cannot be removed, only hidden

Formula editor
--------------

The button next to the formula opens an editor with the bands and the
operators of the QGIS raster calculator. It checks the formula while you type.

.. figure:: images/formula.png
   :alt: Formula editor

   Formula editor

Use the common band names in the formula, such as ``red``, ``nir`` and
``swir16``. For example, this is the EVI2 vegetation index:

.. code-block:: text

   2.5 * (nir - red) / (nir + 2.4 * red + 1)
