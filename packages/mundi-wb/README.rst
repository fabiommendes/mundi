=====
Mundi
=====

Mundi is a simple package that provides information about all countries in the world as
as a convenient set of classes and Pandas dataframes. It uses information provided by the
popular pycountry package and supplement it with several other kinds of information using
plugins.


Usage
=====

Install it using ``pip install mundi`` or your method of choice. Now, you can just import
it and load the desired information. Mundi exposes collections of entries as dataframes,
which can be manipulated as usual

>>> import mundi
>>> df = mundi.countries(); df
...

The library creates a custom ``.mundi`` accessor that exposes additional
methods not present in regular data frames. The most important of these, is
the ability to extend the data frame with additional columns available from Mundi
itself or from a plugin.

>>> df = df.mundi.extend("continent", "income_level"); df
...

>>> south_america = df.mundi.select(continent="South America")
>>> countries = south_america.mundi.load()

.. note:: The data files of this package (CSV, pickles, SQLite, JSON) are no longer tracked. They live in git history at commit ``dd6e9ae`` and earlier.
