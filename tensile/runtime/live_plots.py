"""Debounced background jobs with UI callbacks confined to the owning loop.

Each request replaces the complete desired job set. Only one job is submitted
at a time, so a newer request can replace all waiting work without adding an
executor backlog. Running obsolete jobs may finish, but cannot publish results.
"""

import asyncio
from collections import deque
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass
import math
import threading


@dataclass
class _Flight:
    generation: int
    job: dict
    future: Future


class LivePlotScheduler:
    """Coordinate a BackgroundPlots-compatible worker from an asyncio loop.

    ``request(context, jobs, on_result, on_done)`` returns its generation.
    Context supplies ``snapshot``, ``project`` and ``data_generation``; each
    job supplies ``key``, ``state``, ``kind`` and optionally ``spec``. Other job
    fields are retained as callback metadata. Inputs are copied at request time.

    Callbacks are ``on_result(generation, job, result, error)`` and
    ``on_done(generation, errors_by_key)``. Errors are exception objects; a
    failed job does not prevent later jobs from running. Superseded, cancelled
    and removed jobs publish no result; superseded/cancelled requests also
    publish no done event. ``on_done`` runs once for
    the current request after all remaining jobs finish, including an empty
    request. Use ``is_current(generation)`` when retaining results for export.

    Public mutation methods must run on the construction thread, which must
    own the supplied/running loop. Only Future completion notifications cross
    threads. ``close`` also closes the owned worker.
    """

    def __init__(self, worker, *, loop=None, debounce_seconds=0.15):
        delay = float(debounce_seconds)
        if not math.isfinite(delay) or delay < 0:
            raise ValueError('Debounce delay must be finite and nonnegative')
        self.worker = worker
        self.loop = loop
        self.debounce_seconds = delay
        self._owner = threading.get_ident()
        self._generation = 0
        self._closed = False
        self._timer = None
        self._active = None
        self._jobs = deque()
        self._eligible = set()
        self._context = {}
        self._errors = {}
        self._on_result = None
        self._on_done = None
        self._done_scheduled = None
        self._completed = None

    @property
    def generation(self):
        return self._generation

    @property
    def pending_keys(self):
        active = self._active
        keys = ([active.job['key']] if active is not None
                and self.is_current(active.generation)
                and active.job['key'] in self._eligible else [])
        return tuple(keys + [job['key'] for job in self._jobs
                             if job['key'] in self._eligible])

    @property
    def busy(self):
        """Whether the current request still has work, excluding obsolete work."""
        return not self._closed and (self._timer is not None or bool(self.pending_keys))

    def is_current(self, generation):
        return not self._closed and generation == self._generation

    def _check_owner(self):
        if threading.get_ident() != self._owner:
            raise RuntimeError('Live plot scheduling must run on its owning event-loop thread')

    def request(self, context, jobs, on_result=None, on_done=None):
        self._check_owner()
        if self._closed:
            raise RuntimeError('Live plot scheduler is closed')
        context = deepcopy(dict(context))
        jobs = [deepcopy(dict(job)) for job in jobs]
        keys = [job['key'] for job in jobs]
        if len(set(keys)) != len(keys):
            raise ValueError('Live plot job keys must be unique within a request')
        if self.loop is None:
            self.loop = asyncio.get_running_loop()
        self._generation += 1
        generation = self._generation
        self._cancel_timer()
        self._context = context
        self._jobs = deque(jobs)
        self._eligible = set(keys)
        self._errors = {}
        self._on_result = on_result
        self._on_done = on_done
        self._done_scheduled = self._completed = None
        if self._active is not None:
            self._active.future.cancel()
        # Even an empty request completes on a later loop turn, after the caller
        # has received and stored its generation for export/result guards.
        delay = self.debounce_seconds if jobs else 0
        self._timer = self.loop.call_later(delay, self._ready, generation)
        return generation

    def remove(self, key):
        """Remove one key without invalidating other jobs in this generation."""
        self._check_owner()
        if self._closed or key not in self._eligible:
            return False
        self._eligible.remove(key)
        self._jobs = deque(job for job in self._jobs if job['key'] != key)
        self._errors.pop(key, None)
        active = self._active
        if active is not None and self.is_current(active.generation) and active.job['key'] == key:
            active.future.cancel()
        if not self.pending_keys:
            self._cancel_timer()
        self._pump()
        return True

    def cancel(self):
        """Invalidate the request without publishing results or a done event."""
        self._check_owner()
        if self._closed:
            return
        self._generation += 1
        self._cancel_timer()
        self._jobs.clear()
        self._eligible.clear()
        self._context = {}
        self._errors = {}
        self._on_result = self._on_done = None
        self._done_scheduled = self._completed = self._generation
        if self._active is not None:
            self._active.future.cancel()

    def close(self):
        self._check_owner()
        if self._closed:
            return
        self.cancel()
        self._closed = True
        self._active = None
        self.worker.close()

    def _cancel_timer(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _ready(self, generation):
        if not self.is_current(generation):
            return
        self._timer = None
        self._pump()

    def _pump(self):
        if self._closed:
            return
        while self._timer is None and self._active is None and self._jobs:
            job = self._jobs.popleft()
            if job['key'] not in self._eligible:
                continue
            generation = self._generation
            try:
                future = self.worker.submit(
                    **self._context, state=job.get('state'), kind=job.get('kind', 'plot'),
                    spec=job.get('spec'), generation=generation, job_key=job['key'])
                if not isinstance(future, Future):
                    raise TypeError('Background plot worker must return a concurrent Future')
            except Exception as error:
                self._deliver(generation, job, None, error)
                continue
            flight = _Flight(generation, job, future)
            self._active = flight
            # Do not create Future -> callback -> Flight -> Future cycles
            # retaining entire decoded plots until a cyclic-GC collection.
            import weakref
            reference = weakref.ref(flight)
            future.add_done_callback(lambda completed, reference=reference:
                self._future_done(reference()) if reference() is not None else None)
        self._maybe_done()

    def _future_done(self, flight):
        if self._closed:
            return
        try:
            self.loop.call_soon_threadsafe(self._finish, flight)
        except RuntimeError:
            # A loop already shutting down cannot receive UI callbacks. The
            # owning UI's close path is responsible for closing the worker.
            if not self.loop.is_closed():
                raise

    def _finish(self, flight):
        if self._closed or flight is not self._active:
            return
        self._active = None
        if self.is_current(flight.generation) and flight.job['key'] in self._eligible:
            try:
                result, error = flight.future.result(), None
            except Exception as caught:
                result, error = None, caught
            self._deliver(flight.generation, flight.job, result, error)
        self._pump()

    def _deliver(self, generation, job, result, error):
        if not self.is_current(generation) or job['key'] not in self._eligible:
            return
        if error is not None:
            self._errors[job['key']] = error
        callback_error = self._invoke(self._on_result, generation, job, result, error)
        if (callback_error is not None and self.is_current(generation)
                and job['key'] in self._eligible):
            self._errors[job['key']] = callback_error

    def _maybe_done(self):
        generation = self._generation
        if (self._closed or self.busy or self._done_scheduled == generation
                or self._completed == generation):
            return
        self._done_scheduled = generation
        self.loop.call_soon(self._finish_request, generation)

    def _finish_request(self, generation):
        if not self.is_current(generation) or self.busy or self._completed == generation:
            return
        self._completed = generation
        self._invoke(self._on_done, generation, dict(self._errors))

    def _invoke(self, callback, *args):
        if callback is None:
            return None
        try:
            callback(*args)
        except Exception as error:
            self.loop.call_exception_handler({
                'message': 'Live plot callback failed', 'exception': error, 'callback': callback})
            return error
        return None
