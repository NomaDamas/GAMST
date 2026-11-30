"""How much of this machine GAMST may take: the owner's computer is also the owner's own (owner, 2026-11-30).

GAMST's lanes compete with the owner's apps for the same cores and GPU. A run says how much it may use:

- ``cpu_share`` (0 < share <= 1, default 1: no limit, ONNX Runtime's own default of one thread per core): the share of
  the CPU cores the model workers that compute on the CPU may use together. Each ONNX Runtime session then runs
  ``threads = max(1, floor(cores x cpu_share / CPU_WORKERS))`` intra-op threads (the face and body models run on the CPU
  in two workers; the pose model and the person detector compute on the GPU and use the CPU only for small parts, which
  get the same bound). NumPy and PyTorch in the workers get the same number (``OMP_NUM_THREADS`` and the BLAS ones).
- ``nice`` (0..20, default 0): the OS priority of every GAMST model worker (higher: the owner's apps go first).
- ``l2_nice`` (0..20, default 10): the OS priority of an L2 worker (a catch-up worker of a lane that fell behind):
  correction work goes after the owner's apps and after the live lane.

There is no GPU share on macOS: CoreML has no per-process GPU limit. What bounds GAMST's GPU use is how many GPU workers
run at once: the live pose worker, the person detector and at most ``catch_up.workers`` L2 pose workers, which exist
only while a lane is really behind (:meth:`gamst.pipeline.Pipeline._lagging`).

The settings go to the workers through the environment (``GAMST_CPU_SHARE``, ``GAMST_NICE``, ``GAMST_L2_NICE``, set
by :func:`apply` before any worker starts; a worker inherits them). :func:`status` is what ``get_pipeline`` reports.
"""
from __future__ import annotations

import math
import os

CPU_WORKERS = 2          # model workers that compute on the CPU in the person-action recipe: face (SCRFD + LVFace), body
SHARE_ENV, NICE_ENV, L2_NICE_ENV = 'GAMST_CPU_SHARE', 'GAMST_NICE', 'GAMST_L2_NICE'
THREAD_ENVS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'MKL_NUM_THREADS')
DEFAULTS = dict(cpu_share=1., nice=0, l2_nice=10)
_niced = {}              # pid -> (nice, what): the workers this process lowered


def cores():
    return os.cpu_count() or 1


def _number(name, default, kind, low, high):
    raw = os.environ.get(name)
    if raw in (None, ''):
        return default
    try:
        value = kind(raw)
    except ValueError:
        raise ValueError(f'{name}={raw!r}: a number from {low} to {high}') from None
    if not low <= value <= high or isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f'{name}={raw!r}: a number from {low} to {high}')
    return value


def settings():
    """``{cpu_share, nice, l2_nice}`` as the environment says (the defaults otherwise)."""
    share = _number(SHARE_ENV, DEFAULTS['cpu_share'], float, 0.01, 1.)
    return dict(cpu_share=share, nice=_number(NICE_ENV, DEFAULTS['nice'], int, 0, 20),
                l2_nice=_number(L2_NICE_ENV, DEFAULTS['l2_nice'], int, 0, 20))


def threads(share=None):
    """Intra-op threads of one CPU model session under ``share`` (None: the environment's); None: no limit."""
    share = settings()['cpu_share'] if share is None else float(share)
    if share >= 1.:
        return None
    return max(1, int(math.floor(cores() * share / CPU_WORKERS)))


def apply(cpu_share=None, nice=None, l2_nice=None):
    """Set the run's budget for the workers it starts from now on (they inherit the environment). Values are checked;
    None keeps what is set."""
    for name, value, kind, low, high in ((SHARE_ENV, cpu_share, float, 0.01, 1.), (NICE_ENV, nice, int, 0, 20),
                                         (L2_NICE_ENV, l2_nice, int, 0, 20)):
        if value is None:
            continue
        value = kind(value)
        if not low <= value <= high:
            raise ValueError(f'{name}: a number from {low} to {high}')
        os.environ[name] = str(value)
    count = threads()
    for name in THREAD_ENVS:
        if count is None:
            continue
        os.environ[name] = str(count)
    return status()


def session_options():
    """ONNX Runtime ``SessionOptions`` within the budget (intra-op threads :func:`threads`, one inter-op thread)."""
    import onnxruntime
    options = onnxruntime.SessionOptions()
    count = threads()
    if count is not None:
        options.intra_op_num_threads, options.inter_op_num_threads = count, 1
    return options


def pid_of(client):
    """The process id of a model worker client (``RemoteRTMW``, ``RemoteEmbedder``: ``.worker._process``), or None."""
    worker = getattr(client, 'worker', client)
    process = getattr(worker, '_process', None)
    return getattr(process, 'pid', None)


def lower(client, value, what):
    """Lower a worker's OS priority to ``value`` (nice; raising it again needs privileges, so only ever lowered).
    Returns the nice value it runs at, or None when it could not be set (no such process, another OS)."""
    pid = pid_of(client)
    if pid is None or not value or not hasattr(os, 'setpriority'):
        return None
    try:
        current = os.getpriority(os.PRIO_PROCESS, pid)
        if value > current:
            os.setpriority(os.PRIO_PROCESS, pid, int(value))
        _niced[pid] = (os.getpriority(os.PRIO_PROCESS, pid), what)
        return _niced[pid][0]
    except (OSError, ProcessLookupError):
        return None


def worker_started(client, what='worker'):
    """Every model worker: ``nice`` of the budget (0: unchanged)."""
    return lower(client, settings()['nice'], what)


def l2_started(client, what='l2'):
    """A worker of an L2 chain: ``l2_nice`` of the budget."""
    return lower(client, max(settings()['l2_nice'], settings()['nice']), what)


def status():
    """What ``get_pipeline`` says about the budget: the settings, the cores, the threads a CPU session gets, and the
    workers whose priority was lowered (pid, nice, what), those still running."""
    found = settings()
    alive = []
    for pid, (nice, what) in list(_niced.items()):
        try:
            os.kill(pid, 0)
        except OSError:
            _niced.pop(pid, None)
            continue
        alive.append(dict(pid=pid, nice=nice, what=what))
    count = threads()
    return dict(found, cores=cores(), cpu_workers=CPU_WORKERS, threads_per_cpu_session=count or 'onnxruntime default',
                gpu='no per-process share on macOS; bounded by the number of GPU workers (live pose, detector, L2 pose)',
                lowered=alive)
