"""Compatibility import; implementation lives in tensile.app.startup."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.app.startup', globals())
