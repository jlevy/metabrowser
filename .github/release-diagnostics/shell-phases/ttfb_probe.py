"""Disposable request attribution. In-memory clocks only on the observed path.

Never a release-gate probe: runtime instrumentation changes execution despite preserving
installed wheel bytes. Retrieve bounded snapshots only AFTER the unchanged browser run.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import hashlib
import importlib.metadata
import json
import re
import time
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs

_TRACE = contextvars.ContextVar('disposable_ttfb_trace', default=None)
_RECORDS = deque(maxlen=8)
_WORKER_TARGETS = {}
_INSTALLED = False
_IDENTITY = {}
_ORIGINALS = {}
_MAX_SEGMENTS = 128
_MAX_SPANS = 32
_NONCE = re.compile("[0-9a-f]{32}")
_ENDPOINT = '/__metab_ttfb_diagnostic__'


def _ns():
    return time.perf_counter_ns()


class Trace:
    def __init__(self, nonce):
        self.nonce = nonce
        self.enter_ns = _ns()
        self.segments = []
        self.workers = []
        self.stages = []
        self.encodes = []
        self.active_meter = None
        self.frozen = False
        self.overflow = False
        self.header = None
        self.failure = None
        self.tasks = 0

    def append(self, collection, value, maximum):
        if self.frozen:
            return
        if len(collection) < maximum:
            collection.append(value)
        else:
            self.overflow = True

    def freeze(self, record=None, srv_ms=None):
        if self.frozen:
            return
        at = _ns()
        cpu = time.thread_time_ns()
        if self.active_meter is not None:
            self.active_meter.finish_segment(at, cpu)
        self.header = {
            'at_ns': at,
            'srv_ms': srv_ms,
            'existing_phase_ms': dict(record.totals()) if record is not None else {},
        }
        self.header["boundary_kind"] = "response_header" if record is not None else "request_exit_without_header"
        self.frozen = True
        # Pending/background work holds the original span dictionaries. Snapshot
        # copies make the captured boundary immutable even if it finishes later.
        self.workers = [dict(span) for span in self.workers]
        self.stages = [dict(span) for span in self.stages]
        self.encodes = [dict(span) for span in self.encodes]

    def snapshot(self):
        return {
            'measurement_run_id': self.nonce,
            'middleware_wrapper_enter_ns': self.enter_ns,
            'header_boundary': self.header,
            'failure': self.failure,
            'overflow': self.overflow,
            'request_task_count': self.tasks,
            'task_segments': list(self.segments),
            'worker_spans': list(self.workers),
            'async_stages': list(self.stages),
            'encode_spans': list(self.encodes),
            'request_event_loop_cpu_ns': sum(s['cpu_ns'] for s in self.segments),
            'request_active_segment_wall_ns': sum(s['exit_ns'] - s['enter_ns'] for s in self.segments),
        }


class MeteredIterator:
    """Forward the await protocol, clocking only execution of this task's steps.

    Unlike a CPU delta across an await, this excludes other event-loop tasks' CPU.
    The loop factory rejects pre-existing/eager factories to avoid nested task steps.
    """
    def __init__(self, iterator, trace, label):
        self.iterator = iterator
        self.trace = trace
        self.label = label
        self.start_ns = None
        self.start_cpu = None
        if not trace.frozen:
            trace.tasks += 1

    def __iter__(self):
        return self

    def __next__(self):
        return self._step(next, self.iterator)

    def send(self, value):
        return self._step(self.iterator.send, value)

    def throw(self, *args):
        return self._step(self.iterator.throw, *args)

    def close(self):
        return self._step(self.iterator.close)

    def finish_segment(self, at, cpu):
        if self.start_ns is None:
            return
        self.trace.append(self.trace.segments, {
            'task': self.label, 'enter_ns': self.start_ns, 'exit_ns': at,
            'cpu_ns': cpu - self.start_cpu,
        }, _MAX_SEGMENTS)
        self.start_ns = self.start_cpu = None

    def _step(self, function, *args):
        if self.trace.frozen:
            return function(*args)
        if self.trace.active_meter is not None:
            raise RuntimeError('Diagnostic cannot honestly meter nested/eager task execution')
        self.start_ns, self.start_cpu = _ns(), time.thread_time_ns()
        self.trace.active_meter = self
        try:
            return function(*args)
        finally:
            if self.start_ns is not None:
                self.finish_segment(_ns(), time.thread_time_ns())
            self.trace.active_meter = None


class MeteredAwaitable:
    def __init__(self, awaitable, trace, label):
        self.awaitable, self.trace, self.label = awaitable, trace, label

    def __await__(self):
        return (yield from MeteredIterator(self.awaitable.__await__(), self.trace, self.label))


@contextlib.contextmanager
def task_meter():
    loop = asyncio.get_running_loop()
    previous = loop.get_task_factory()
    if previous is not None:
        raise RuntimeError('Diagnostic expects the default non-eager task factory')

    def factory(active_loop, coro, **kwargs):
        context = kwargs.get('context')
        trace = context.get(_TRACE) if context is not None else _TRACE.get()
        if kwargs.get('eager_start'):
            raise RuntimeError('Diagnostic forbids eager task execution')
        if trace is not None and not trace.frozen:
            original = coro
            label = 'child:' + getattr(coro, '__qualname__', type(coro).__name__)[:100]
            async def wrapped():
                return await MeteredAwaitable(original, trace, label)
            coro = wrapped()
        return asyncio.Task(coro, loop=active_loop, **kwargs)

    loop.set_task_factory(factory)
    try:
        yield
    finally:
        loop.set_task_factory(previous)


async def _to_thread(function, /, *args, **kwargs):
    trace = _TRACE.get()
    original = _ORIGINALS['to_thread']
    if trace is None or trace.frozen:
        return await original(function, *args, **kwargs)
    target = getattr(function, '__func__', function)
    label = _WORKER_TARGETS.get(target, 'other:' + getattr(target, '__qualname__', type(target).__name__)[:100])
    span = {'kind': label, 'dispatch_ns': _ns(), 'entry_ns': None, 'exit_ns': None, 'resumed_ns': None, 'worker_cpu_ns': None, 'failure': None}
    trace.append(trace.workers, span, _MAX_SPANS)

    def work():
        span['entry_ns'] = _ns()
        cpu = time.thread_time_ns()
        try:
            return function(*args, **kwargs)
        except BaseException as error:
            span['failure'] = type(error).__name__
            raise
        finally:
            span['worker_cpu_ns'] = time.thread_time_ns() - cpu
            span['exit_ns'] = _ns()

    try:
        return await original(work)
    finally:
        span['resumed_ns'] = _ns()


def async_stage(original, name):
    @functools.wraps(original)
    async def wrapped(*args, **kwargs):
        trace = _TRACE.get()
        if trace is None or trace.frozen:
            return await original(*args, **kwargs)
        span = {'name': name, 'enter_ns': _ns(), 'exit_ns': None, 'failure': None}
        trace.append(trace.stages, span, _MAX_SPANS)
        try:
            return await original(*args, **kwargs)
        except BaseException as error:
            span['failure'] = type(error).__name__
            raise
        finally:
            span['exit_ns'] = _ns()
    return wrapped


def _header_value(record, srv_ms):
    trace = _TRACE.get()
    if trace is not None:
        trace.freeze(record, srv_ms)
    return _ORIGINALS['header_value'](record, srv_ms)


def _compression(self, body, *, more_body):
    trace = _TRACE.get()
    original = _ORIGINALS['compression']
    if trace is None or trace.frozen:
        return original(self, body, more_body=more_body)
    span = {'enter_ns': _ns(), 'exit_ns': None, 'cpu_ns': None}
    cpu = time.thread_time_ns()
    try:
        return original(self, body, more_body=more_body)
    finally:
        span['cpu_ns'] = time.thread_time_ns() - cpu
        span['exit_ns'] = _ns()
        trace.append(trace.encodes, span, _MAX_SPANS)


async def _middleware(self, scope, receive, send):
    path = scope.get('path')
    original = _ORIGINALS['middleware']
    if scope.get('type') == 'http' and path == _ENDPOINT and scope.get('method') == 'GET':
        # Called only after the browser profile closes. Serialization is never on the
        # observed shell path, and no files/processes are used here or in its clocks.
        nonce = parse_qs(scope.get('query_string', b'').decode('latin-1')).get('run', [None])[0]
        payload = {'instrumented_execution': True, 'identity': _IDENTITY,
                   'records': [r.snapshot() for r in _RECORDS if nonce is None or r.nonce == nonce]}
        body = json.dumps(payload, separators=(',', ':')).encode()
        await send({'type':'http.response.start', 'status':200,
                    'headers':[(b'content-type', b'application/json'), (b'cache-control', b'no-store')]})
        await send({'type':'http.response.body', 'body':body})
        return
    nonce = None
    if scope.get('type') == 'http' and path == '/view/':
        nonce = parse_qs(scope.get('query_string', b'').decode('latin-1')).get('measurement_run_id', [None])[0]
    if nonce is None or _NONCE.fullmatch(nonce) is None:
        return await original(self, scope, receive, send)
    trace = Trace(nonce)
    token = _TRACE.set(trace)
    try:
        return await MeteredAwaitable(original(self, scope, receive, send), trace, 'root')
    except BaseException as error:
        trace.failure = type(error).__name__
        raise
    finally:
        trace.freeze()
        _RECORDS.append(trace)
        _TRACE.reset(token)


def install(server):
    """Runs when the installed server module first finishes loading, before serving."""
    global _INSTALLED
    if _INSTALLED:
        raise RuntimeError('Duplicate diagnostic installation')
    from metabrowser import server_timing
    from metabrowser.inventory_engine.coordinator import InventoryCoordinator
    from metabrowser.inventory_engine.providers.python_inventory import _PythonInventoryStore

    _ORIGINALS.update(to_thread=asyncio.to_thread,
                      middleware=server._SlowRequestLogMiddleware.__call__,
                      header_value=server_timing.header_value,
                      compression=server_timing._TimedGZipResponder.apply_compression)
    _WORKER_TARGETS[server._working_tree_shell_metadata] = 'metadata'
    _WORKER_TARGETS[_PythonInventoryStore._read_sync] = 'inventory'
    asyncio.to_thread = _to_thread
    server._SlowRequestLogMiddleware.__call__ = _middleware
    server_timing.header_value = _header_value
    server_timing._TimedGZipResponder.apply_compression = _compression
    InventoryCoordinator.read = async_stage(InventoryCoordinator.read, 'inventory_coordinator')
    _PythonInventoryStore.read = async_stage(_PythonInventoryStore.read, 'inventory_provider')
    original_lifespan = server.app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def lifespan(app):
        async with original_lifespan(app):
            with task_meter():
                yield
    server.app.router.lifespan_context = lifespan
    _IDENTITY.update(version=importlib.metadata.version('metabrowser'),
                     probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     sitecustomize_sha256=hashlib.sha256(Path(__file__).with_name('sitecustomize.py').read_bytes()).hexdigest(),
                     endpoint=_ENDPOINT,
                     clock='perf_counter_ns and per-task-step/worker thread_time_ns',
                     limits={'retained_requests':8,'segments_per_request':_MAX_SEGMENTS,'spans_per_kind':_MAX_SPANS},
                     startup_installed=True)
    _INSTALLED = True
