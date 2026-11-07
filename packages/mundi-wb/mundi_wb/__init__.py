"""
Provide lists in the United Nation's World Economic Situation and Prospects
as sequences of Pycountry elements.
"""
__author__ = "Fábio Mendes"
__version__ = "0.1.1"

from .db import countries
from . import pandas

del pandas
