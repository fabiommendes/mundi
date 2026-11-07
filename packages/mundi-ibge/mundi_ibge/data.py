import pandas as pd
from pathlib import Path
from functools import lru_cache

DATABASE_PATH = Path(__file__).parent / "databases"


@lru_cache(1)
def db_demography():
    """
    Return the demography table.
    """
    return load_db("db-demography.pkl.gz")


@lru_cache(1)
def db_summary():
    """
    Return summary table for municipalities.
    """
    return load_db("db-summary.pkl.gz")


def load_db(name, key=None):
    """
    Load database from file
    """
    path = str(DATABASE_PATH / name)

    if path.endswith('.pkl.gz'):
        return pd.read_pickle(path)
    elif path.endswith('.sqlite'):
        from sqlite3 import connect
        with connect(path) as conn:
            return pd.read_sql_query(f"SELECT * FROM {key};", conn)
    elif path.endswith('.hdf5'):
        return pd.read_sql_query(path, key)

    raise ValueError(f'invalid db name: {name!r}')


def cache_clear():
    """
    Clear all caches.
    """
    for fn in [db_demography, db_summary]:
        fn.cache_clear()
