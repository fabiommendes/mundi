import mundi
import pandas as pd

#
# Constants
#
import mundi.functions

BR = mundi.functions.regions(country_code="BR")
MUNDI_TO_IBGE_CODES = BR["numeric_code"].to_dict()
IBGE_TO_MUNDI_CODES = {v: k for k, v in MUNDI_TO_IBGE_CODES.items()}

# Update cities with 6 digit codes
IBGE_TO_MUNDI_CODES.update({
    k[:-1]: v for k, v in IBGE_TO_MUNDI_CODES.items()
    if k is not pd.NA and len(k) == 7
})

#
# Collections of regions
#
STATES = {k for k in BR[BR.type == "state"].index if k != "BR-FN"}
MESO_REGIONS = {k for k in BR[BR.type == "meso-region"].index}
MICRO_REGIONS = {k for k in BR[BR.type == "micro-region"].index}
DISTRICTS = {k for k in BR[BR.type == "district"].index}
CITIES = {k for k in BR[BR.type == "municipality"].index}
del BR


def ibge_region_id(code, bypass_numeric=False):
    """
    Return IBGE region numeric id from mundi id code.
    """
    if bypass_numeric and code.isdigit():
        return code
    try:
        return MUNDI_TO_IBGE_CODES[code]
    except KeyError:
        raise ValueError(f'invalid code: {code}')


def mundi_region_id(code):
    """
    Convert IBGE numeric code to the corresponding mundi id.
    """
    try:
        return IBGE_TO_MUNDI_CODES[code]
    except KeyError:
        raise ValueError(f'invalid code: {code}')
