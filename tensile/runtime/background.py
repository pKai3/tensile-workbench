"""Isolated, serial preview calculations; widget updates belong to the caller.

Only locally created snapshots/results cross this private process pipe. A
snapshot freezes the known inventory and loaded records, not the bytes of an
as-yet unloaded source file. Source reloads must use a new data_generation.
"""
from collections import OrderedDict, deque
from concurrent.futures import CancelledError, Future, InvalidStateError
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
import hashlib
import multiprocessing
from pathlib import Path
import pickle
import threading
import traceback
from types import MethodType
import uuid
from tensile.runtime.cache import BoundedCache


@dataclass(frozen=True)
class SessionSnapshot:
    """Immutable session state, captured once for a source-data generation."""
    payload: bytes


def capture_session(session):
    """Capture existing records/catalogues without rescanning or loading curves."""
    values = {key: value for key, value in vars(session).items()
              if key not in ('engine', '_previews', '_models', '_property_frames')}
    return SessionSnapshot(pickle.dumps(values, protocol=pickle.HIGHEST_PROTOCOL))


def _snapshot_group_files(self, group, suffix):
    return list(self._background_inventory.get((group, suffix), ()))


def _restore_session(snapshot):
    from tensile.app.workbench import PreviewSession

    values = pickle.loads(snapshot)
    session = PreviewSession.__new__(PreviewSession)
    session.__dict__.update(values)
    path = Path(session.engine_path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != session.engine_sha256:
        raise RuntimeError('Calculation source changed. Reload the workspace before updating plots.')
    spec = spec_from_file_location('_tensile_background_' + uuid.uuid4().hex, path)
    session.engine = module_from_spec(spec)
    spec.loader.exec_module(session.engine)
    session._models = BoundedCache(96*1024**2, 8)
    session._previews = BoundedCache(128*1024**2, 12)
    session._property_frames = BoundedCache(32*1024**2, 8)
    # Summary matching must not discover new files while an inventory snapshot
    # is active. Catalogue construction has already discovered relevant PDFs.
    session.instron._background_inventory = {
        **{(group, '.csv'): tuple(paths) for group, paths in session.files.items()},
        **{(group, '.pdf'): tuple(paths)
           for group, paths in session.instron._pdf_groups.items()},
    }
    session.instron._group_files = MethodType(_snapshot_group_files, session.instron)
    session.set_project(session.project)
    return session


def _worker_main(connection):
    # This process owns all of its Matplotlib state, stdout redirection and
    # mutable calculation caches. It never constructs widgets or exports files.
    import matplotlib
    matplotlib.use('Agg', force=True)
    session, current_generation = None, None
    try:
        while True:
            try:
                message = connection.recv_bytes()
            except EOFError:
                return
            request = pickle.loads(message)
            if request is None:
                return
            snapshot, data_generation, arguments = request
            value = None
            try:
                if session is None or current_generation != data_generation:
                    if snapshot is None:
                        raise RuntimeError('The background worker needs a data snapshot.')
                    session = _restore_session(snapshot)
                    current_generation = data_generation
                project, state, kind, spec = pickle.loads(arguments)
                session.set_project(project)
                if kind == 'plot':
                    value = session.render(state)
                    from tensile.app.workbench import PROPERTY_FAMILIES
                    if state['family'] in PROPERTY_FAMILIES:
                        value['preview_warning'] = session.scatter_omission_warning(
                            state, session.graphs[state['graph_index']], state['family'])
                else:
                    spec = spec if spec is not None else session.graphs[state['graph_index']]
                    value = {'frames': session.property_tables(state, spec),
                             'table_key': session.property_table_key(state, spec),
                             'records': {group: session._records[group] for group in state['groups']
                                         if group in session._records},
                             'import_issues': {group: session.import_issues.get(group, [])
                                               for group in state['groups']}}
                response = (True, pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL), current_generation)
            except Exception as error:
                error.add_note(traceback.format_exc())
                try:
                    details = pickle.dumps(error, protocol=pickle.HIGHEST_PROTOCOL)
                except Exception:
                    details = pickle.dumps(RuntimeError(str(error)), protocol=pickle.HIGHEST_PROTOCOL)
                response = (False, details, current_generation)
            connection.send_bytes(pickle.dumps(response, protocol=pickle.HIGHEST_PROTOCOL))
            # Do not retain the last figures, serialized response and request
            # while idle on recv_bytes(). Derived caches have separate budgets.
            del request, snapshot, arguments, value, response, message
    finally:
        connection.close()


