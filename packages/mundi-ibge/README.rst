================
Mundi Demography
================

Mundi demography plugin. Exposes demographic information about all countries in the world.

Usage
=====

Install it using ``pip install mundi-demography`` or your method of choice. Now, you can just import
it and load the desired information. Mundi exposes collections of entries as dataframes,
which can be manipulated as usual

>>> import mundi, mundi_demography
>>> br = mundi.countries(id="BR").extend("demography"); br
...

This mix demographic information with other concerns. After loading mundi_demography, dataframes
gain access to a special `demography` method which can be used to extract and transform
demography data.

>>> br.demography.get()
...


.. note:: The data files of this package (CSV, pickles, SQLite, JSON) are no longer tracked. They live in git history at commit ``dd6e9ae`` and earlier.
