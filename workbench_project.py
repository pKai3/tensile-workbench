"""Compatibility import; implementation lives in tensile.storage.project."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.storage.project', globals())
