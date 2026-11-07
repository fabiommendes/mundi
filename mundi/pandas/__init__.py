from . import demography_accessor
from . import mundi_accessor
from pandas import DataFrame as _DataFrame, Series as _Series
from typing import TYPE_CHECKING

# Fool s static analysis into believing that mundi.DataFrame is a subclass with .mundi and .demography attributes so
# static analysis can understand/inspect mundi-enabled data frame accessors.
#
# Indeed, during runtime, those classes, it is only an alias to pd.DataFrame and pd.Series.

if TYPE_CHECKING:
    class DataFrame(_DataFrame):
        mundi: mundi_accessor.MundiDataFrameAccessor
        demography: demography_accessor.DemographyDataFrameAccessor

    class Series(_Series):
        mundi: mundi_accessor.MundiSeriesAccessor
        demography: demography_accessor.DemographySeriesAccessor

else:
    DataFrame = _DataFrame
    Series = _Series