import re
from types import MappingProxyType
from typing import Callable, Sequence, Iterable, TypeVar

import sidekick as sk

ToIterable = Callable[[Iterable], Iterable]
DB = Sequence[dict]
T = TypeVar('T')
fn_T = Callable[[Iterable], T]


#
# Scan JSON-like data structures
#
def find(db, ref):
    """
    Find element into JSON db.
    """
    first, *rest = _find(db, ref)
    if rest:
        raise ValueError("multiple values")
    return first


def find_all(db, ref, to: ToIterable = list) -> Iterable:
    """
    Return list of elements with the given ref.
    """
    return to(_find(db, ref))


def _find(db, ref) -> Iterable:
    for obj in db:
        if obj["id"] == ref:
            yield obj
        yield from _find(obj["children"], ref)


def flatten(db, to: fn_T = list) -> T:
    """
    Flatten db by iterating over all children depth-first.
    """
    return to(_flatten(db))


def _flatten(db, fn=lambda x: x):
    for obj in db:
        yield fn(obj)
        yield from _flatten(obj.get("children", ()), fn)


def clean(db, root=None, key="id", value="indicador", to: fn_T = dict) -> T:
    """
    Flatten db and return a dictionary with contents of the (key, value) keys.
    """
    key_fn = to_key_fn(key)
    value_fn = to_key_fn(value)
    if root is not None:
        db = find(db, root)["children"]
    return to(_flatten(db, lambda x: (key_fn(x), value_fn(x))))


def to_key_fn(obj):
    """
    Flexible interpretation to item getters functions.

    Callable -> call item to extract value.
    Tuples   -> must be a (key, fn) to return a function that extracts fn(x[key]).
    Other    -> extract x[key].
    """
    if isinstance(obj, tuple):
        key, fn = obj
        return lambda x: fn(x[key])
    elif callable(obj):
        return obj
    else:
        key = obj
        return lambda x: x[key]


#
# Transform scalars and clean up IBGE data
#
@sk.fn
def take_last(dic):
    """
    In a mapping of {year: value} pairs, take the value corresponding to the
    last year.

    Those maps appear frequently in JSON structures from IBGE API.
    """
    return max(dic.items(), key=lambda x: (x[1] is not None, x[0]))[1]


def parse_demography_index(x, ad_hoc=MappingProxyType({'1': '0'})):
    """
    Parse strings such as "1 a 4 anos de idade" into more compact strings
    of the form "1-4".
    """
    x = re.sub(r'[a-zA-Z ]+', ' ', x).strip().replace(' ', '-')
    return int(ad_hoc.get(x, x).split('-')[0])


@sk.fn.curry(1)
def safe_int(x, default=None):
    """
    Convert string value to integer. Invalid strings are converted to None or the
    given default value.
    """
    try:
        return int(x)
    except ValueError:
        return default
