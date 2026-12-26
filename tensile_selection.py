"""Compatibility import; implementation lives in tensile.data.selection."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.data.selection', globals())
