"""Compatibility import; implementation lives in tensile.runtime.live_plots."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.runtime.live_plots', globals())
