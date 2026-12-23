Downloads
=========

#. In the :doc:`details of the image <details>`, check the files, compositions
   or indices.
#. Click :guilabel:`Download` and choose the destination folder.
#. Follow the progress in the QGIS task manager, on the status bar. You can
   also cancel a download there, or click :guilabel:`Cancel all` in the panel
   to stop the downloads in progress and the ones in the queue.

For a composition or an index, the plugin downloads the bands it uses.

When a download ends, the files QGIS can open are added to the map. A message
in the panel has a button to open the folder.

The files are organized by collection and image:

.. code-block:: text

   destination folder/
     collection/
       image id/
         file

If a file already exists, the plugin asks before it overwrites it. When the
catalog publishes the size or the checksum of a file, the plugin checks it
after the download.

Files already in the last download folder or in the cache are read from the
disk, with no new access to the internet.

By default, two files are downloaded at the same time and the others wait in a
queue. You can change this number in the :doc:`settings`.
