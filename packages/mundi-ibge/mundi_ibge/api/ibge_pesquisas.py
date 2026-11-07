from functools import lru_cache

import pandas as pd
import json

from .fetch import fetch
from .transforms import take_last, clean
from .id_map import ibge_region_id


def load_indicators(id, indicators, regions, kind=int, raw=False):
    """
    Load indicators from census data.
    """
    regions = [ibge_region_id(x, True) for x in regions]
    url = "v1/pesquisas/{}/indicadores/{}/resultados/{}?groupBy=localidade"
    url = url.format(id, '|'.join(map(str, indicators)), '|'.join(map(str, regions)))

    kwargs = {'key': "indicador", 'value': ("res", take_last >> kind)}
    data = fetch(url)
    if raw:
        return data
    return {res["localidade"]: clean(res["res"], **kwargs) for res in data}


def load_indicators_df(id, indicators, regions, kind=int):
    """
    Load indicators from census data and return a dataframe.
    """
    data = load_indicators(id, indicators, regions, kind=kind)
    df = pd.DataFrame({
        loc: pd.Series(raw) for loc, raw in data.items()
    }).T

    try:
        fn = dict(indicators.items()).get
    except AttributeError:
        return df
    else:
        df.columns = [fn(x) for x in df.columns]
    return df


def load_indicator_list(id):
    """
    Return the hierarchy of indicators.
    """
    data = fetch(f'v1/pesquisas/{id}/indicadores/')
    return simplify_indicator_list(data)


def simplify_indicator_list(db):
    """
    Simplify indicator hierarchy and return a list of dicts, with description
    featured in the "descr" key.
    """
    out = {}
    for obj in db:
        children = obj.get("children")
        if children:
            out[obj["id"]] = {
                "descr": obj["indicador"],
                **simplify_indicator_list(children),
            }
        else:
            out[obj["id"]] = obj["indicador"]

    return out


@lru_cache(1)
def column_names():
    from mundi_ibge.data import DATABASE_PATH

    with (DATABASE_PATH / "column-map.json").open() as fd:
        return json.load(fd)
