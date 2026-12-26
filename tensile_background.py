"""Compatibility import; implementation lives in tensile.runtime.background."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.runtime.background', globals())
