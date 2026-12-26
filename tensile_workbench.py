"""Compatibility import; implementation lives in tensile.app.workbench."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.app.workbench', globals())
