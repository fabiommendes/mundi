import pandas as pd

import mundi.functions
from .data import db_demography


def load_demography(id):
    """
    Load age distribution for given the given city, region or state and return
    dataset.

    If input is a string, load a single dataframe with [male, female] columns
    and age groups in the index. If input is a sequence or dataframe, return
    a transposed dataframe with age distributions in the columns and regions
    in the rows.

    Args:
        id:
            Mundi id for city/region/etc.
    """
    db = db_demography()
    if isinstance(id, (pd.DataFrame, pd.Series)):
        id = id.index

    if isinstance(id, str):
        df = db.loc[id]
        df = pd.DataFrame({"male": df["male"].T, "female": df["female"].T})
        df.index.name = "ages"
    else:
        df = db.reindex(id)
        df.columns = pd.MultiIndex.from_tuples([("demography", *t) for t in df.columns])
    return df


def age_split_fraction(df, thresh=60):
    """
    Return the fraction of population with age greater than the given
    threshold.

    The threshold must be present in the classification.
    """
    df = normalize_demography(df)
    total = 0
    age60_p = 0
    for col in ["male", "female"]:
        series = df[col]
        total += series.loc[:, thresh:].sum(1)
        age60_p += series.sum(1)
    return age60_p / total


def normalize_demography(df):
    """
    Normalize the demography dataframe to put age groups in the columns using
    a structure similar to the result of load_demography.
    """
    if isinstance(df, (str, pd.Index)):
        return load_demography([df])
    if "demography" in df.columns:
        return df[["demography"]]
    else:
        cols = ["male", "female"]
        df = df[cols]
        df.columns = pd.MultiIndex.from_tuples(["demography", x] for x in cols)
        return df

import mundi

regions = mundi.functions.regions(country_code="BR", type="meso-region")
cities = mundi.functions.regions(country_code="BR", type="municipality")

db = db_demography()
print(db.reindex(cities.index))

## data = load_demography(cities.index)
#data["parent_id"] = cities["parent_id"]
#df = data.groupby("parent_id").sum()
#print(df)



