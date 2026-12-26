"""Compatibility of grouped source with existing imports, workers and resources."""
import importlib
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.widget_fixture import WidgetTestCase
from selection_fixture import make_fixture
from tensile._module_map import MODULES
from tensile.paths import APP_ROOT


class PackageLayoutTests(WidgetTestCase):
    def test_old_imports_alias_real_modules_and_keep_old_worker_pickles_readable(self):
        for old, new in MODULES.items():
            with self.subTest(module=old):
                legacy = importlib.import_module(old)
                implementation = importlib.import_module(new)
                self.assertIs(legacy, implementation)
                self.assertEqual(Path(implementation.__file__).resolve(),
                                 APP_ROOT / (new.replace('.', '/') + '.py'))
        from tensile.runtime.background import SessionSnapshot
        snapshot = SessionSnapshot(b'synthetic worker payload')
        original = SessionSnapshot.__module__
        try:
            SessionSnapshot.__module__ = 'tensile_background'
            legacy_pickle = pickle.dumps(snapshot)
        finally:
            SessionSnapshot.__module__ = original
        self.assertEqual(pickle.loads(legacy_pickle), snapshot)
        # An unchanged legacy entry point enables old internal imports in a
        # fresh process, without installing a package or startup hook.
        script = """
import tensile_workbench
import importlib
from tensile._module_map import MODULES
for old, new in MODULES.items():
    assert importlib.import_module(new) is importlib.import_module(old), old
"""
        subprocess.run([sys.executable, '-c', script], cwd=APP_ROOT, check=True)

    def test_namespace_is_lightweight_and_assets_resolve_outside_working_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = """
import sys
import tensile
assert not {'numpy', 'scipy', 'ipywidgets', 'tensile.app.workbench'} & sys.modules.keys()
from tensile.paths import APP_ROOT
assert str(APP_ROOT) == sys.argv[1]
from tensile.ui.page_layout import _STATIC
assert _STATIC == APP_ROOT / 'web/static'
from tensile.ui.activity import BusyOverlay
assert BusyOverlay.loader_svg.default_value == (_STATIC / 'tensile-loading.svg').read_text()
import tensile.ui.reduction_area_view
"""
            # All compatibility imports are already checked above; here exercise
            # actual import-time web resources with a different current directory.
            env = {**os.environ, 'PYTHONPATH': str(APP_ROOT)}
            subprocess.run([sys.executable, '-c', script, str(APP_ROOT)], cwd=tmp, env=env, check=True)

    def test_packaged_and_copied_legacy_engine_loaders_keep_workspace_globals_separate(self):
        from tensile.app.workbench import PreviewSession
        from tensile.runtime.background import capture_session, _restore_session
        import tensile.analysis.core as shared
        with tempfile.TemporaryDirectory() as tmp:
            roots = [Path(tmp).resolve() / name for name in ('packaged', 'legacy')]
            for root in roots:
                make_fixture(root)
            source = roots[0] / 'tensile/analysis/core.py'
            source.parent.mkdir(parents=True)
            shutil.copy2(APP_ROOT / 'tensile/analysis/core.py', source)
            first, second = [PreviewSession(root) for root in roots]
            self.assertEqual(first.engine_path, source)
            self.assertEqual(second.engine_path, roots[1] / 'tensile_core.py')
            first.engine.NAME_LOOKUP['synthetic-private'] = 'First workspace'
            self.assertNotIn('synthetic-private', second.engine.NAME_LOOKUP)
            self.assertNotIn('synthetic-private', shared.NAME_LOOKUP)
            restored = _restore_session(capture_session(first).payload)
            self.assertIsNot(restored.engine, first.engine)
            source.write_text(source.read_text() + '\n# changed after snapshot\n')
            with self.assertRaisesRegex(RuntimeError, 'Calculation source changed'):
                _restore_session(capture_session(first).payload)


if __name__ == '__main__':
    unittest.main()
