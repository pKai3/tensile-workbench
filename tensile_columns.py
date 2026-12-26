"""Compatibility import; implementation lives in tensile.data.columns."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.data.columns', globals())
