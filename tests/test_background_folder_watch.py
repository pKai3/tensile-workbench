"""Folder refreshes cannot orphan live jobs or recalculate unaffected ready plots."""

import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

import test_background_workbench as fixture


class BackgroundFolderWatchTests(WidgetTestCase):
    def setUp(self):
        self.fixture = fixture.BackgroundWorkbenchTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.app = self.fixture.app

    def add_unselected_group(self):
        root = self.fixture.root / 'data'
        group = root / 'Unselected alloy'
        group.mkdir()
        (group / 'coupon.csv').write_bytes((root / 'Alloy A' / 'coupon_1.csv').read_bytes())

    def observe_change(self):
        # The metadata watcher deliberately requires two identical observations.
        self.app._poll_sources()
        self.app._poll_sources()

    def test_unselected_change_replaces_active_epoch_and_latest_results_finish(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app.title_inputs['representative'].value = 'Pending folder refresh'
            await case.turns()
            generation, epoch = app._live_context['generation'], app.session.data_generation
            self.add_unselected_group()
            self.observe_change()
            self.assertNotEqual(app.session.data_generation, epoch)
            self.assertGreater(app._live_context['generation'], generation)
            self.assertEqual(app._live_context['data_generation'], app.session.data_generation)
            self.assertEqual(app._live_context['signature'], app._current_signature())
            case.reply(0, marker='obsolete folder epoch')
            await case.finish(marker='current folder epoch')
            self.assertFalse(any(item.get('updating') for item in app.viewer.items))
            self.assertTrue(all(result['log'] == 'current folder epoch' for result in app._results))
            self.assertEqual(app._signature, app._current_signature())
            self.assertFalse(app.export_button.disabled)

        self.fixture.run_without_parent_calculation(scenario)

    def test_unselected_change_preserves_pending_manual_redraw(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app._paused = True
            app.title_inputs['representative'].value = 'Explicit update'
            app._paused = False
            self.assertTrue(app.save_current())
            app.update(save=False)
            await case.turns()
            generation = app._live_context['generation']
            self.add_unselected_group()
            self.observe_change()
            self.assertGreater(app._live_context['generation'], generation)
            case.reply(0, marker='obsolete explicit request')
            await case.finish(marker='current explicit request')
            self.assertFalse(any(item.get('updating') for item in app.viewer.items))
            self.assertFalse(app.export_button.disabled)

        self.fixture.run_without_parent_calculation(scenario)

    def test_unselected_change_keeps_ready_selected_results_without_recalculation(self):
        app = self.app
        results = tuple(map(id, app._results))
        epoch = app.session.data_generation
        self.add_unselected_group()
        with patch.object(app, 'update', side_effect=AssertionError('Ready plots recalculated')):
            self.observe_change()
        self.assertNotEqual(app.session.data_generation, epoch)
        self.assertEqual(tuple(map(id, app._results)), results)
        self.assertEqual(app._signature, app._current_signature())
        self.assertFalse(app.export_button.disabled)

    def test_selected_change_automatically_restarts_with_current_data(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app.title_inputs['representative'].value = 'Pending selected source'
            await case.turns()
            epoch = app.session.data_generation
            path = case.root / 'data' / 'Alloy A' / 'coupon_1.csv'
            path.write_bytes(path.read_bytes() + b'\n')
            self.observe_change()
            self.assertNotEqual(app.session.data_generation, epoch)
            self.assertEqual(app._live_context['data_generation'], app.session.data_generation)
            case.reply(0, marker='obsolete selected source')
            await case.finish(marker='current selected source')
            self.assertTrue(app._results)
            self.assertTrue(all(result['log'] == 'current selected source' for result in app._results))
            self.assertEqual(app._signature, app._current_signature())
            self.assertFalse(app.export_button.disabled)
            self.assertFalse(app._live_scheduler.busy)

        self.fixture.run_without_parent_calculation(scenario)

    def test_reload_failure_retires_active_request_and_clears_spinners(self):
        async def scenario():
            case, app = self.fixture, self.app
            case.attach()
            app.title_inputs['representative'].value = 'Pending failed reload'
            await case.turns()
            self.add_unselected_group()
            with patch.object(app.session, 'reload_data', side_effect=OSError('synthetic unavailable source')):
                self.observe_change()
            case.reply(0, marker='obsolete after failure')
            await case.turns()
            self.assertIsNone(app._live_context)
            self.assertFalse(any(item.get('updating') for item in app.viewer.items))
            self.assertTrue(app.export_button.disabled)
            self.assertIn('synthetic unavailable source', app.folder_status.value)

        self.fixture.run_without_parent_calculation(scenario)


if __name__ == '__main__':
    unittest.main()
