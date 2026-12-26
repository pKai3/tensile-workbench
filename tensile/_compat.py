"""Compatibility for the pre-package import paths and isolated engine loaders."""
from importlib import import_module
from importlib.util import find_spec, spec_from_loader
from pathlib import Path
import sys
from ._module_map import MODULES


class _LegacyImports:
    """Resolve historical internal names after a Workbench entry point is loaded."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname in MODULES:
            return spec_from_loader(fullname, self)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        # Replace the temporary alias without changing the canonical module's
        # name/spec. In particular, worker classes must retain their identities.
        sys.modules[module.__name__] = import_module(MODULES[module.__name__])


def install_legacy_imports():
    if not any(isinstance(finder, _LegacyImports) for finder in sys.meta_path):
        sys.meta_path.append(_LegacyImports())


def expose(legacy_name, target, namespace):
    if legacy_name.startswith(('_tensile_preview_', '_tensile_background_')):
        # Older/copy-only project folders load tensile_core.py into a private
        # module. Preserve separate engine globals, rather than aliasing the
        # shared core and allowing one workspace to alter another's settings.
        source = find_spec(target).origin
        namespace['__file__'] = source
        namespace['__package__'] = target.rpartition('.')[0]
        exec(compile(Path(source).read_bytes(), source, 'exec'), namespace)
    else:
        # An alias, not copied symbols: patches, caches and class identity must
        # be identical through both old and new import paths.
        sys.modules[legacy_name] = import_module(target)
