import pandas as pd
from .loader import DATA_LOADERS


@pd.api.extensions.register_dataframe_accessor('mundi')
class MundiDataFrameAcessor:
    def __new__(cls, obj):
        if "mundi" in obj:
            return obj["mundi"]
        return super().__new__(cls)

    def __init__(self, obj):
        self._df = obj

    def select(self, **kwargs):
        """
        Select interface of mundi.
        """
        df = self._df
        (k, v), *rest = kwargs.items()
        m = mask(df, k, v)
        for k, v in rest:
            m &= mask(df, k, v)
        return df[m]

    def extend(self, *cols):
        """
        Extend dataframe with the given columns.
        """
        df = self._df.copy()
        for col in cols:
            if col not in df:
                extra = extend(df, col)
                df[extra.columns] = extra
        return df


def mask(df, col, value):
    """
    Return a boolean mask with values in which df[col] == value
    """
    if col not in df:
        df = extend(df, col)
    return df[col] == value


def extend(df, name):
    """
    Load additional data from the given data source.
    """
    try:
        fn = DATA_LOADERS[name]
    except KeyError:
        msg = f'Mundi does not know how to load {name!r} columns.'
        raise ValueError(msg)
    return fn(df)
