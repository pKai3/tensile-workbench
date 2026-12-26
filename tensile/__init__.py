"""Tensile Workbench packages; importing this namespace does not start the app."""
from ._compat import install_legacy_imports as _install_legacy_imports

_install_legacy_imports()
del _install_legacy_imports
