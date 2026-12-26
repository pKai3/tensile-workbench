from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch
import venv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import workbench_environment as environment

LIGHTWEIGHT_GUARD = r'''
import sys
blocked = {'numpy', 'pandas', 'matplotlib', 'scipy', 'openpyxl', 'ipywidgets',
           'jupyterlab', 'voila', 'ipykernel', 'plotly', 'anywidget',
           'tensile_core', 'tensile_workbench', 'tensile_fracture',
           'tensile_gauge', 'tensile_group_plot'}
blocked_modules = {'tensile.analysis.core', 'tensile.app.workbench',
                   'tensile.analysis.fracture', 'tensile.analysis.gauge',
                   'tensile.plotting.group_plot'}
def reject_heavy_import(event, args):
    if event == 'import' and (args[0].split('.')[0] in blocked or args[0] in blocked_modules):
        raise RuntimeError('Preflight imported ' + args[0])
sys.addaudithook(reject_heavy_import)
'''


class EnvironmentTests(WidgetTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tensile setup test ')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / 'code with spaces'
        self.root.mkdir()
        shutil.copytree(ROOT / 'tensile', self.root / 'tensile',
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for source in ROOT.glob('*.py'):
            shutil.copy2(source, self.root / source.name)
        for name in ('requirements.txt', 'requirements-windows.txt',
                     'tensile_workbench_defaults.json', 'tensile_workbench.ipynb'):
            shutil.copy2(ROOT / name, self.root / name)
        for name in ('web/templates/index.html.j2', 'web/templates/spinner.macro.html.j2',
                     'web/static/tensile-favicon.svg', 'web/static/tensile-loading.svg',
                     'web/static/tensile-theme.css', 'web/static/tensile-theme.js'):
            destination = self.root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, destination)
        self.folder = self.base / 'local support' / 'venv'
        self.folder.parent.mkdir()
        self.local = self.base / 'LocalAppData'

    def fake_python(self, system, folder=None):
        python = environment.python_in(folder or self.folder, system)
        python.parent.mkdir(parents=True, exist_ok=True)
        python.touch()
        return python

    def test_new_defaults_outside_repository_for_both_systems(self):
        mac = environment.environment_folder(self.root, 'darwin', {}, self.base / 'user')
        self.assertEqual(mac, self.base / 'user/Library/Application Support/Tensile Workbench/py314/venv')
        win = environment.environment_folder(self.root, 'win32', {'LOCALAPPDATA': str(self.local)})
        self.assertEqual(win, self.local / 'TensileWorkbench/py314/venv')
        for folder in (mac, win):
            environment.validate_environment_location(folder, self.root, {})
            self.assertFalse(folder.exists())

    def test_legacy_windows_environments_are_preserved_and_not_reused(self):
        raw = (self.root / 'requirements-windows.txt').read_bytes().replace(b'\r\n', b'\n')
        for legacy_raw, checkout_raw in ((raw, raw.replace(b'\n', b'\r\n')),
                                         (raw.replace(b'\n', b'\r\n'), raw)):
            with self.subTest(legacy_raw=legacy_raw[:40]):
                key = hashlib.sha256(legacy_raw).hexdigest()[:12]
                base = self.local / key
                legacy = base / 'TensileWorkbench' / ('v17-py313-' + key) / 'venv'
                old_python = self.fake_python('win32', legacy)
                old_python.write_bytes(b'old Python 3.13 environment')
                canonical = base / 'TensileWorkbench/venv'
                self.fake_python('win32', canonical).write_bytes(b'previous default environment')
                (self.root / 'requirements-windows.txt').write_bytes(checkout_raw)
                folder = environment.environment_folder(self.root, 'win32', {'LOCALAPPDATA': str(base)})
                self.assertEqual(folder, base / 'TensileWorkbench/py314/venv')
                self.assertEqual(old_python.read_bytes(), b'old Python 3.13 environment')
                self.assertEqual((canonical / 'Scripts/python.exe').read_bytes(), b'previous default environment')
                self.assertFalse(folder.exists())

    def test_current_windows_folder_is_reused_even_when_partial(self):
        canonical = self.local / 'TensileWorkbench/py314/venv'
        canonical.mkdir(parents=True)
        self.assertEqual(environment.environment_folder(self.root, 'win32', {'LOCALAPPDATA': str(self.local)}), canonical)

    def test_mac_upgrade_keeps_old_environment_and_caches_intact(self):
        user_home = self.base / 'user'
        base = user_home / 'Library/Application Support/Tensile Workbench'
        old_python = self.fake_python('darwin', base / 'venv')
        old_python.write_bytes(b'working Python 3.13')
        old_cache = base / 'matplotlib'
        old_cache.mkdir()
        (old_cache / 'keep').write_text('keep')
        folder = environment.environment_folder(self.root, 'darwin', {}, user_home)
        self.assertEqual(folder, base / 'py314/venv')
        self.assertEqual(old_python.read_bytes(), b'working Python 3.13')
        self.assertEqual((old_cache / 'keep').read_text(), 'keep')
        self.assertNotEqual(environment.child_environment(folder)['MPLCONFIGDIR'], str(old_cache))

    def test_override_and_unsafe_locations(self):
        for system in ('win32', 'darwin'):
            self.assertEqual(environment.environment_folder(self.root, system, {'TENSILE_ENV_DIR': str(self.folder)}), self.folder)
        with self.assertRaisesRegex(ValueError, 'absolute'):
            environment.environment_folder(self.root, 'darwin', {'TENSILE_ENV_DIR': './venv'})
        for folder in (self.root, self.root / '.venv', self.base,
                       self.base / 'OneDrive - University/venv', self.base / 'Library/CloudStorage/X/venv'):
            with self.subTest(folder=folder), self.assertRaises(ValueError):
                environment.validate_environment_location(folder, self.root, {})
        with self.assertRaises(ValueError):
            environment.validate_environment_location(self.base / 'renamed sync/venv', self.root,
                                                       {'OneDriveCommercial': str(self.base / 'renamed sync')})

    def test_missing_windows_localappdata_is_actionable(self):
        with self.assertRaisesRegex(RuntimeError, 'LOCALAPPDATA'):
            environment.environment_folder(self.root, 'win32', {})

    def test_caches_are_external_and_python_injection_is_cleared(self):
        with patch.dict(os.environ, {'PYTHONHOME': '/wrong', 'PYTHONPATH': '/wrong', 'PYTHONPYCACHEPREFIX': '/wrong'}):
            env = environment.child_environment(self.folder)
        for key in ('PYTHONHOME', 'PYTHONPATH', 'PYTHONPYCACHEPREFIX'):
            self.assertNotIn(key, env)
        for key in ('JUPYTER_CONFIG_DIR', 'JUPYTER_DATA_DIR', 'JUPYTER_RUNTIME_DIR', 'IPYTHONDIR', 'MPLCONFIGDIR'):
            self.assertTrue(Path(env[key]).is_relative_to(self.folder.parent))
        self.assertEqual(env['PYTHONDONTWRITEBYTECODE'], '1')

    def test_setup_creates_once_reuses_and_preserves_project(self):
        sentinel = self.root / 'tensile_workbench.project.json'
        sentinel.write_text('{"test": "untouched"}')
        before = sentinel.read_bytes()
        for system in ('darwin', 'win32'):
            folder = self.folder.parent / system / 'venv'
            folder.parent.mkdir()
            def create(target):
                self.fake_python(system, target)
            with patch.object(environment.venv, 'EnvBuilder') as builder, \
                 patch.object(environment.subprocess, 'run') as run, \
                 patch.object(environment.subprocess, 'check_output', return_value='synthetic==1\n'), \
                 redirect_stdout(io.StringIO()):
                builder.return_value.create.side_effect = create
                environment.setup(folder, self.root, system)
                environment.setup(folder, self.root, system)
            builder.return_value.create.assert_called_once_with(folder)
            builder.assert_called_once_with(with_pip=True)
            commands = [call.args[0] for call in run.call_args_list]
            installs = [command for command in commands if command[1:4] == ['-m', 'pip', 'install']]
            self.assertEqual(len(installs), 2)
            self.assertIn('--no-cache-dir', installs[0])
            self.assertIn('--only-binary=:all:', installs[0])
            self.assertNotIn('--upgrade', installs[0])
            self.assertEqual(installs[0][-1], str(self.root / 'requirements.txt'))
            self.assertEqual(commands[0][2], environment.RUNTIME_CHECK)
            self.assertTrue(any(environment.CHECK in command for command in commands))
            self.assertTrue(any('--sys-prefix' in command and 'python3' in command for command in commands))
            self.assertFalse(any('jupyterlab' in command for command in commands))
            self.assertTrue((folder.parent / 'setup-complete.json').is_file())
        self.assertEqual(sentinel.read_bytes(), before)
        self.assertFalse((self.root / 'output').exists())

    def test_failure_does_not_claim_success_or_launch(self):
        self.fake_python('darwin')
        with patch.object(environment.subprocess, 'run', side_effect=[None, subprocess.CalledProcessError(1, 'pip')]) as run, \
             patch.object(environment.subprocess, 'check_output') as freeze, redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                environment.setup(self.folder, self.root, 'darwin')
        self.assertEqual(run.call_count, 2)
        freeze.assert_not_called()
        self.assertFalse((self.folder.parent / 'setup-complete.json').exists())

    def test_wrong_environment_fails_before_pip(self):
        self.fake_python('darwin')
        with patch.object(environment.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'check')) as run, \
             redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                environment.setup(self.folder, self.root, 'darwin')
        self.assertEqual(run.call_count, 1)
        self.assertNotIn('pip', run.call_args.args[0])

    def test_partial_environment_is_not_overwritten(self):
        self.folder.mkdir()
        sentinel = self.folder / 'keep'
        sentinel.write_text('keep')
        with patch.object(environment.venv, 'EnvBuilder') as builder, redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'not overwritten'):
                environment.setup(self.folder, self.root, 'darwin')
        builder.assert_not_called()
        self.assertEqual(sentinel.read_text(), 'keep')

    def test_launch_uses_selected_interpreter_from_any_cwd_and_does_not_install(self):
        for system in ('darwin', 'win32'):
            python = self.fake_python(system)
            with patch.object(environment, 'require_runtime'), patch.object(environment.sys, 'platform', system), \
                 patch.dict(os.environ, {'TENSILE_ENV_DIR': str(self.folder)}), \
                 patch.object(environment.subprocess, 'run') as run, \
                 patch.object(environment.venv, 'EnvBuilder') as builder, redirect_stdout(io.StringIO()):
                self.assertEqual(environment.main(['launch'], self.root), 0)
            builder.assert_not_called()
            self.assertEqual(run.call_count, 2)
            self.assertIn(environment.QUICK_CHECK, run.call_args_list[0].args[0])
            self.assertEqual(run.call_args_list[-1].args[0], [str(python), str(self.root / 'launch_workbench.py')])
            self.assertEqual(run.call_args.kwargs['cwd'], self.root)
            self.assertFalse(any('pip' in call.args[0] for call in run.call_args_list))

    def test_missing_environment_tells_user_to_run_setup(self):
        with patch.object(environment, 'require_runtime'), \
             patch.dict(os.environ, {'TENSILE_ENV_DIR': str(self.folder)}), \
             patch.object(environment.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Run Install Tensile Workbench - '):
                environment.main(['launch'], self.root)
        run.assert_not_called()

    def test_check_does_not_launch_or_install(self):
        self.fake_python(sys.platform)
        with patch.object(environment, 'require_runtime'), \
             patch.dict(os.environ, {'TENSILE_ENV_DIR': str(self.folder)}), \
             patch.object(environment.subprocess, 'run') as run, redirect_stdout(io.StringIO()):
            self.assertEqual(environment.main(['check'], self.root), 0)
        self.assertEqual(run.call_count, 1)
        self.assertIn(environment.CHECK, run.call_args.args[0])

    def test_windows_app_installer_reuses_setup_and_selected_environment(self):
        python = self.fake_python('win32')
        with patch.object(environment, 'require_runtime'), patch.object(environment.sys, 'platform', 'win32'), \
             patch.dict(os.environ, {'TENSILE_ENV_DIR': str(self.folder)}), \
             patch.object(environment, 'setup') as setup, patch.object(environment, 'run') as run:
            self.assertEqual(environment.main(['install-app'], self.root), 0)
        setup.assert_called_once_with(self.folder, self.root)
        self.assertEqual(run.call_args.args[:2], ([python, self.root / 'tools/install_windows_app.py'], self.root))
        self.assertEqual(run.call_args.args[2]['TENSILE_ENV_DIR'], str(self.folder))

    def test_desktop_launch_is_detached_and_does_not_install_or_wait(self):
        self.fake_python('win32')
        pythonw = self.folder / 'Scripts/pythonw.exe'
        pythonw.touch()
        launcher = self.root / 'tools/windows_app.py'
        launcher.parent.mkdir()
        launcher.touch()
        with patch.object(environment, 'require_runtime'), patch.object(environment.sys, 'platform', 'win32'), \
             patch.dict(os.environ, {'TENSILE_ENV_DIR': str(self.folder)}), \
             patch.object(environment, 'setup') as setup, patch.object(environment, 'verify') as verify, \
             patch.object(environment.subprocess, 'Popen') as spawn, redirect_stdout(io.StringIO()):
            self.assertEqual(environment.main(['desktop'], self.root), 0)
        setup.assert_not_called()
        verify.assert_not_called()  # The GUI's managed child does preflight.
        self.assertEqual(spawn.call_args.args[0], [str(pythonw), str(launcher), '--environment', str(self.folder)])
        self.assertEqual(spawn.call_args.kwargs['stdin'], subprocess.DEVNULL)
        self.assertEqual(spawn.call_args.kwargs['cwd'], self.root)
        spawn.return_value.wait.assert_not_called()

    def test_quick_check_does_not_import_numerical_ui_or_application_stack(self):
        result = subprocess.run([sys.executable, '-c', LIGHTWEIGHT_GUARD + environment.QUICK_CHECK,
                                 str(self.root), sys.prefix], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Dependencies and saved definitions OK', result.stdout)
        self.assertFalse((self.root / 'data').exists())
        self.assertFalse((self.root / 'output').exists())

    def test_dependency_failures_identify_package_and_offer_launcher_repair(self):
        for requirement, failure in (
                ('tensile-synthetic-missing-package>=1', 'Missing dependency: tensile-synthetic-missing-package'),
                ('packaging>=999999', 'does not satisfy packaging>=999999')):
            with self.subTest(requirement=requirement):
                (self.root / 'requirements.txt').write_text(requirement + '\n')
                result = subprocess.run([sys.executable, '-c', LIGHTWEIGHT_GUARD + environment.QUICK_CHECK,
                                         str(self.root), sys.prefix], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(failure, result.stderr)
                self.assertIn('Choose Repair dependencies in the launcher', result.stderr)
                self.assertNotIn('No package metadata was found', result.stderr)
        self.assertFalse((self.root / 'data').exists())
        self.assertFalse((self.root / 'output').exists())

    def populated_project(self):
        """Synthetic saved policies exercise validators absent from fresh defaults."""
        project = json.loads((self.root / 'tensile_workbench_defaults.json').read_text())
        snapshot = dict(source_sha256='a' * 64, reason='Synthetic test',
                        saved_at='2026-10-23T00:00:00+00:00', automatic_snapshot={})
        failure = dict(snapshot, row=2)
        fit = dict(snapshot, mode='range', strain_bounds=[0.1, 0.2])
        project['specimen_failure_overrides'] = {'Synthetic/a.csv': failure}
        project['specimen_fit_overrides'] = {'Synthetic/a.csv': fit}
        project['specimen_failure_history'] = [dict(specimen_id='Synthetic/a.csv', before=None, after=deepcopy(failure))]
        project['specimen_fit_history'] = [dict(specimen_id='Synthetic/a.csv', before=None, after=deepcopy(fit))]
        project['disabled_specimen_overrides'] = {
            'specimen_failure_overrides': {'Synthetic/b.csv': deepcopy(failure)},
            'specimen_fit_overrides': {'Synthetic/b.csv': deepcopy(fit)}}
        project['group_variables'] = {'gas': dict(name='Gas', unit='%', values={'Synthetic': 0})}
        graph = project['graphs'][0]
        graph['definition']['gauge_reconstruction'] = {'Synthetic': dict(enabled=True, target_gauge_mm=25)}
        graph['settings']['properties_by_group_variants'] = [dict(id='chart', name='Strength', settings={
            'properties_by_group_x_variable': 'gas', 'properties_by_group_ys_color': '#123456',
            'properties_by_group_ylim': [0, 1000]})]
        project['deleted_graphs'] = [dict(index=0, graph=deepcopy(graph))]
        return project

    def test_quick_check_validates_saved_policies_without_heavy_imports(self):
        path = self.root / 'tensile_workbench.project.json'
        path.write_text(json.dumps(self.populated_project()))
        before = path.read_bytes()
        result = subprocess.run([sys.executable, '-c', LIGHTWEIGHT_GUARD + environment.QUICK_CHECK,
                                 str(self.root), sys.prefix], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.root / 'data').exists())
        self.assertFalse((self.root / 'output').exists())

    def test_lightweight_validation_flags_invalid_policies_but_allows_recovery_ui(self):
        path = self.root / 'tensile_workbench.project.json'
        cases = [
            (('specimen_failure_overrides', 'Synthetic/a.csv', 'row'), 0, 'positive original'),
            (('disabled_specimen_overrides', 'specimen_failure_overrides', 'Synthetic/b.csv', 'source_sha256'), '', 'fingerprint'),
            (('specimen_failure_history', 0, 'after', 'reason'), '', 'short reason'),
            (('graphs', 0, 'definition', 'gauge_reconstruction', 'Synthetic', 'target_gauge_mm'), 0, 'positive target'),
            (('graphs', 0, 'settings', 'properties_by_group_variants', 0, 'settings', 'properties_by_group_ylim'), [2, 1], 'increase'),
            (('graphs', 0, 'settings', 'properties_by_group_variants', 0, 'settings', 'properties_by_group_ys_color'), '#badhex', 'hex colours'),
            (('group_variables', 'gas', 'values', 'Synthetic'), float('inf'), 'finite numbers'),
        ]
        for keys, value, message in cases:
            with self.subTest(keys=keys):
                project = self.populated_project()
                target = project
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                path.write_text(json.dumps(project))
                before = path.read_bytes()
                result = subprocess.run([sys.executable, '-c', LIGHTWEIGHT_GUARD + environment.QUICK_CHECK,
                                         str(self.root), sys.prefix], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Settings recovery needed', result.stdout)
                self.assertIn(message, result.stdout)
                self.assertNotIn('Preflight imported', result.stderr)
                self.assertEqual(path.read_bytes(), before)

    def test_full_check_still_exercises_calculation_imports(self):
        script = environment.CHECK + "\nassert 'numpy' in sys.modules and 'tensile.app.workbench' in sys.modules\n"
        result = subprocess.run([sys.executable, '-c', script, str(self.root), sys.prefix],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Dependencies, imports and saved definitions OK', result.stdout)
        self.assertFalse((self.root / 'data').exists())
        self.assertFalse((self.root / 'output').exists())

    def test_quick_check_allows_personal_recovery_but_rejects_bad_defaults_and_dependencies(self):
        project = self.root / 'tensile_workbench.project.json'
        project.write_text('{"schema_version": -1}')
        command = [sys.executable, '-c', environment.QUICK_CHECK, str(self.root), sys.prefix]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Settings recovery needed', result.stdout)
        self.assertIn('Unsupported workbench project schema', result.stdout)
        self.assertEqual(project.read_text(), '{"schema_version": -1}')
        defaults = self.root / 'tensile_workbench_defaults.json'
        before = defaults.read_bytes()
        defaults.write_text('{"schema_version": -1}')
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unsupported workbench project schema', result.stderr)
        defaults.write_bytes(before)
        (self.root / 'requirements.txt').write_text('numpy>=999\n')
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rerun the app installer', result.stderr)

    def test_preflight_reports_missing_and_cloud_only_files(self):
        environment.check_project_files(self.root)
        real_stat = Path.stat
        def cloud_stat(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if path == self.root / 'tensile_core.py':
                return SimpleNamespace(st_mode=info.st_mode, st_flags=0x40000000)
            return info
        with patch.object(Path, 'stat', cloud_stat), patch.object(stat, 'SF_DATALESS', 0x40000000, create=True):
            with self.assertRaisesRegex(RuntimeError, 'tensile_core.py.*online-only'):
                environment.check_project_files(self.root)
        (self.root / 'tensile_core.py').unlink()
        with self.assertRaisesRegex(RuntimeError, 'tensile_core.py.*missing'):
            environment.check_project_files(self.root)

    def test_preflight_requires_both_bundled_theme_assets(self):
        for name in ('web/static/tensile-theme.css', 'web/static/tensile-theme.js'):
            with self.subTest(asset=name):
                destination = self.root / name
                destination.unlink()
                try:
                    with self.assertRaises(RuntimeError) as error:
                        environment.check_project_files(self.root)
                    self.assertIn(name + ' (missing)', str(error.exception))
                finally:
                    shutil.copy2(ROOT / name, destination)
        environment.check_project_files(self.root)

    @unittest.skipUnless(sys.platform == 'darwin', 'Mac interpreter smoke test')
    def test_real_minimal_venv_runtime_without_installing_packages(self):
        # Tiny temporary venv without pip: no network or changes to user environment.
        venv.EnvBuilder(with_pip=False).create(self.folder)
        python = environment.python_in(self.folder, 'darwin')
        result = subprocess.run([str(python), '-c', environment.RUNTIME_CHECK, str(ROOT), str(self.folder)],
                                env=environment.child_environment(self.folder), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrapper_targets_and_mac_shell_syntax(self):
        for name, action in (('Install Tensile Workbench - Windows', 'install-app'), ('Launch Tensile Workbench - Windows', 'desktop')):
            self.assertIn('run_windows.bat" ' + action, (ROOT / (name + '.bat')).read_text())
        self.assertIn('run_macos.sh" install-app', (ROOT / 'Install Tensile Workbench - macOS.command').read_text())
        self.assertIn('run_macos.sh" desktop', (ROOT / 'Launch Tensile Workbench - macOS.command').read_text())
        for name in ('Setup_Tensile_Workbench.bat', 'Setup_Tensile_Workbench.command', 'Launch_Tensile_Workbench.bat'):
            self.assertFalse((ROOT / name).exists())
        self.assertEqual({path.name for path in ROOT.glob('*.bat')},
                         {'Install Tensile Workbench - Windows.bat', 'Launch Tensile Workbench - Windows.bat'})
        self.assertEqual({path.name for path in ROOT.glob('*.command')},
                         {'Install Tensile Workbench - macOS.command', 'Launch Tensile Workbench - macOS.command'})
        if sys.platform == 'darwin':
            for name in ('Install Tensile Workbench - macOS.command', 'Launch Tensile Workbench - macOS.command', 'tools/run_macos.sh'):
                subprocess.run(['/bin/zsh', '-n', str(ROOT / name)], check=True)

    @unittest.skipUnless(sys.platform == 'darwin', 'Mac wrapper smoke test')
    def test_mac_double_click_wrappers_preserve_spaces_and_failure_codes(self):
        tools = self.root / 'tools'
        tools.mkdir()
        (tools / 'run_macos.sh').write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 7\n')
        for name, action, desktop in (('Install Tensile Workbench - macOS.command', 'install-app', ''),
                                      ('Launch Tensile Workbench - macOS.command', 'desktop', ''),
                                      ('Launch Tensile Workbench - macOS.command', 'launch', '1')):
            shutil.copy2(ROOT / name, self.root / name)
            env = dict(os.environ, TENSILE_DESKTOP_APP=desktop)
            result = subprocess.run(['/bin/zsh', str(self.root / name)], cwd=self.base,
                                    env=env, input='\n', capture_output=True, text=True)
            self.assertEqual(result.returncode, 7, result.stderr)
            self.assertEqual(result.stdout.strip(), action)

    def test_retire_only_stock_legacy_wrappers_with_backup(self):
        import workbench_updates
        stock = b'@echo off\r\nsetlocal EnableExtensions DisableDelayedExpansion\r\ncall "%~dp0tools\\run_windows.bat" setup\r\nexit /b %ERRORLEVEL%\r\n'
        (self.root / 'Setup_Tensile_Workbench.bat').write_bytes(stock)
        custom = self.root / 'Launch_Tensile_Workbench.bat'
        custom.write_bytes(b'custom launch instructions')
        with patch.object(workbench_updates, 'update_directory', return_value=self.base / 'update-storage'), redirect_stdout(io.StringIO()):
            environment.retire_legacy_entrypoints(self.root)
        self.assertFalse((self.root / 'Setup_Tensile_Workbench.bat').exists())
        self.assertEqual(custom.read_bytes(), b'custom launch instructions')
        backups = list((self.base / 'update-storage/legacy-launchers').iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), stock)

    def test_platform_rename_cleans_up_stock_wrappers_but_keeps_custom_files(self):
        import workbench_updates
        renamed = {
            'Install_Tensile_Workbench_App.bat': 'Install Tensile Workbench - Windows.bat',
            'Launch_Tensile_Workbench_App.bat': 'Launch Tensile Workbench - Windows.bat',
            'Install_Tensile_Workbench_App.command': 'Install Tensile Workbench - macOS.command',
            'Launch_Tensile_Workbench.command': 'Launch Tensile Workbench - macOS.command',
        }
        for old, new in renamed.items():
            shutil.copy2(ROOT / new, self.root / new)
            shutil.copy2(ROOT / new, self.root / old)
        custom = self.root / 'Launch_Tensile_Workbench_App.bat'
        custom.write_text('custom launcher, keep this')
        link = self.root / 'Install_Tensile_Workbench_App.command'
        link.unlink()
        link.symlink_to(self.root / renamed[link.name])
        with patch.object(workbench_updates, 'update_directory', return_value=self.base / 'update-storage'), redirect_stdout(io.StringIO()):
            environment.retire_legacy_entrypoints(self.root)
        self.assertEqual(custom.read_text(), 'custom launcher, keep this')
        self.assertTrue(link.is_symlink())
        self.assertFalse((self.root / 'Install_Tensile_Workbench_App.bat').exists())
        self.assertFalse((self.root / 'Launch_Tensile_Workbench.command').exists())
        backups = list((self.base / 'update-storage/legacy-launchers').iterdir())
        self.assertEqual(len(backups), 2)
        self.assertTrue(all((self.root / name).is_file() for name in renamed.values()))

    def test_runtime_rejects_wrong_python_and_free_threaded_build(self):
        for version, disabled in (((3, 12), False), ((3, 13), False), ((3, 15), False), ((3, 14), True)):
            with patch.object(environment.sys, 'platform', 'darwin'), \
                 patch.object(environment.sys, 'version_info', version), \
                 patch.object(environment.platform, 'machine', return_value='arm64'), \
                 patch.object(environment.sysconfig, 'get_config_var', return_value=disabled):
                with self.assertRaisesRegex(RuntimeError, 'Python 3.14'):
                    environment.require_runtime()

    def test_runtime_accepts_standard_python_314_on_supported_platforms(self):
        for system, machine in (('win32', 'AMD64'), ('darwin', 'arm64'), ('darwin', 'x86_64')):
            with patch.object(environment.sys, 'platform', system), \
                 patch.object(environment.sys, 'version_info', (3, 14, 7)), \
                 patch.object(environment.platform, 'machine', return_value=machine), \
                 patch.object(environment.struct, 'calcsize', return_value=8), \
                 patch.object(environment.sysconfig, 'get_config_var', return_value=False):
                environment.require_runtime()


if __name__ == '__main__':
    unittest.main()
