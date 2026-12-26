"""Saved annotations, source visibility and cancellation cannot strand jobs."""
import asyncio
from copy import deepcopy
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import test_background_workbench as fixture


class BackgroundLifecycleTests(WidgetTestCase):
    def setUp(self):
        self.fixture = fixture.BackgroundWorkbenchTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.app = self.fixture.app

    def excluded_specimen(self):
        app = self.app
        ident = app.session._load('Alloy A')[0]['specimen_id']
        project = deepcopy(app.store.data)
        project.setdefault('specimen_exclusions', {})[ident] = 'Before'
        app.store.save(project)
        app.session.set_project(app.store.data)
        app.update(save=False)
        self.fixture.baseline = {result['state']['family']: result for result in app._results}
        self.fixture.frames = deepcopy(app.tables.frames)
        return ident

    def test_note_edit_replaces_active_request_and_rejects_old_completion(self):
        ident = self.excluded_specimen()
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app.title_inputs['representative'].value = 'Pending annotation edit'
            await case.turns()
            generation = app._live_context['generation']
            app._specimen_reason_changed(ident, 'After', 'global', 'exclude')
            self.assertGreater(app._live_context['generation'], generation)
            self.assertEqual(app._live_context['signature'], app._current_signature())
            case.reply(marker='obsolete note')
            await case.finish(marker='latest note')
            self.assertFalse(any(item.get('updating') for item in app.viewer.items))
            self.assertTrue(all(result['log'] == 'latest note' for result in app._results))
            self.assertEqual(app._signature, app._current_signature())
            self.assertFalse(app.export_button.disabled)
        self.fixture.run_without_parent_calculation(scenario)

    def test_note_edit_on_ready_plots_updates_provenance_without_recalculation(self):
        ident = self.excluded_specimen()
        results = tuple(map(id, self.app._results))
        with patch.object(self.app, 'update', side_effect=AssertionError('Ready plots recalculated')):
            self.app._specimen_reason_changed(ident, 'After', 'global', 'exclude')
        self.assertEqual(tuple(map(id, self.app._results)), results)
        self.assertEqual(self.app._signature, self.app._current_signature())
        self.assertTrue(all(result['selection_signature'] == self.app.session.selection_signature()
                            for result in self.app._results))

    def test_unselected_sample_visibility_replaces_active_data_generation(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app.title_inputs['representative'].value = 'Pending source visibility'
            await case.turns()
            generation = app._live_context['generation']
            epoch = app.session.data_generation
            groups = tuple(app.controls['groups'].value)
            app.sample_data_toggle.value = not app.sample_data_toggle.value
            self.assertEqual(tuple(app.controls['groups'].value), groups)
            self.assertNotEqual(app.session.data_generation, epoch)
            self.assertGreater(app._live_context['generation'], generation)
            self.assertEqual(app._live_context['data_generation'], app.session.data_generation)
            case.reply(marker='obsolete source generation')
            await case.finish(marker='latest source generation')
            self.assertFalse(any(item.get('updating') for item in app.viewer.items))
            self.assertTrue(all(result['log'] == 'latest source generation' for result in app._results))
            self.assertFalse(app.export_button.disabled)
        self.fixture.run_without_parent_calculation(scenario)

    def test_unselected_sample_visibility_keeps_ready_research_plots(self):
        results = tuple(map(id, self.app._results))
        groups = tuple(self.app.controls['groups'].value)
        with patch.object(self.app, 'update', side_effect=AssertionError('Ready plots recalculated')):
            self.app.sample_data_toggle.value = not self.app.sample_data_toggle.value
        self.assertEqual(tuple(self.app.controls['groups'].value), groups)
        self.assertEqual(tuple(map(id, self.app._results)), results)
        self.assertEqual(self.app._signature, self.app._current_signature())

    def test_cancelled_table_update_has_explicit_stale_status(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app._table_view_signature = None
            app.title_inputs['representative'].value = 'Pending table update'
            await case.turns()
            self.assertEqual(case.worker.calls[0][0]['kind'], 'tables')
            frames = app.tables.frames
            app._cancel_background(mark_stale=True)
            self.assertIn('Not up to date', app.tables.status.value)
            self.assertNotIn('Updating', app.tables.status.value)
            self.assertTrue(app.table_export_button.disabled)
            self.assertIs(app.tables.frames, frames)
            case.reply()
            await case.turns()
            self.assertIn('Not up to date', app.tables.status.value)
            self.assertFalse(app._live_scheduler.busy)
        self.fixture.run_without_parent_calculation(scenario)


if __name__ == '__main__':
    unittest.main()
