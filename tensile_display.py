"""Compatibility import; implementation lives in tensile.plotting.display."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.plotting.display', globals())
