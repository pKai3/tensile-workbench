"""Compatibility import; implementation lives in tensile.storage.settings."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.storage.settings', globals())
