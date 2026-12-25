"""The workspace must be displayed before initial specimen fits are computed."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from selection_fixture import make_fixture
from test_background_workbench import ControlledWorker
from tensile_workbench import PreviewSession, TensileWorkbench


class BackgroundStartupTests(unittest.TestCase):
    def test_initial_fits_never_run_in_ui_kernel_with_live_plots_on_or_off(self):
        for live in (False, True):
            with self.subTest(live=live), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                project = make_fixture(root)
                project['graphs'][0]['settings'].update(live_update=live, families=['representative'])
                (root / 'tensile_workbench.project.json').write_text(json.dumps(project))
                worker = ControlledWorker()

                async def scenario():
                    with patch('tensile_background.BackgroundPlots', return_value=worker), \
                         patch.object(PreviewSession, '_load', side_effect=AssertionError('UI loaded curves')):
                        app = TensileWorkbench(root)
                        try:
                            self.assertIsNotNone(app.ui)
                            self.assertFalse(app.tables.frames)
                            self.assertFalse(app.update_button.disabled)
                            self.assertFalse(app.graph.disabled)
                            self.assertIn('__tables__', app._live_scheduler.pending_keys)
                            self.assertEqual(bool(app.viewer.items), live)
                            await asyncio.sleep(.2)
                            self.assertEqual(len(worker.calls), 1)
                            self.assertEqual(worker.calls[0][0]['kind'], 'tables')
                            # The held calculation cannot prevent control edits.
                            app.name.value = 'Edited while initial tables load'
                            self.assertEqual(app.name.value, 'Edited while initial tables load')
                            # Reloading definitions uses the same nonblocking
                            # path, including when auto-update is paused.
                            app.reload_definitions()
                            self.assertFalse(app.graph.disabled)
                            self.assertIn('__tables__', app._live_scheduler.pending_keys)
                            self.assertEqual(app.session._records, {})
                        finally:
                            app.close()
                with redirect_stdout(io.StringIO()):
                    asyncio.run(scenario())
                self.assertTrue(worker.closed)

    def test_real_initial_tables_deliver_reusable_fits_without_rendering_plots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_fixture(root)

            async def scenario():
                app = TensileWorkbench(root)
                try:
                    # Constructor returned before fitting; synthetic records are
                    # loaded only by the spawned worker and returned with frames.
                    self.assertEqual(app.session._records, {})
                    deadline = asyncio.get_running_loop().time() + 40
                    while app._live_scheduler.busy:
                        self.assertLess(asyncio.get_running_loop().time(), deadline)
                        await asyncio.sleep(.01)
                    self.assertTrue(app.tables.frames)
                    self.assertEqual(app.viewer.items, [])
                    self.assertIn('tables ready', app.status.value)
                    self.assertFalse(app.table_export_button.disabled)
                    rows = app.session._records['Alloy A']
                    self.assertEqual(len(rows), 3)
                    self.assertTrue(all('_shared_stress_fit' in row for row in rows))
                    with patch.object(app.session.engine, 'load_and_prepare_curve',
                                      side_effect=AssertionError('Reloaded completed curves')), \
                         patch('tensile_properties.fit_uts', side_effect=AssertionError('Repeated fit')):
                        reviewed = app.session.uts_review_records('Alloy A')
                        from tensile_properties import specimen_uts
                        for row in reviewed:
                            self.assertTrue(specimen_uts(row, include_curve=True)['engineering_fit']['available'])
                finally:
                    app.close()
            with redirect_stdout(io.StringIO()):
                asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
