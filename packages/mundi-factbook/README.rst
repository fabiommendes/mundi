=================
Python's Factbook
=================

.. image:: https://gitlab.com/altjohndev/fabiommendes-covid-19/badges/master/pipeline.svg
   :target: https://github.com/fabiommendes/covid-19/commits/master

.. image:: https://gitlab.com/altjohndev/fabiommendes-covid-19/badges/master/coverage.svg
   :target: https://github.com/fabiommendes/covid-19/commits/master

This is a Python library liberates CIA's Factbook data from CIA web servers.

The CIA's factbook is a valuable source of information about all countries around the World.
CIA is kind enough (?) to share this data openly, but unfortunately, the complete Factbook is
distributed in a 1.7GB zip file filled with not-so-useful media files and stores information
using the worst possible formats.

This package liberates this data to be usable from Python. No webscrapping, no quick and
dirt HTML parsing, we done all of this for you. Just `import factbook` and be ready to go ;-)

Usage
=====

First, you need to install it using `pip install factbook` or your method of choice.
Secondly, just import it and be happy:

>>> import factbook
>>> brazil = factbook.country("br")
>>> print(brazil.summary())

