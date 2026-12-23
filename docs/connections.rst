Connections
===========

EmiSTAC uses the STAC connections of QGIS itself. A connection created in the
plugin also appears in the QGIS Browser and Data Source Manager, and the other
way around.

Default connections
-------------------

The first time it loads, the plugin adds these catalogs, unless you already
have a connection with the same name or address:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Connection
     - Address
   * - Copernicus Data Space
     - ``https://stac.dataspace.copernicus.eu/v1``
   * - Earth Search
     - ``https://earth-search.aws.element84.com/v1``
   * - INPE Data Cube
     - ``https://data.inpe.br/bdc/stac/v1``
   * - Planetary Computer
     - ``https://planetarycomputer.microsoft.com/api/stac/v1``

If you delete one of them, it does not come back by itself. You can restore it
in the :ref:`settings <default-connections>`.

Adding a connection
-------------------

#. Click |add| on the toolbar of the panel. QGIS opens the STAC page of the
   Data Source Manager.
#. Create the connection with a name and the address of the catalog.
#. Go back to the panel. If the new connection is not in the list, click
   |refresh| to reload the connections and the catalog.

.. _authentication:

Catalogs that need authentication
---------------------------------

Many catalogs let anyone search, but some ask for credentials to open or
download the files. The credentials are set in the QGIS connection, not in the
plugin: edit the connection and choose or create an authentication
configuration.

For files in Amazon S3 storage, or compatible with it, whose address starts
with ``s3://``, choose the :guilabel:`AWS S3` authentication method and enter
the access key, the secret key and the region given by the provider.

EmiSTAC reads the credentials from QGIS when it needs them and does not keep
them in its own settings.

The credentials are also sent to the servers that hold the files listed by the
catalog, which may not be the server of the catalog. Only set an
authentication for catalogs you trust.
