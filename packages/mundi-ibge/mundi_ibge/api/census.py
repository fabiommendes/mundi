import numpy as np
import pandas as pd

from .ibge_pesquisas import load_indicators
from .fetch import fetch
from .id_map import ibge_region_id, mundi_region_id
from .transforms import clean, parse_demography_index, safe_int

CENSUS_ID = 23
CENSUS_INDICATORS = fetch('v1/pesquisas/23/indicadores/')
MALE_DEMOGRAPHY = clean(CENSUS_INDICATORS, 27691)
FEMALE_DEMOGRAPHY = clean(CENSUS_INDICATORS, 27718)
del CENSUS_INDICATORS


def load_demography(regions):
    """
    Load a dataframe with the demographic information about all the given
    region.
    """

    codes = [ibge_region_id(code, True) for code in regions]
    indicators = {*MALE_DEMOGRAPHY, *FEMALE_DEMOGRAPHY}
    data = load_indicators(CENSUS_ID, indicators, codes, kind=safe_int(default=0))
    idx = map(parse_demography_index, MALE_DEMOGRAPHY.values())

    rows = []
    for k, v in data.items():
        df = _convert_demography(v)
        males = df["male"]
        females = df["female"]
        rows.append(np.concatenate([males, females]))

    cols = pd.MultiIndex.from_product([("male", "female"), idx])
    df = pd.DataFrame(rows, columns=cols, index=data)
    df.index = [mundi_region_id(x) for x in df.index]
    return df


def _convert_demography(data):
    """
    Helper function that converts a dictionary to a dataframe with demography
    for a single region.
    """
    opts = [MALE_DEMOGRAPHY, FEMALE_DEMOGRAPHY]
    df = pd.DataFrame([
        pd.Series({v: data[k] for k, v in obj.items()})
        for obj in opts
    ], index=["male", "female"]).T
    df.index = [parse_demography_index(x) for x in df.index]
    return df
