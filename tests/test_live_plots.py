"""Deterministic scheduler checks without processes, plots, files or sleeps."""

from concurrent.futures import Future
import heapq
import threading
import unittest
from tests.widget_fixture import WidgetTestCase

from tensile.runtime.live_plots import LivePlotScheduler


class Handle:
    def __init__(self, callback, args):
        self.callback, self.args = callback, args
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class FakeLoop:
    def __init__(self):
        self.now, self.sequence = 0., 0
        self.queue = []
        self.exceptions = []
        self.threadsafe_threads = []
        self.closed = False

    def call_later(self, delay, callback, *args):
        self.sequence += 1
        handle = Handle(callback, args)
        heapq.heappush(self.queue, (self.now + delay, self.sequence, handle))
        return handle

    def call_soon(self, callback, *args):
        return self.call_later(0, callback, *args)

    def call_soon_threadsafe(self, callback, *args):
        self.threadsafe_threads.append(threading.get_ident())
        if self.closed:
            raise RuntimeError('Event loop is closed')
        return self.call_soon(callback, *args)

    def call_exception_handler(self, context):
        self.exceptions.append(context)

    def is_closed(self):
        return self.closed

    def run_one(self):
        while self.queue and self.queue[0][0] <= self.now:
            _, _, handle = heapq.heappop(self.queue)
            if not handle.cancelled:
                handle.callback(*handle.args)
                return True
        return False

    def advance(self, delay=0):
        target = self.now + delay
        while self.queue and self.queue[0][0] <= target:
            self.now = self.queue[0][0]
            self.run_one()
        self.now = target


class FakeWorker:
    def __init__(self):
        self.calls = []
        self.close_count = 0
        self.submit_error = None
        self.start_running = True

    def submit(self, **kwargs):
        if self.submit_error is not None:
            error, self.submit_error = self.submit_error, None
            raise error
        if any(not future.done() for _, future in self.calls):
            raise AssertionError('More than one job submitted concurrently')
        future = Future()
        if self.start_running:
            future.set_running_or_notify_cancel()
        self.calls.append((kwargs, future))
        return future

    def close(self):
        self.close_count += 1


def job(key, value=1, **extra):
    return {'key': key, 'state': {'value': value}, 'kind': 'plot', **extra}


