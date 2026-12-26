"""Compatibility import; implementation lives in tensile.storage.locations."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.storage.locations', globals())
