"""Real spawned-process checks, using temporary synthetic specimens only."""
from concurrent.futures import CancelledError
from copy import deepcopy
from pathlib import Path
import os
import pickle
import multiprocessing
import tempfile
import threading
import unittest
from tests.widget_fixture import WidgetTestCase

import numpy as np
from pandas.testing import assert_frame_equal

from selection_fixture import make_fixture
from tensile.runtime.background import BackgroundPlots, SessionSnapshot, capture_session
from tensile.app.workbench import PreviewSession


class BackgroundPlotTests(WidgetTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='tensile-background-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = make_fixture(self.root)
        self.session = PreviewSession(self.root, self.project)
        self.project = deepcopy(self.session.project)
        self.worker = BackgroundPlots()
        self.addCleanup(self.worker.close)

    def state(self, family='landmark'):
        return {**self.session.defaults(), 'family': family, 'families': [family]}

    def test_real_process_roundtrip_preserves_figures_tables_and_inputs(self):
        snapshot = capture_session(self.session)
        self.assertIsInstance(snapshot, SessionSnapshot)
        self.assertEqual(self.session._records, {})
        self.assertNotIn('engine', pickle.loads(snapshot.payload))
        project = deepcopy(self.project)
        state = self.state()
        submitted = deepcopy(state)
        future = self.worker.submit(snapshot, project, state, 'data-1', generation=4, job_key='landmark')
        project['display_names']['Alloy A'] = 'Changed after submit'
        state['groups'] = []
        result = future.result(timeout=40)
        self.assertNotEqual(self.worker.worker_pid, os.getpid())
        self.assertEqual((future.generation, future.job_key), (4, 'landmark'))
        self.assertEqual(result['state']['groups'], ['Alloy A'])
        self.assertEqual(result['n_samples'], 3)
        self.assertTrue(result['svg'].startswith(b'<?xml'))
        expected = self.session.render(submitted)
        self.assertEqual(len(result['figure'].axes), len(expected['figure'].axes))
        for actual, reference in zip(result['figure'].axes[0].lines, expected['figure'].axes[0].lines):
            np.testing.assert_allclose(np.asarray(actual.get_xdata(), dtype=float),
                                       np.asarray(reference.get_xdata(), dtype=float))
            np.testing.assert_allclose(np.asarray(actual.get_ydata(), dtype=float),
                                       np.asarray(reference.get_ydata(), dtype=float))
        self.assertNotIn('Changed after submit', result['log'])
        self.assertEqual(result['fit_signature'], expected['fit_signature'])
        tables = self.worker.submit(snapshot, self.project, submitted, 'data-1', kind='tables').result(timeout=20)
        spec = self.session.graphs[0]
        self.assertEqual(tables['table_key'], self.session.property_table_key(submitted, spec))
        reference = self.session.property_tables(submitted, spec)
        for name, frame in tables['frames'].items():
            assert_frame_equal(frame, reference[name])

    def test_complex_considere_and_bar_figure_attributes_survive_transport(self):
        snapshot = capture_session(self.session)
        for family in ('work_hardening', 'work_hardening_considere',
                       'properties_by_specimen', 'uts_vs_el'):
            with self.subTest(family=family):
                state = self.state(family)
                project = deepcopy(self.project)
                state['considere_region'] = 'side_by_side'
                state['properties_by_group_x_variable'] = '__location__'
                if family == 'properties_by_specimen':
                    state['properties_by_group_x_variable'] = next(
                        key for key, value in self.session.project['specimen_variables'].items()
                        if value['name'] == 'Location')
                    project['specimen_variables'][state['properties_by_group_x_variable']]['values'] = {
                        self.session.source_id('Alloy A', path): index
                        for index, path in enumerate(self.session.files['Alloy A'], 1)}
                result = self.worker.submit(snapshot, project, state, 'complex').result(timeout=40)
                figure = result['figure']
                if family == 'work_hardening_considere':
                    self.assertTrue(figure._considere_side_by_side)
                    self.assertIn('Alloy A', figure._considere_data)
                    self.assertEqual(len(figure.axes), 2)
                elif family == 'properties_by_specimen':
                    self.assertTrue(any(axis.containers for axis in figure.axes))
                elif family == 'work_hardening':
                    self.assertTrue(figure._export_wh)
                else:
                    self.assertIn('preview_warning', result)
                # Existing lazy Plotly conversion still accepts the returned artists.
                from tensile.plotting.plotly import figure_to_plotly
                converted = figure_to_plotly(figure)
                self.assertTrue(len(converted.data))

    def test_cached_records_are_preserved_and_generation_replacement_is_explicit(self):
        snapshot = capture_session(self.session)
        state = self.state('representative')
        first = self.worker.submit(snapshot, self.project, state, 'old').result(timeout=40)
        self.assertEqual(self.session._records, {})
        for path in self.session.files['Alloy A']:
            path.unlink()
        changed = deepcopy(self.project)
        changed['graphs'][0]['definition']['workbench_titles'] = {'representative': 'New title'}
        second = self.worker.submit(snapshot, changed, state, 'old').result(timeout=20)
        self.assertEqual(second['n_samples'], first['n_samples'])
        self.assertIn('New title', second['svg'].decode())
        # An unloaded parent's fresh generation cannot reuse the previous worker cache.
        future = self.worker.submit(capture_session(self.session), changed, state, 'new')
        with self.assertRaisesRegex(ValueError, 'No included usable specimens'):
            future.result(timeout=20)

    def test_preloaded_snapshot_works_without_sources_or_new_discovery(self):
        self.session.analysis_records(self.state(), self.session.graphs[0], include_excluded=True)
        snapshot = capture_session(self.session)
        for path in self.session.files['Alloy A']:
            path.unlink()
        # A new file created after capture must not enter the captured inventory.
        (self.root / 'data' / 'Alloy A' / 'unrelated.csv').write_text('not a tensile record')
        result = self.worker.submit(snapshot, self.project, self.state(), 'loaded').result(timeout=40)
        self.assertEqual(result['n_samples'], 3)

    def test_errors_do_not_break_worker_and_close_reaps_process(self):
        snapshot = capture_session(self.session)
        bad = self.state()
        bad['groups'] = []
        with self.assertRaises(ValueError):
            self.worker.submit(snapshot, self.project, bad, 'errors').result(timeout=40)
        self.worker.submit(snapshot, self.project, self.state(), 'errors').result(timeout=20)
        process = self.worker._process
        pid = process.pid
        self.assertTrue(process.is_alive())
        self.worker.close()
        self.assertTrue(self.worker.closed)
        self.assertIsNone(self.worker.worker_pid)
        self.assertFalse(self.worker._thread.is_alive())
        self.assertNotIn(pid, {child.pid for child in multiprocessing.active_children()})
        if os.name != 'nt':
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        with self.assertRaises(RuntimeError):
            self.worker.submit(snapshot, self.project, self.state(), 'errors')

    def test_queue_cancellation_and_close_complete_pending_futures(self):
        snapshot = capture_session(self.session)
        # Hold process startup so cancellation deterministically hits the parent queue.
        entered, release = threading.Event(), threading.Event()
        original = self.worker._start_process
        def waiting():
            entered.set()
            release.wait(5)
            return original()
        self.worker._start_process = waiting
        active = self.worker.submit(snapshot, self.project, self.state(), 'cancel')
        self.assertTrue(entered.wait(5))
        pending = self.worker.submit(snapshot, self.project, self.state(), 'cancel')
        self.assertEqual(self.worker.cancel_queued(), 1)
        self.assertTrue(pending.cancelled())
        release.set()
        self.worker.close()
        with self.assertRaises(CancelledError):
            active.result(timeout=5)
        self.assertFalse(self.worker._thread.is_alive())


if __name__ == '__main__':
    unittest.main()
