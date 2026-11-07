class BaseAccessor:
    """
    Base class for all mundi accessors.
    """

    def __new__(cls, obj):
        if "mundi" in obj:
            return obj["mundi"]
        return super().__new__(cls)

    def __init__(self, obj):
        self._data = obj