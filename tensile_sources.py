"""Compatibility import; implementation lives in tensile.data.sources."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.data.sources', globals())
