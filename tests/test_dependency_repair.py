"""Exercise repair transactions with synthetic code and mocked package installs."""
import json
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

import workbench_environment as environment
import workbench_updates as updates
if __package__:
    from .test_updates import UpdateFixture, archive
else:
    from test_updates import UpdateFixture, archive


class DependencyRepairTests(UpdateFixture):
    def prepare(self, **kwargs):
        with patch.object(updates, 'update_directory', return_value=self.base / 'repairs'), \
             patch.object(updates, 'run_logged', **kwargs) as run, \
             patch.object(updates, 'fetch_json', side_effect=AssertionError('No release lookup')), \
             patch.object(updates, 'download_release', side_effect=AssertionError('No release download')), \
             patch.object(updates, 'git', side_effect=AssertionError('No Git needed')):
            plan = updates.prepare_repair(self.root, self.folder)
        return plan, run

    def test_same_version_repairs_fresh_environment_without_changing_code_or_data(self):
        self.folder.mkdir()
        sentinel = self.folder / 'old-environment'
        sentinel.write_bytes(b'keep unchanged')
        updates.write_json(self.root / updates.POINTER, {'schema_version': 1, 'environment': str(self.folder)})
        (self.root / 'app.py').write_bytes(b'local code edits retained')
        (self.root / 'tensile_workbench.project.json').write_bytes(b'personal definitions')
        (self.root / 'data').mkdir()
        (self.root / 'data/synthetic.csv').write_bytes(b'synthetic retained data')
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        plan, run = self.prepare()
        candidate = Path(plan['environment'])
        self.assertNotEqual(candidate, self.folder)
        self.assertFalse(candidate.is_relative_to(self.root))
        self.assertEqual(len(run.call_args_list), 5)
        create, install, consistency, check, kernel = [call.args for call in run.call_args_list]
        self.assertEqual(create[0], [sys.executable, '-m', 'venv', candidate])
        self.assertEqual(install[0][-2:], ['-r', Path(plan['directory']) / 'requirements.txt'])
        self.assertEqual(Path(install[0][-1]).read_bytes(), before[Path('requirements.txt')])
        self.assertIn('--only-binary=:all:', install[0])
        self.assertEqual(consistency[0][1:], ['-m', 'pip', 'check'])
        self.assertEqual(check[0], [environment.python_in(candidate, sys.platform), '-c',
                                    environment.CHECK, self.root, candidate])
        self.assertEqual(kernel[0], [environment.python_in(candidate, sys.platform), '-m',
                                     'ipykernel', 'install', '--sys-prefix', '--name', 'python3',
                                     '--display-name', 'Tensile Workbench'])
        for call in run.call_args_list:
            self.assertEqual(call.args[2]['TENSILE_ENV_DIR'], str(candidate))
        self.assertEqual(json.loads((self.root / updates.POINTER).read_bytes())['environment'], str(self.folder))
        updates.apply_update(plan)
        self.assertEqual(environment.environment_folder(self.root, environ={}), candidate)
        self.assertEqual(plan['state'], 'complete')
        self.assertEqual(set(plan['backup']), {updates.POINTER})
        for name, raw in before.items():
            if str(name) != updates.POINTER:
                self.assertEqual((self.root / name).read_bytes(), raw)
        self.assertEqual(sentinel.read_bytes(), b'keep unchanged')
        updates.rollback_update(plan)
        self.assertEqual((self.root / updates.POINTER).read_bytes(), before[Path(updates.POINTER)])
        self.assertFalse((self.root / updates.LOCK).exists())

    def test_repair_does_not_require_release_inventory_or_clean_git_checkout(self):
        (self.root / updates.MANIFEST).unlink()
        (self.root / '.git').write_text('synthetic linked checkout')
        (self.root / 'app.py').write_text('uncommitted synthetic edit')
        plan, _ = self.prepare()
        updates.apply_update(plan)
        self.assertFalse((self.root / updates.MANIFEST).exists())
        self.assertEqual((self.root / '.git').read_text(), 'synthetic linked checkout')
        self.assertEqual((self.root / 'app.py').read_text(), 'uncommitted synthetic edit')
        self.assertEqual(updates.installed_version(self.root), '1.0.0')

    def test_failed_creation_install_consistency_imports_or_kernel_keep_old_environment(self):
        updates.write_json(self.root / updates.POINTER, {'schema_version': 1, 'environment': str(self.folder)})
        pointer = (self.root / updates.POINTER).read_bytes()
        for step in range(5):
            with self.subTest(step=step):
                with self.assertRaisesRegex(updates.UpdateError, 'synthetic failure'):
                    self.prepare(side_effect=[None] * step + [updates.UpdateError('synthetic failure')])
                self.assertEqual((self.root / updates.POINTER).read_bytes(), pointer)
                self.assertFalse((self.root / updates.LOCK).exists())
                self.assertFalse(list((self.base / 'repairs').glob('*/transaction.json')))
                self.assertEqual(updates.installed_version(self.root), '1.0.0')

    def test_changed_requirements_during_preparation_reject_repair(self):
        def changed(command, directory, env):
            (self.root / 'requirements.txt').write_text('different>=2')
        with self.assertRaisesRegex(updates.UpdateError, 'Local code has changed'):
            self.prepare(side_effect=changed)
        self.assertFalse((self.root / updates.POINTER).exists())
        self.assertFalse(list((self.base / 'repairs').glob('*/transaction.json')))

    def test_changed_requirements_version_or_bootstrap_before_activation_reject_repair(self):
        for name in ('requirements.txt', 'VERSION', 'workbench_environment.py'):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                plan, _ = self.prepare()
                path.write_bytes(original + b'# changed during preparation\n')
                with self.assertRaisesRegex(updates.UpdateError, 'Local code has changed'):
                    updates.apply_update(plan)
                self.assertFalse((self.root / updates.POINTER).exists())
                self.assertFalse((self.root / updates.LOCK).exists())
                path.write_bytes(original)

    def test_activation_failure_restores_previous_pointer_and_launcher(self):
        updates.write_json(self.root / updates.POINTER, {'schema_version': 1, 'environment': str(self.folder)})
        plan, _ = self.prepare()
        restored = []
        with self.assertRaisesRegex(RuntimeError, 'launcher failed'):
            updates.apply_update(plan, activate=lambda p: (_ for _ in ()).throw(RuntimeError('launcher failed')),
                                 restore_launcher=lambda p: restored.append(p['previous_environment']))
        self.assertEqual(restored, [str(self.folder)])
        self.assertEqual(environment.environment_folder(self.root, environ={}), self.folder)
        self.assertEqual(plan['state'], 'rolled-back')
        self.assertFalse((self.root / updates.LOCK).exists())

    def test_recovery_removes_new_pointer_and_preserves_later_code_edits(self):
        plan, _ = self.prepare()
        updates.apply_update(plan)
        (self.root / 'app.py').write_bytes(b'later edits')
        updates.rollback_update(plan)
        self.assertFalse((self.root / updates.POINTER).exists())
        self.assertEqual((self.root / 'app.py').read_bytes(), b'later edits')

    def test_interrupted_update_blocks_repair(self):
        (self.root / updates.LOCK).write_text('{}')
        with self.assertRaisesRegex(updates.UpdateError, 'recovery'):
            self.prepare()
        self.assertFalse((self.base / 'repairs').exists())


