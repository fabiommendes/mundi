import os
import pickle
from pathlib import Path
from bs4 import BeautifulSoup
import json

NOT_GIVEN = object()
BLACKLIST = {
    'zh.json',  # Atlantic Ocean
    'zn.json',  # Pacific Ocean
    'oo.json',  # Southern Ocean
    'xq.json',  # Artic Ocean
    'xx.json',  # World

    # Temporary
    'su.json',
    'fq.json',
    'od.json',
}


def scrap_json(path: Path):
    base = path / "json"
    save_path = Path(__file__).parent / "datasets" / "countries"
    values = []
    for sub in os.listdir(str(base)):
        if str(sub) not in BLACKLIST:
            country = scrap_json_file(base / sub)
            code = country["code"]
            with (save_path / f'{code}.pickle') as fd:
                pickle.dump(country, fd)
            values.append(country)

    return values


def scrap_json_file(path: Path):
    with path.open('r') as fd:
        decoder = json.JSONDecoder(strict=False)
        data = decoder.decode(fd.read())
    try:
        info = scrap_html_in_json_data(data.pop("html"))
    except Exception as e:
        raise ValueError(f'error processing {path!r}:\n    {data}: {e}') from e
    return {**data, **info}


def scrap_html_in_json_data(html: str) -> dict:
    soup = BeautifulSoup(html, 'lxml')
    cat = lambda x: soup.select(f'#{x}-category-section')[0]
    info = {
        "intro": subfield_text(soup, "#introduction-category-section"),
        "geography": scrap_geography(cat("geography")),
        # "society": scrap_geography(cat("people-and-society")),
    }

    # import pprint as p;
    # p.pprint(info, indent=2, sort_dicts=False)
    # raise
    return info


def scrap_geography(geo) -> dict:
    return {
        "location": subfield_text(geo, "location"),
        "coords": subfield_text(geo, "geographic-coordinates"),
        "map_ref": subfield_text(geo, "map-references"),
        "area": {
            "total": subfield_numeric(geo, "area", 0, 0),
            "land": subfield_numeric(geo, "area", 1, 0),
        },
        # "boundaries": {
        #     "land": subfield_numeric(geo, "land-boundaries"),
        #     "coastline": subfield_numeric(geo, "coastline"),
        # },
        # "maritime_claims": {
        #     "territorial_sea": subfield_numeric(geo, "maritime-claims", 0),
        #     "continental_shelf": subfield_numeric(geo, "maritime-claims", 1),
        #     "exclusive_fishing_zone": subfield_numeric(geo, "maritime-claims", 2, None),
        # },
        # "climate": subfield_text(geo, "climate"),
        # "terrain": subfield_text(geo, "terrain"),
        # "elevation": subfield_numeric(geo, "elevation"),
        # "natural_resources": subfield_text(geo, "natural-resources"),
    }


def scrap_people_and_society(soup) -> dict:
    data = {}
    return data


def scrap_government(soup) -> dict:
    data = {}
    return data


def scrap_economy(soup) -> dict:
    data = {}
    return data


def scrap_energy(soup) -> dict:
    data = {}
    return data


def scrap_communications(soup) -> dict:
    data = {}
    return data


def scrap_military_and_security(soup) -> dict:
    data = {}
    return data


def scrap_transportation(soup) -> dict:
    data = {}
    return data


def scrap_transnatio(soup) -> dict:
    data = {}
    return data


def subfield_text(soup, id, idx=0):
    id = id if id.startswith("#") else f"#field-{id}"
    return soup.select(f"{id} .category_data.subfield.text")[idx].text


def subfield_numeric(soup, id, idx=0, default=NOT_GIVEN):
    id = id if id.startswith("#") else f"#field-{id}"
    soups = soup.select(f"{id} .category_data.subfield.numeric")
    try:
        soup = soups[idx]
    except IndexError:
        if default is NOT_GIVEN:
            n = len(soups)
            raise ValueError(f'could not find {id} at index {idx}, found {n} items')
        return default
    try:
        number = soup.select(".subfield-number")[0].text
        note = soup.select(".subfield-note")[0].text
    except IndexError:
        raise ValueError(f'could not find number at {id}')
    return number, note


if __name__ == '__main__':
    import sys

    *_, path = sys.argv
    scrap_json(Path(path))