class _ResultFuture(Future):
    """Deserialize figures when result() is read, normally on the UI thread."""
    def __init__(self, generation, job_key, data_generation):
        super().__init__()
        self.generation, self.job_key, self.data_generation = generation, job_key, data_generation
        self._decode_lock = threading.Lock()
        self._decoded = False
        self._value = None

    def result(self, timeout=None):
        payload = super().result(timeout)
        with self._decode_lock:
            if not self._decoded:
                self._value = pickle.loads(payload)
                self._decoded = True
                # Future otherwise retains both the byte payload and decoded
                # graph (often containing the same large specimen arrays).
                with self._condition:
                    self._result = None
        return self._value


@dataclass
class _Job:
    future: _ResultFuture
    snapshot: SessionSnapshot
    arguments: bytes
    data_generation: object


class BackgroundPlots:
    """One spawned calculation process, with a cancellable parent-side queue.

    submit() freezes project/state/spec immediately. Callbacks on its Future
    only schedule work onto the kernel loop; read result() and update widgets
    there. cancel_queued() never interrupts a calculation already running.
    close() stops only this object's process and joins its transport thread.
    """
    def __init__(self):
        self._condition = threading.Condition()
        self._queue = deque()
        self._active = None
        self._process = self._connection = self._thread = None
        self._worker_generation = None
        self._closed = False

    @property
    def worker_pid(self):
        with self._condition:
            return self._process.pid if self._process is not None else None

    @property
    def closed(self):
        with self._condition:
            return self._closed

    def submit(self, snapshot, project, state, data_generation, *, kind='plot',
               spec=None, generation=None, job_key=None):
        if not isinstance(snapshot, SessionSnapshot):
            raise TypeError('Expected capture_session(session) snapshot.')
        if kind not in ('plot', 'tables'):
            raise ValueError('Background jobs must be plot or tables calculations.')
        if data_generation is None:
            raise ValueError('A source-data generation is required.')
        # Serialize before enqueueing so later edits cannot alter this request.
        arguments = pickle.dumps((project, state, kind, spec), protocol=pickle.HIGHEST_PROTOCOL)
        future = _ResultFuture(generation, job_key, data_generation)
        with self._condition:
            if self._closed:
                raise RuntimeError('Background plots are closed.')
            self._queue.append(_Job(future, snapshot, arguments, data_generation))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='tensile-preview-transport', daemon=True)
                self._thread.start()
            self._condition.notify()
        return future

    def cancel_queued(self):
        with self._condition:
            jobs, self._queue = list(self._queue), deque()
        return sum(job.future.cancel() for job in jobs)

    def _start_process(self):
        with self._condition:
            if self._closed:
                raise CancelledError('Background plots are closed.')
            if self._process is None:
                context = multiprocessing.get_context('spawn')
                parent, child = context.Pipe(duplex=True)
                process = context.Process(target=_worker_main, args=(child,),
                                          name='tensile-preview-worker', daemon=True)
                try:
                    process.start()
                except BaseException:
                    parent.close()
                    child.close()
                    raise
                child.close()
                self._process, self._connection = process, parent
                self._worker_generation = None
            return self._connection

    def _stop_process(self):
        with self._condition:
            process, connection = self._process, self._connection
            self._process = self._connection = None
            self._worker_generation = None
        if process is not None:
            if process.is_alive():
                process.terminate()
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            process.close()
        if connection is not None:
            connection.close()

    def _run(self):
        while True:
            with self._condition:
                while not self._queue and not self._closed:
                    self._condition.wait()
                if self._closed:
                    return
                job = self._queue.popleft()
                if not job.future.set_running_or_notify_cancel():
                    continue
                self._active = job
            try:
                connection = self._start_process()
                snapshot = job.snapshot.payload if self._worker_generation != job.data_generation else None
                connection.send_bytes(pickle.dumps((snapshot, job.data_generation, job.arguments),
                                                  protocol=pickle.HIGHEST_PROTOCOL))
                ok, value, self._worker_generation = pickle.loads(connection.recv_bytes())
                if ok:
                    self._finish(job.future, value=value)
                else:
                    self._finish(job.future, error=pickle.loads(value))
            except (EOFError, OSError) as error:
                self._stop_process()
                self._finish(job.future, error=RuntimeError('Background calculation process stopped: ' + str(error)))
            except Exception as error:
                self._finish(job.future, error=error)
            finally:
                with self._condition:
                    self._active = None
                job = snapshot = value = None

    @staticmethod
    def _finish(future, *, value=None, error=None):
        try:
            if error is None:
                future.set_result(value)
            else:
                future.set_exception(error)
        except InvalidStateError:
            pass  # close() may already have completed the running future.

    def close(self):
        with self._condition:
            if self._closed:
                return
            self._closed = True
            active, thread = self._active, self._thread
            self._condition.notify_all()
        self.cancel_queued()
        if active is not None and not active.future.done():
            self._finish(active.future, error=CancelledError('Background plots closed.'))
        self._stop_process()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
