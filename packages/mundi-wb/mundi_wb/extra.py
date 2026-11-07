from pandas import CategoricalDtype
from . import loader

UNIncomeCategory = CategoricalDtype(
    categories=["low", "lower-middle", "upper-middle", "high"],
    ordered=True,
)

UNDevelopmentCategory = CategoricalDtype(
    categories=["least-developed", "developing", "transitional", "developed"],
    ordered=True,
)

Continent = CategoricalDtype(
    categories=["Antartica", "South America", "Central America", "North America",
                "Africa", "Europe", "Asia", "Oceania"],
    ordered=True,
)


@loader.filtering_from_data(["continent"])
def extend_continent():
    return loader.load_database("extra.pkl.gz")


@loader.filtering_from_data(["un_income_level"])
def extend_income_level():
    return loader.load_database("extra.pkl.gz")


@loader.filtering_from_data(["un_development_level"])
def extend_development_level():
    return loader.load_database("extra.pkl.gz")
