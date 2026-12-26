"""Compatibility import; implementation lives in tensile.ui.backup_ui."""
from tensile._compat import expose as _expose
_expose(__name__, 'tensile.ui.backup_ui', globals())
