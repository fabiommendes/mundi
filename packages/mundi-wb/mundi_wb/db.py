from pathlib import Path
import pandas as pd


class CountriesDb:
    """
    Implements the countries() callable.
    """
    def __init__(self, path):
        self._path = path
        self._is_loaded = False
        self._data = None

    def __call__(self, *args, **kwargs):
        df = self._load()
        if args:
            df = df.mundi.extend(*args)
        if kwargs:
            df = df.mundi.select(**kwargs)
        return df

    def _load(self):
        if self._is_loaded:
            return self._data

        self._data = pd.read_pickle(self._path)
        self._is_loaded = True
        return self._data


countries = CountriesDb(Path(__file__).parent / 'databases' / 'countries.pkl.gz')
