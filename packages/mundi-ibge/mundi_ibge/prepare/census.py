import pandas as pd
import sidekick as sk
import numpy as np

from .base import Importer
from ..api import STATES, CITIES
from ..api import load_demography, load_indicator_list, load_indicators_df
from ..api.ibge_pesquisas import column_names


class Demography(Importer):
    FORMAT = "pkl"

    def load(self):
        idx = 1
        res = [load_demography(STATES)]
        self.log("Loaded states")

        # No info for MESO_REGIONS, MICRO_REGIONS, DISTRICTS
        for grp in [CITIES]:
            for i, row in enumerate(sk.partition(50, sorted(grp), pad=None)):
                res.append(load_demography(filter(None, row)))
                self.log(f"Loading group of regions: {idx}")
                idx += 1

        df = drop_index_duplicates(pd.concat(res))
        df.index = pd.MultiIndex.from_tuples(("demography", *t) for t in df.index)
        return df


class Municipalities(Importer):
    FORMAT = "pkl"
    KEY = "summary"

    def load(self):
        res = []
        idx = 1
        names = column_names()
        indicators = load_indicator_list(33)
        indicators = {k: names.get(v, v) for k, v in indicators.items()}

        for grp in [CITIES]:
            for i, row in enumerate(sk.partition(50, sorted(grp), pad=None)):
                res.append(load_indicators_df(33, indicators, filter(None, row),
                                              kind=lambda x: x))
                self.log(f"Loading municipalities: {idx}")
                idx += 1

        return drop_index_duplicates(pd.concat(res))


def drop_index_duplicates(df, keep="last"):
    """
    Drop all repeated rows from the index.
    """
    columns = df.columns
    df.columns = np.arange(df.shape[1])
    df["id"] = df.index
    df.drop_duplicates("id", keep=keep, inplace=True)
    df.index = df.pop("id")
    df.columns = columns
    return df.sort_index()


if __name__ == "__main__":
    print(Municipalities().load())
