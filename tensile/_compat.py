"""Compatibility for the pre-package import paths and isolated engine loaders."""
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
import sys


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
