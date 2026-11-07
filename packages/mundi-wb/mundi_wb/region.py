from sidekick import Record


class Region(Record):
    code: str
    name: str


class Country(Region):
    code: str
    name: str
    code_alpha3: str
    code_numeric: str
    official_name: str
