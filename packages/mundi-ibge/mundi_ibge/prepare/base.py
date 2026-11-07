from pathlib import Path

from mundi.prepare import Loader as Base


class Importer(Base):
    DATA = Path('./data').resolve()
    if not DATA.exists():
        DATA = (Path(__file__).resolve().parent.parent.parent / 'data')
    DATABASES = (Path(__file__).parent.parent / 'databases').resolve()
