"""Notebook-loop integration using widgets and synthetic, controllable jobs."""
import asyncio
from concurrent.futures import Future
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from tests.widget_fixture import WidgetTestCase
from unittest.mock import patch

from pandas.testing import assert_frame_equal

from selection_fixture import make_fixture
from tensile.runtime.background import BackgroundPlots
from tensile.runtime.live_plots import LivePlotScheduler
from tensile.app.workbench import PreviewSession


class ControlledWorker:
    def __init__(self):
        self.calls = []
        self.closed = False

    def submit(self, **kwargs):
        if any(not future.done() for _, future in self.calls):
            raise AssertionError('Background jobs must remain serial')
        future = Future()
        future.set_running_or_notify_cancel()
        self.calls.append((kwargs, future))
        return future

    def close(self):
        self.closed = True


class BackgroundWorkbenchTests(WidgetTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='tensile-background-ui-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        make_fixture(self.root)
        # Construct and calculate the baseline before starting a notebook loop.
        # This also supplies real figure/table payloads for controlled delivery.
        self.output = io.StringIO()
        self.redirect = redirect_stdout(self.output)
        self.redirect.__enter__()
        self.addCleanup(self.redirect.__exit__, None, None, None)
        self.app = self.make_workbench(self.root)
        self.addCleanup(self.app.close)
        self.app._paused = True
        for family in ('representative', 'uts_vs_el'):
            self.app.family_boxes[family].value = True
        self.app.controls['show_both_versions'].value = False
        self.app.controls['show_individuals'].value = False
        self.app._paused = False
        self.assertTrue(self.app.save_current())
        self.app.update(save=False)
        self.baseline = {result['state']['family']: result for result in self.app._results}
        self.assertEqual(set(self.baseline), {'representative', 'uts_vs_el'})
        self.frames = deepcopy(self.app.tables.frames)

    async def turns(self):
        # call_later(0), Future notification and done each use separate turns.
        for _ in range(4):
            await asyncio.sleep(0)

    def attach(self):
        self.worker = ControlledWorker()
        self.app._live_scheduler = LivePlotScheduler(
            self.worker, loop=asyncio.get_running_loop(), debounce_seconds=0)

    def reply(self, call=-1, *, marker='current'):
        arguments, future = self.worker.calls[call]
        if arguments['kind'] == 'tables':
            state, spec = arguments['state'], arguments['spec']
            value = {'frames': deepcopy(self.frames),
                     'table_key': self.app.session.property_table_key(state, spec)}
        else:
            state = deepcopy(arguments['state'])
            value = {**self.baseline[state['family']], 'state': state, 'log': marker,
                     'fit_signature': self.app.session.fit_signature(),
                     'selection_signature': self.app.session.selection_signature()}
        future.set_result(value)

    async def finish(self, *, marker='current'):
        for _ in range(20):
            await self.turns()
            pending = [index for index, (_, future) in enumerate(self.worker.calls) if not future.done()]
            if pending:
                self.reply(pending[0], marker=marker)
            elif not self.app._live_scheduler.busy:
                await self.turns()
                return
        self.fail('Controlled background request did not finish')

    def run_without_parent_calculation(self, scenario):
        with patch.object(PreviewSession, 'render', side_effect=AssertionError('parent render')) as render, \
                patch.object(self.app, '_refresh_properties', side_effect=AssertionError('parent tables')) as tables:
            asyncio.run(scenario())
            render.assert_not_called()
            tables.assert_not_called()

    def test_settings_coalesce_while_controls_remain_available_and_latest_wins(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'First request'
            await self.turns()
            self.assertEqual(len(self.worker.calls), 1)
            self.assertTrue(self.app.export_button.disabled)
            self.assertFalse(self.app.update_button.disabled)
            self.assertFalse(self.app.family_boxes['representative'].disabled)
            self.assertFalse(self.app.title_inputs['representative'].disabled)
            self.assertTrue(any(item.get('updating') for item in self.app.viewer.items))
            first_generation = self.worker.calls[0][0]['generation']
            self.app.title_inputs['representative'].value = 'Latest request'
            self.reply(0, marker='obsolete result')
            await self.turns()
            self.assertNotEqual(self.worker.calls[-1][0]['generation'], first_generation)
            await self.finish(marker='latest result')
            self.assertTrue(all(result['log'] == 'latest result' for result in self.app._results))
            self.assertEqual(self.app._signature, self.app._current_signature())
            self.assertFalse(self.app.export_button.disabled)
            self.assertFalse(any(item.get('updating') for item in self.app.viewer.items))
        self.run_without_parent_calculation(scenario)

    def test_removal_during_active_job_cannot_resurrect_and_keeps_other_completion(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'New plot settings'
            await self.turns()
            self.assertEqual(self.worker.calls[0][0]['state']['family'], 'representative')
            generation = self.app._live_scheduler.generation
            self.app.family_boxes['representative'].value = False
            self.assertEqual(self.app._live_scheduler.generation, generation)
            self.assertEqual({item['family'] for item in self.app.viewer.items}, {'uts_vs_el'})
            self.reply(0, marker='removed result')
            await self.finish(marker='kept result')
            self.assertEqual({item['family'] for item in self.app.viewer.items}, {'uts_vs_el'})
            self.assertEqual([result['log'] for result in self.app._results], ['kept result'])
            self.assertTrue(all(result['state']['families'] == ['uts_vs_el'] for result in self.app._results))
            self.assertFalse(self.app.export_button.disabled)
            with patch.object(self.app.session, 'export', return_value=self.root / 'synthetic-export') as export:
                self.app._export()
                self.assertEqual(export.call_args.args[0][0]['state']['families'], ['uts_vs_el'])
        self.run_without_parent_calculation(scenario)

    def test_cancelling_updates_discards_running_result_and_marks_old_plot_stale(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'Pending change'
            await self.turns()
            self.app._cancel_background(mark_stale=True)
            self.assertIsNone(self.app._live_context)
            self.assertTrue(any(item.get('stale') for item in self.app.viewer.items))
            self.reply(marker='must not publish')
            await self.turns()
            self.assertFalse(self.app._live_scheduler.busy)
            self.assertTrue(self.app.export_button.disabled)
            self.assertFalse(any(item.get('updating') for item in self.app.viewer.items))
            self.assertFalse(any(item.get('result', {}).get('log') == 'must not publish'
                                 for item in self.app.viewer.items))
        self.run_without_parent_calculation(scenario)

    def test_clearing_gallery_cancels_pending_jobs_and_does_not_resurrect_cards(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'Pending clear'
            await self.turns()
            self.app.viewer.clear('Source changed')
            self.assertIsNone(self.app._live_context)
            self.reply(marker='must not publish')
            await self.turns()
            self.assertEqual(self.app.viewer.items, [])
            self.assertEqual(len(self.worker.calls), 1)
            self.assertFalse(self.app._live_scheduler.busy)
            self.assertTrue(self.app.export_button.disabled)
        self.run_without_parent_calculation(scenario)

    def test_failed_update_drops_old_result_but_other_plot_remains_exportable(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'Failed replacement'
            await self.turns()
            self.worker.calls[0][1].set_exception(ValueError('synthetic calculation failure'))
            await self.finish(marker='successful other plot')
            failed = next(item for item in self.app.viewer.items if item['family'] == 'representative')
            self.assertEqual(failed['error'], 'synthetic calculation failure')
            self.assertNotIn('result', failed)
            self.assertFalse(failed.get('updating'))
            self.assertEqual([result['state']['family'] for result in self.app._results], ['uts_vs_el'])
            self.assertIn('1 unavailable', self.app.status.value)
            self.assertFalse(self.app.export_button.disabled)
        self.run_without_parent_calculation(scenario)

    def test_table_frames_arrive_without_parent_recalculation(self):
        async def scenario():
            self.attach()
            self.app._table_view_signature = None
            self.app.title_inputs['representative'].value = 'Table and plot request'
            await self.turns()
            self.assertEqual(self.worker.calls[0][0]['kind'], 'tables')
            self.assertTrue(self.app.table_export_button.disabled)
            await self.finish()
            self.assertTrue(self.app.tables.frames)
            self.assertFalse(self.app.table_export_button.disabled)
            key = self.app.session.property_table_key(self.app.state(), self.app._current()['definition'])
            self.assertIn(key, self.app.session._property_frames)
            self.assertFalse(self.app.export_button.disabled)
        self.run_without_parent_calculation(scenario)

    def test_table_refresh_keeps_pending_automatic_plots(self):
        async def scenario():
            self.attach()
            self.app.title_inputs['representative'].value = 'Pending automatic plot'
            await self.turns()
            self.app._update_tables()
            self.reply(0, marker='replaced request')
            await self.finish(marker='current request')
            self.assertTrue(self.app._results)
            self.assertEqual(self.app._signature, self.app._current_signature())
            self.assertFalse(self.app.export_button.disabled)
            self.assertFalse(any(item.get('updating') for item in self.app.viewer.items))
        self.run_without_parent_calculation(scenario)

    def test_real_worker_delivers_current_figures_to_gallery_on_async_loop(self):
        async def scenario():
            worker = BackgroundPlots()
            self.app._live_scheduler = LivePlotScheduler(
                worker, loop=asyncio.get_running_loop(), debounce_seconds=0)
            self.app.title_inputs['representative'].value = 'Background round trip'
            deadline = asyncio.get_running_loop().time() + 40
            while self.app._live_scheduler.busy:
                if asyncio.get_running_loop().time() >= deadline:
                    self.fail('Real background worker did not finish in 40 seconds')
                await asyncio.sleep(.01)
            await self.turns()
            self.assertEqual(len(self.app._results), 2)
            self.assertFalse(any(item.get('error') or item.get('updating')
                                 for item in self.app.viewer.items))
            result = next(result for result in self.app._results
                          if result['state']['family'] == 'representative')
            self.assertIn('Background round trip', result['svg'].decode())
            self.assertEqual(self.app._signature, self.app._current_signature())
            self.assertFalse(self.app.export_button.disabled)
            worker.close()
            self.assertIsNone(worker.worker_pid)
        self.run_without_parent_calculation(scenario)

    def test_nickname_edit_during_table_job_keeps_current_presentation_without_recalculation(self):
        async def scenario():
            self.attach()
            self.app._table_view_signature = None
            self.app.session._property_frames.clear()
            self.app.title_inputs['representative'].value = 'Nickname while tables calculate'
            await self.turns()
            self.assertEqual(self.worker.calls[0][0]['kind'], 'tables')
            generation = self.app._live_scheduler.generation
            original_frames = self.app.tables.frames
            self.app._apply_group_appearance(self.app._current()['id'], {
                'Alloy A': {'nickname': {'before': None, 'after': 'Current nickname'}}})
            self.assertEqual(self.app._live_scheduler.generation, generation)
            self.assertIs(self.app.tables.frames, original_frames)
            self.assertEqual(self.app.tables.group_nicknames, {'Alloy A': 'Current nickname'})
            self.assertIn('Updating', self.app.tables.status.value)
            self.assertTrue(self.app.table_export_button.disabled)
            self.reply(0)
            await self.turns()
            self.assertEqual(self.app.tables.group_labels, {'Alloy A': 'Current nickname'})
            self.assertEqual(self.app.tables.group_nicknames, {'Alloy A': 'Current nickname'})
            self.assertEqual(self.app.group_picker.boxes['Alloy A'].description, 'Current nickname')
            state, spec = self.app.state(), self.app._current()['definition']
            expected = json.dumps([self.app.session.data_generation,
                self.app.session.property_table_key(state, spec), state.get('group_order', []),
                self.app.session.color_map(state, spec), {'Alloy A': 'Current nickname'},
                {'Alloy A': 'Current nickname'}, state['landmark_points']], sort_keys=True)
            self.assertEqual(self.app._table_view_signature, expected)
            self.assertFalse(self.app.table_export_button.disabled)
            await self.finish()
        with patch.object(PreviewSession, 'property_tables', side_effect=AssertionError('parent table calculation')):
            self.run_without_parent_calculation(scenario)

    def acknowledged_frames(self):
        """Prepare the real table produced by an acknowledgement before the loop."""
        sample = self.frames['tensile_samples'].iloc[0]
        project = deepcopy(self.app.store.data)
        project.setdefault('specimen_review_acknowledgements', {})[sample['Specimen ID']] = {
            'fingerprint': sample['Review fingerprint'], 'checks': sample['Checks'],
            'saved_at': '2026-01-01T00:00:00'}
        self.app.session.set_project(project)
        frames = self.app.session.property_tables(self.app.state(), self.app._current()['definition'])
        key = self.app.session.property_table_key(self.app.state(), self.app._current()['definition'])
        self.app.session.set_project(self.app.store.data)
        return project, frames, key

    def check_acknowledgement_race(self, *, fail_old_job=False, keep_cache=True):
        project, reviewed_frames, reviewed_key = self.acknowledged_frames()
        async def scenario():
            self.attach()
            self.app._table_view_signature = None
            self.app.title_inputs['representative'].value = 'Table pending before acknowledgement'
            await self.turns()
            self.assertEqual(self.worker.calls[0][0]['kind'], 'tables')
            original_key = self.app._live_context['table_key']
            original_generation = self.app._live_scheduler.generation
            signature = self.app._current_signature()
            # These are the saved project/cache effects of acknowledging checks.
            # Preparing frames above keeps this delivery test free of calculation.
            current_project = deepcopy(self.app.store.data)
            current_project['specimen_review_acknowledgements'] = project['specimen_review_acknowledgements']
            self.app.store.save(current_project)
            self.app.session.set_project(self.app.store.data)
            self.assertEqual(self.app._current_signature(), signature)
            if not keep_cache:
                self.app.session._property_frames.pop(reviewed_key)
            if fail_old_job:
                self.worker.calls[0][1].set_exception(ValueError('obsolete table failure'))
            else:
                self.worker.calls[0][1].set_result({'frames': deepcopy(self.frames), 'table_key': original_key})
            await self.turns()
            if keep_cache:
                self.assertEqual(self.app._live_scheduler.generation, original_generation)
                self.assertFalse(self.app.table_export_button.disabled)
                self.assertNotIn('obsolete table failure', self.app.tables.status.value)
                self.assertNotIn('Updating', self.app.tables.status.value)
            else:
                self.assertGreater(self.app._live_scheduler.generation, original_generation)
                self.assertEqual(self.worker.calls[-1][0]['kind'], 'tables')
                self.assertTrue(self.app.table_export_button.disabled)
                self.worker.calls[-1][1].set_result({'frames': reviewed_frames, 'table_key': reviewed_key})
                await self.turns()
            for name, frame in reviewed_frames.items():
                assert_frame_equal(self.app.tables.frames[name], frame)
            self.assertEqual(json.loads(self.app._table_view_signature)[1], reviewed_key)
            await self.finish()
        with patch.object(PreviewSession, 'property_tables', side_effect=AssertionError('parent table calculation')):
            self.run_without_parent_calculation(scenario)

    def test_old_table_cannot_overwrite_cached_review_acknowledgement(self):
        self.check_acknowledgement_race()

    def test_old_table_error_cannot_replace_current_review_status(self):
        self.check_acknowledgement_race(fail_old_job=True)

    def test_changed_table_key_restarts_background_job_when_current_frames_are_uncached(self):
        self.check_acknowledgement_race(keep_cache=False)


if __name__ == '__main__':
    unittest.main()