class StaleUpdateEnvironmentTests(UpdateFixture):
    def test_matching_requirements_still_rebuild_missing_or_incompatible_packages(self):
        path = self.base / 'unchanged-requirements.zip'
        archive(path, self.incoming)
        self.folder.mkdir()
        sentinel = self.folder / 'keep-existing-environment'
        sentinel.write_bytes(b'old packages')
        for failure in (updates.UpdateError('Missing scipy'),
                        updates.UpdateError('scipy 1.0 does not satisfy scipy>=1.16.3,<2'),
                        FileNotFoundError('Environment Python is unavailable')):
            with self.subTest(failure=str(failure)), \
                 patch.object(updates, 'update_directory', return_value=self.base / 'prepared'), \
                 patch.object(updates, 'download_release', side_effect=lambda release, target: shutil.copyfile(path, target)), \
                 patch.object(updates, 'run_logged', side_effect=[failure, None, None]) as run:
                plan = updates.prepare_update(self.root, {'version': '1.1.0'}, self.folder)
            candidate = Path(plan['environment'])
            self.assertNotEqual(candidate, self.folder)
            self.assertEqual(plan['previous_environment'], str(self.folder))
            probe, setup, check = [call.args for call in run.call_args_list]
            self.assertEqual(probe[0], [environment.python_in(self.folder, sys.platform), '-c',
                                        environment.QUICK_CHECK, Path(plan['stage']), self.folder])
            self.assertEqual([setup[0][-1], check[0][-1]], ['setup', 'check'])
            self.assertEqual(setup[2]['TENSILE_ENV_DIR'], str(candidate))
            self.assertEqual(check[0][0], environment.python_in(candidate, sys.platform))
            self.assertEqual(sentinel.read_bytes(), b'old packages')
            self.assertEqual(updates.installed_version(self.root), '1.0.0')
            self.assertFalse((self.root / updates.POINTER).exists())

    def test_rebuilt_environment_still_requires_full_validation(self):
        path = self.base / 'unchanged-requirements.zip'
        archive(path, self.incoming)
        with patch.object(updates, 'update_directory', return_value=self.base / 'prepared'), \
             patch.object(updates, 'download_release', side_effect=lambda release, target: shutil.copyfile(path, target)), \
             patch.object(updates, 'run_logged', side_effect=[updates.UpdateError('Missing package'), None,
                                                           updates.UpdateError('Application import failed')]):
            with self.assertRaisesRegex(updates.UpdateError, 'Application import failed'):
                updates.prepare_update(self.root, {'version': '1.1.0'}, self.folder)
        self.assertEqual(updates.installed_version(self.root), '1.0.0')
        self.assertFalse((self.root / updates.POINTER).exists())
        self.assertFalse(list((self.base / 'prepared').glob('*/transaction.json')))
