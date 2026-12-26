"""Compatibility import; implementation lives in tensile.plotting.exports."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.plotting.exports', globals())
