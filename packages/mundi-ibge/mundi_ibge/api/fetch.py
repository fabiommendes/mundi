import os
import re
import shelve
import time
import warnings
from pathlib import Path

GOOD_EXCEPTIONS = ()
CACHE_FILE = Path(os.path.expanduser('~')) / '.ibge-cache.db'


def fetch(url, cache=True):
    """
    Fetch data from URL.
    """

    if not re.match(r'^(https?|ftp|ssh)://', url):
        url = 'https://servicodados.ibge.gov.br/api/' + url.lstrip('/')

    if cache:
        try:
            return retrieve_from_cache(url)
        except KeyError:
            try:
                result = _fetch(url)
            except GOOD_EXCEPTIONS as ex:
                save_to_cache(url, ex)
                raise
            save_to_cache(url, result)
    else:
        result = _fetch(url)
    return result


def _fetch(url):
    import requests

    for sleep in range(10):
        try:
            response = requests.get(url)
            return response.json(strict=False)
        except requests.ConnectionError:
            warnings.warn(f"Error loading url: {url}, retrying")
            time.sleep(2 * sleep)
    raise TimeoutError("exceeded the maximum number of attempts")


def retrieve_from_cache(url):
    """
    Retrieve data from API cache.
    """
    import dbm

    for sleep in range(10):
        try:
            with shelve.open(str(CACHE_FILE), 'r') as cache:
                value = cache[url]
        except dbm.error:
            time.sleep(0.1 * sleep)
    if isinstance(value, Exception):
        raise value
    return value


def save_to_cache(url, data):
    """
    Save data to API cache.
    """
    with shelve.open(str(CACHE_FILE), 'c') as cache:
        cache[url] = data


def clear_cache():
    """
    Remove the cache file.
    """
    os.unlink(CACHE_FILE)