class LivePlotTests(WidgetTestCase):
    def setUp(self):
        self.loop, self.worker = FakeLoop(), FakeWorker()
        self.scheduler = LivePlotScheduler(self.worker, loop=self.loop, debounce_seconds=.2)
        self.results, self.done = [], []
        self.context = {'snapshot': b'captured', 'project': {'label': 'before'}, 'data_generation': 7}
        self.addCleanup(self.scheduler.close)

    def request(self, jobs, **kwargs):
        return self.scheduler.request(self.context, jobs,
                                      kwargs.get('on_result', lambda *args: self.results.append(args)),
                                      kwargs.get('on_done', lambda *args: self.done.append(args)))

    def finish(self, value='figure', index=-1):
        self.worker.calls[index][1].set_result(value)
        self.loop.advance()

    def test_debounce_coalesces_full_requests_and_copies_input_state(self):
        first = self.request([job('old')])
        self.loop.advance(.1)
        latest_jobs = [job('latest', 2, label='kept metadata')]
        latest = self.request(latest_jobs)
        self.context['project']['label'] = 'after'
        latest_jobs[0]['state']['value'] = 99
        self.loop.advance(.19)
        self.assertEqual(self.worker.calls, [])
        self.assertFalse(self.scheduler.is_current(first))
        self.assertEqual(self.scheduler.pending_keys, ('latest',))
        self.loop.advance(.011)
        submitted = self.worker.calls[0][0]
        self.assertEqual(submitted['state'], {'value': 2})
        self.assertEqual(submitted['project'], {'label': 'before'})
        self.assertEqual(submitted['generation'], latest)
        self.assertEqual(submitted['job_key'], 'latest')
        self.finish()
        self.assertEqual(self.results[0][1]['label'], 'kept metadata')
        self.assertEqual(self.done, [(latest, {})])
        self.assertFalse(self.scheduler.busy)

    def test_serial_jobs_and_worker_completion_callbacks_run_on_owner_loop(self):
        owner = threading.get_ident()
        callback_threads = []
        generation = self.request([job('a'), job('b', kind='tables', spec={'family': 'all'})],
                                  on_result=lambda *args: callback_threads.append(threading.get_ident()))
        self.loop.advance(.2)
        thread = threading.Thread(target=self.worker.calls[0][1].set_result, args=('a-result',))
        thread.start()
        thread.join()
        self.assertEqual(callback_threads, [])
        self.assertEqual(len(self.worker.calls), 1)
        self.loop.advance()
        self.assertEqual(callback_threads, [owner])
        self.assertNotEqual(self.loop.threadsafe_threads[0], owner)
        self.assertEqual(len(self.worker.calls), 2)
        self.assertEqual(self.worker.calls[1][0]['kind'], 'tables')
        self.assertEqual(self.worker.calls[1][0]['spec'], {'family': 'all'})
        self.assertEqual(self.done, [])
        self.finish('b-result')
        self.assertEqual(callback_threads, [owner, owner])
        self.assertEqual(self.done, [(generation, {})])

    def test_running_old_request_finishes_silently_and_only_latest_queue_runs(self):
        old = self.request([job('old-running'), job('old-waiting')])
        self.loop.advance(.2)
        self.request([job('intermediate')])
        latest = self.request([job('new', 3)])
        self.finish('obsolete')
        self.assertEqual(self.results, [])
        self.assertEqual(self.done, [])
        self.assertEqual(len(self.worker.calls), 1)
        self.loop.advance(.2)
        self.assertEqual([call['job_key'] for call, _ in self.worker.calls], ['old-running', 'new'])
        self.finish('latest')
        self.assertEqual([item[0] for item in self.results], [latest])
        self.assertEqual(self.done, [(latest, {})])
        self.assertFalse(self.scheduler.is_current(old))

    def test_debounce_expiring_during_old_job_still_preserves_one_in_flight(self):
        self.request([job('old')])
        self.loop.advance(.2)
        self.request([job('new')])
        self.loop.advance(.2)
        self.assertEqual(len(self.worker.calls), 1)
        self.finish('old')
        self.assertEqual(len(self.worker.calls), 2)
        self.assertEqual(self.results, [])
        self.finish('new')
        self.assertEqual(self.results[0][2], 'new')

    def test_remove_queued_and_running_keys_preserves_remaining_generation(self):
        generation = self.request([job('running'), job('removed'), job('kept')])
        self.loop.advance(.2)
        self.assertTrue(self.scheduler.remove('removed'))
        self.assertTrue(self.scheduler.remove('running'))
        self.assertEqual(self.scheduler.generation, generation)
        self.assertEqual(self.scheduler.pending_keys, ('kept',))
        self.finish('must not resurrect')
        self.assertEqual(self.results, [])
        self.assertEqual(self.worker.calls[1][0]['job_key'], 'kept')
        self.finish('kept-result')
        self.assertEqual([item[1]['key'] for item in self.results], ['kept'])
        self.assertEqual(self.done, [(generation, {})])
        self.assertFalse(self.scheduler.remove('missing'))

    def test_remove_all_finishes_once_without_waiting_for_obsolete_running_job(self):
        generation = self.request([job('a')])
        self.loop.advance(.2)
        self.scheduler.remove('a')
        self.assertFalse(self.scheduler.busy)
        self.assertEqual(self.done, [])
        self.loop.advance()
        self.assertEqual(self.done, [(generation, {})])
        self.finish('removed')
        self.assertEqual(self.done, [(generation, {})])
        self.assertEqual(self.results, [])

    def test_remove_during_debounce_never_submits_and_can_readd_same_key(self):
        first = self.request([job('same', 1)])
        self.scheduler.remove('same')
        self.loop.advance()
        self.assertEqual(self.done, [(first, {})])
        second = self.request([job('same', 2)])
        self.loop.advance(.3)
        self.assertEqual(len(self.worker.calls), 1)
        self.finish()
        self.assertEqual(self.results[0][0], second)
        self.assertEqual(self.results[0][1]['state']['value'], 2)

    def test_cancel_invalidates_export_guard_and_discards_in_flight_error(self):
        generation = self.request([job('a'), job('b')])
        self.loop.advance(.2)
        self.scheduler.cancel()
        self.assertFalse(self.scheduler.is_current(generation))
        self.assertFalse(self.scheduler.busy)
        self.worker.calls[0][1].set_exception(ValueError('stale error'))
        self.loop.advance()
        self.assertEqual(self.results, [])
        self.assertEqual(self.done, [])
        self.assertEqual(len(self.worker.calls), 1)

    def test_render_and_submit_errors_are_reported_and_remaining_jobs_continue(self):
        submit_error = ValueError('submission failed')
        render_error = RuntimeError('render failed')
        self.worker.submit_error = submit_error
        generation = self.request([job('submit'), job('render'), job('success')])
        self.loop.advance(.2)
        self.assertIs(self.results[0][3], submit_error)
        self.worker.calls[0][1].set_exception(render_error)
        self.loop.advance()
        self.assertIs(self.results[1][3], render_error)
        self.finish('ok')
        self.assertEqual(self.done, [(generation, {'submit': submit_error, 'render': render_error})])
        self.assertEqual(self.results[-1][2:], ('ok', None))

    def test_empty_request_done_is_deferred_and_obsolete_done_cannot_enable_export(self):
        first = self.request([])
        self.assertEqual(self.done, [])
        self.loop.run_one()  # Ready callback queues completion.
        latest = self.request([job('new')])
        self.loop.advance()
        self.assertFalse(self.scheduler.is_current(first))
        self.assertEqual(self.done, [])
        self.loop.advance(.2)
        self.finish()
        self.assertEqual(self.done, [(latest, {})])

    def test_queued_completion_is_checked_on_loop_after_new_settings_arrive(self):
        self.request([job('same', 1)])
        self.loop.advance(.2)
        self.worker.calls[0][1].set_result('old-result')
        latest = self.request([job('same', 2)])
        self.loop.advance()
        self.assertEqual(self.results, [])
        self.loop.advance(.2)
        self.finish('new-result')
        self.assertEqual(self.results[0][0], latest)
        self.assertEqual(self.results[0][2], 'new-result')

    def test_new_request_from_result_callback_does_not_complete_wrong_generation(self):
        generations = []

        def result(*args):
            self.results.append(args)
            generations.append(self.request([job('replacement')]))

        first = self.request([job('first'), job('old-queued')], on_result=result)
        self.loop.advance(.2)
        self.finish('first-result')
        self.assertEqual(self.done, [])
        self.assertFalse(self.scheduler.is_current(first))
        self.loop.advance(.2)
        self.finish('replacement-result')
        self.assertEqual(self.done, [(generations[0], {})])
        self.assertEqual([call['job_key'] for call, _ in self.worker.calls], ['first', 'replacement'])

    def test_callback_failure_is_visible_and_does_not_leave_scheduler_busy(self):
        error = ValueError('view callback failed')

        def broken(*args):
            raise error

        generation = self.request([job('a')], on_result=broken)
        self.loop.advance(.2)
        self.finish()
        self.assertIs(self.loop.exceptions[0]['exception'], error)
        self.assertEqual(self.done, [(generation, {'a': error})])
        self.assertFalse(self.scheduler.busy)

    def test_duplicate_key_rejection_leaves_existing_request_untouched(self):
        generation = self.request([job('kept')])
        with self.assertRaisesRegex(ValueError, 'unique'):
            self.request([job('duplicate'), job('duplicate')])
        self.assertEqual(self.scheduler.generation, generation)
        self.loop.advance(.2)
        self.finish()
        self.assertEqual(self.done, [(generation, {})])

    def test_cancelled_not_started_future_is_drained_before_replacement(self):
        self.worker.start_running = False
        self.request([job('old')])
        self.loop.advance(.2)
        latest = self.request([job('new')])
        self.assertTrue(self.worker.calls[0][1].cancelled())
        self.loop.advance(.2)
        self.assertEqual(len(self.worker.calls), 2)
        self.finish('new')
        self.assertEqual(self.done, [(latest, {})])

    def test_close_cancels_timer_invalidates_results_and_closes_worker_once(self):
        first = self.request([job('a')])
        self.scheduler.close()
        self.scheduler.close()
        self.loop.advance(1)
        self.assertEqual(self.worker.calls, [])
        self.assertEqual(self.worker.close_count, 1)
        self.assertFalse(self.scheduler.is_current(first))
        self.assertFalse(self.scheduler.busy)
        self.assertEqual(self.done, [])
        with self.assertRaisesRegex(RuntimeError, 'closed'):
            self.request([job('b')])

    def test_close_ignores_late_running_result_and_already_queued_callback(self):
        self.request([job('a')])
        self.loop.advance(.2)
        self.worker.calls[0][1].set_result('queued')
        self.scheduler.close()
        self.loop.advance()
        self.assertEqual(self.results, [])
        self.assertEqual(self.done, [])
        self.assertEqual(self.worker.close_count, 1)

    def test_future_finishing_after_close_does_not_contact_closed_loop(self):
        self.request([job('a')])
        self.loop.advance(.2)
        self.scheduler.close()
        self.loop.closed = True
        self.worker.calls[0][1].set_exception(RuntimeError('late worker failure'))
        self.assertEqual(self.loop.threadsafe_threads, [])
        self.assertEqual(self.results, [])
        self.assertEqual(self.done, [])

    def test_removed_key_with_completion_already_queued_cannot_reappear(self):
        generation = self.request([job('a')])
        self.loop.advance(.2)
        self.worker.calls[0][1].set_result('queued before removal')
        self.scheduler.remove('a')
        self.loop.advance()
        self.assertEqual(self.results, [])
        self.assertEqual(self.done, [(generation, {})])

    def test_mutating_scheduler_from_another_thread_is_rejected(self):
        errors = []

        def wrong_thread():
            try:
                self.request([job('a')])
            except RuntimeError as error:
                errors.append(str(error))

        thread = threading.Thread(target=wrong_thread)
        thread.start()
        thread.join()
        self.assertEqual(len(errors), 1)
        self.assertIn('owning', errors[0])
        self.assertEqual(self.worker.calls, [])

    def test_invalid_debounce_is_rejected(self):
        for value in (-1, float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                LivePlotScheduler(self.worker, loop=self.loop, debounce_seconds=value)


if __name__ == '__main__':
    unittest.main()
