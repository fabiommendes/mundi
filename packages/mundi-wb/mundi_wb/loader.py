from sidekick import import_later
from pathlib import Path
import pandas as pd

DATABASES = Path(__file__).parent / "databases"
DATA_LOADERS = {
    "continents": import_later("mundi.extra:extend_continent"),
    "income_level": import_later("mundi.extra:extend_income_level"),
    "development_level": import_later("mundi.extra:extend_development_level"),
}


def filter_from_data(data, df):
    """
    Filter data in the first argument to present only the rows present in the
    second.
    """
    return data.loc[df.index]


def filtering_from_data(cols=slice(None)):
    """
    Transforms a function that loads a data frame into a function that filters
    the rows of this data frame from the data in the first argument.
    """

    def decorator(fn):
        data = None

        def loader(df):
            nonlocal data

            if data is None:
                data = fn()
            return filter_from_data(data[cols], df)
    
        return loader

    return decorator


def load_database(name):
    """
    Load data from databases.
    """
    return pd.read_pickle(DATABASES / name)
