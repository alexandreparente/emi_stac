Searching for images
====================

The top of the panel has the search fields. Choose the connection first, then
the collection: a set of images of the same type, such as Sentinel-2 Level-2A.
You can type part of the name to find a collection in the list.

Search by location
------------------

This is the default mode, |search_location|. It combines these fields:

Period
   Start and end dates. Leave one of them empty for an open interval.

Cloud cover |cloud|
   Maximum percentage of clouds in the image. The control is disabled when the
   collection has no cloud information, as with radar images.

Area
   Where to search:

   * :guilabel:`Current map extent`: the area shown on the map. The map needs
     at least one layer.
   * :guilabel:`Layer extent`: the rectangle around a layer of the project.
   * :guilabel:`Selected features`: the shape of the features selected in a
     vector layer.

Click :guilabel:`Search` to start. While the search runs, the same button
cancels it.

Search by id
------------

If you already know the image, change the search mode on the toolbar of the
panel:

* |search_id| :guilabel:`Search by exact id` finds one or more images by their
  full id. Separate several ids with commas.
* |search_like| :guilabel:`Search by part of the id` finds the images whose id
  contains the text, such as ``T23KLP``. Not every catalog supports it; the
  plugin tells you when it does not.

The period, the clouds, the area and the filters do not apply to a search by
id.

.. _filters:

Filters
-------

Some collections let you filter by other properties, such as the orbit, the
tile or the percentage of vegetation. Click |filter| to open the filters. The
button is disabled when the collection offers none.

.. figure:: images/filters.png
   :alt: Filters dialog

   Filters of a Sentinel-2 collection

#. Choose the field, the operator and the value.
#. Click :guilabel:`Add`. The image must meet all the conditions in the list.
#. Use |edit| to change a condition and |trash| to remove it.
   :guilabel:`Reset` removes all of them.
#. Click :guilabel:`OK` to apply.

The filter button stays pressed while filters are active. The filters are
saved for each collection.

Sorting
-------

Click |sort| to choose the order of the results: newest first, oldest first or
least cloudy first. When the catalog does not sort, the plugin sorts only the
images already loaded in the list.
