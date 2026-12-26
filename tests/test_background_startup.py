"""The workspace must be displayed before initial specimen fits are computed."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

from selection_fixture import make_fixture
from test_background_workbench import ControlledWorker
from tensile.app.workbench import PreviewSession


class BackgroundStartupTests(WidgetTestCase):
    def test_initial_plots_ignore_retired_pause_preference_and_never_fit_in_ui_kernel(self):
        for live in (False, True, None):
            with self.subTest(live=live), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                project = make_fixture(root)
                project['graphs'][0]['settings'].update(live_update=live, families=['representative'])
                if live is None:
                    project['graphs'][0]['settings'].pop('live_update')
                (root / 'tensile_workbench.project.json').write_text(json.dumps(project))
                worker = ControlledWorker()

                async def scenario():
                    with patch('tensile_background.BackgroundPlots', return_value=worker), \
                         patch.object(PreviewSession, '_load', side_effect=AssertionError('UI loaded curves')):
                        app = self.make_workbench(root)
                        try:
                            self.assertIsNotNone(app.ui)
                            self.assertFalse(app.tables.frames)
                            self.assertFalse(app.update_button.disabled)
                            self.assertFalse(app.graph.disabled)
                            self.assertIn('__tables__', app._live_scheduler.pending_keys)
                            self.assertTrue(app.viewer.items)
                            self.assertNotIn('live_update', app.controls)
                            self.assertEqual(app.update_button.description, 'Redraw plots')
                            self.assertIn('not required', app.update_button.tooltip)
                            await asyncio.sleep(.2)
                            self.assertEqual(len(worker.calls), 1)
                            self.assertEqual(worker.calls[0][0]['kind'], 'tables')
                            # The held calculation cannot prevent control edits.
                            app.name.value = 'Edited while initial tables load'
                            self.assertEqual(app.name.value, 'Edited while initial tables load')
                            # Reloading definitions uses the same nonblocking
                            # path, regardless of the retired saved pause preference.
                            app.reload_definitions()
                            self.assertFalse(app.graph.disabled)
                            self.assertIn('__tables__', app._live_scheduler.pending_keys)
                            self.assertEqual(app.session._records, {})
                        finally:
                            app.close()
                with redirect_stdout(io.StringIO()):
                    asyncio.run(scenario())
                self.assertTrue(worker.closed)

    def test_real_initial_plots_and_reusable_fits_arrive_without_a_manual_redraw(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = make_fixture(root)
            project['graphs'][0]['settings']['families'] = ['representative']
            (root / 'tensile_workbench.project.json').write_text(json.dumps(project))

            async def scenario():
                app = self.make_workbench(root)
                try:
                    # Constructor returned before fitting; synthetic records are
                    # loaded only by the spawned worker and returned with frames.
                    self.assertEqual(app.session._records, {})
                    deadline = asyncio.get_running_loop().time() + 40
                    while app._live_scheduler.busy:
                        self.assertLess(asyncio.get_running_loop().time(), deadline)
                        await asyncio.sleep(.01)
                    self.assertTrue(app.tables.frames)
                    await asyncio.sleep(.01)
                    self.assertEqual(len(app._results), 1)
                    self.assertEqual(app._signature, app._current_signature())
                    self.assertIn('1 plot ready', app.status.value)
                    self.assertFalse(app.export_button.disabled)
                    self.assertFalse(app.table_export_button.disabled)
                    rows = app.session._records['Alloy A']
                    self.assertEqual(len(rows), 3)
                    self.assertTrue(all('_shared_stress_fit' in row for row in rows))
                    with patch.object(app.session.engine, 'load_and_prepare_curve',
                                      side_effect=AssertionError('Reloaded completed curves')), \
                         patch('tensile_properties.fit_uts', side_effect=AssertionError('Repeated fit')):
                        reviewed = app.session.uts_review_records('Alloy A')
                        from tensile.analysis.properties import specimen_uts
                        for row in reviewed:
                            self.assertTrue(specimen_uts(row, include_curve=True)['engineering_fit']['available'])
                finally:
                    app.close()
            with redirect_stdout(io.StringIO()):
                asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
