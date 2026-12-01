"""Stage timing for one GAMST run without changing GAMST's code: loaded in the host and in every model worker through
PYTHONPATH (``scripts/stage_timing/hook`` first) when GAMST_PROF_DIR is set; without it, it does nothing.
Each process appends JSON lines to GAMST_PROF_DIR/<pid>.jsonl:
  {"s": stage, "w": wall ms, "c": process CPU ms (all threads of this process), "ts": capture ms, ...}
Wall and CPU of the same call: CPU well below wall on a model call means the work ran off the CPU (CoreML GPU/ANE)."""
import os
import sys

DIR = os.environ.get('GAMST_PROF_DIR')
if DIR:
    import importlib.abc
    import importlib.machinery
    import json
    import time
    import functools
    import inspect

    _pc, _pt = time.perf_counter, time.process_time
    _out = open(os.path.join(DIR, f'{os.getpid()}.jsonl'), 'a', buffering=1)
    _out.write(json.dumps(dict(s='_proc', argv=sys.argv[:3], exe=sys.executable, t=time.time())) + '\n')

    def emit(stage, w, c, **extra):
        extra.update(s=stage, w=round(w * 1000, 3), c=round(c * 1000, 3))
        _out.write(json.dumps(extra, separators=(',', ':')) + '\n')

    def timed(stage, extra_=None):
        """Wrap a sync or async function; ``extra(args, kwargs, result)`` -> dict of fields (never raises)."""
        def extra(a, k, r):
            try:
                return extra_(a, k, r)
            except Exception as error:
                return dict(extra_error=repr(error)[:80])
        extra = extra if extra_ else None

        def deco(fn):
            if inspect.iscoroutinefunction(fn):
                @functools.wraps(fn)
                async def wrapper(*a, **k):
                    w0, c0 = _pc(), _pt()
                    try:
                        r = await fn(*a, **k)
                    except BaseException as error:
                        emit(stage, _pc() - w0, _pt() - c0, err=type(error).__name__)
                        raise
                    w, c = _pc() - w0, _pt() - c0
                    emit(stage, w, c, **(extra(a, k, r) if extra else {}))
                    return r
            else:
                @functools.wraps(fn)
                def wrapper(*a, **k):
                    w0, c0 = _pc(), _pt()
                    try:
                        r = fn(*a, **k)
                    except BaseException as error:
                        emit(stage, _pc() - w0, _pt() - c0, err=type(error).__name__)
                        raise
                    w, c = _pc() - w0, _pt() - c0
                    emit(stage, w, c, **(extra(a, k, r) if extra else {}))
                    return r
            wrapper.__prof__ = True
            return wrapper
        return deco

    class _Run:
        """A proxy for an ONNX session or a callable model: times ``run`` / ``__call__``."""
        def __init__(self, inner, stage):
            object.__setattr__(self, '_inner', inner)
            object.__setattr__(self, '_stage', stage)

        def run(self, *a, **k):
            w0, c0 = _pc(), _pt()
            r = self._inner.run(*a, **k)
            emit(self._stage, _pc() - w0, _pt() - c0)
            return r

        def __call__(self, *a, **k):
            w0, c0 = _pc(), _pt()
            r = self._inner(*a, **k)
            emit(self._stage, _pc() - w0, _pt() - c0, n=len(r) if hasattr(r, '__len__') else None)
            return r

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def __setattr__(self, name, value):
            setattr(self._inner, name, value)

    # ------------------------------------------------------------------ patches, applied when a module is imported
    def p_rtmw(m):
        cls = m.RTMWModels
        init = cls.__init__

        def __init__(self, *a, **k):
            init(self, *a, **k)
            self.detector.session = _Run(self.detector.session, 'w.yolox.session')
            object.__setattr__(self, 'detector', _Run(self.detector, 'w.yolox'))
            self.pose.session = _Run(self.pose.session, 'w.rtmw.session')
            self._fixed = {size: _Run(s, 'w.rtmw.session') for size, s in self._fixed.items()}
        cls.__init__ = __init__
        batch = cls.infer_batch

        def infer_batch(self, images, timestamps_ms):
            w0, c0 = _pc(), _pt()
            r = batch(self, images, timestamps_ms)
            emit('w.rtmw.batch', _pc() - w0, _pt() - c0, ts=[int(t) for t in timestamps_ms],
                 crops=[len(item[0]) for item in r], h=int(images[0].shape[0]))
            return r
        cls.infer_batch = infer_batch

    def p_face(m):
        m.SCRFD.detect = timed('w.scrfd')(m.SCRFD.detect)
        m.DetectedFaceEmbedder.embed = timed('w.face.total')(m.DetectedFaceEmbedder.embed)

    def p_match(m):
        m.LVFaceEmbedder.embed = timed('w.lvface')(m.LVFaceEmbedder.embed)
        m.ReIDEmbedder.embed = timed('w.personvit')(m.ReIDEmbedder.embed)

    def p_workers(m):
        def remb(a, k, r):
            return dict(p=str(getattr(a[0], 'model_id', '?')).split(':')[0])
        m.RemoteEmbedder.embed = timed('h.embed.call', remb)(m.RemoteEmbedder.embed)
        m.RemoteRTMW.infer_batch = timed('h.rtmw.call', lambda a, k, r: dict(ts=[int(t) for t in a[2]]))(
            m.RemoteRTMW.infer_batch)

    def p_rtmw_plugin(m):
        m.RTMWPosePlugin.process_batch = timed('h.pose.module', lambda a, k, r: dict(
            ts=[int(f.timestamp_ms) for f in a[1]]))(m.RTMWPosePlugin.process_batch)

    def p_binding(m):
        cls = m.PersonBinding
        wait = cls._wait_scores

        async def _wait_scores(self):
            w0, c0 = _pc(), _pt()
            await wait(self)
            self._prof_wait = getattr(self, '_prof_wait', 0.) + (_pc() - w0)
        cls._wait_scores = _wait_scores
        process = cls.process

        async def process_(self, frame):
            self._prof_wait = 0.
            w0, c0 = _pc(), _pt()
            r = await process(self, frame)
            w, c = _pc() - w0, _pt() - c0
            waited = self._prof_wait
            joints = not hasattr(frame.data, 'shape')
            n = None
            if joints:
                try:
                    from gamst.private_payload import poses_of
                    found = poses_of(frame.data)
                    n = len(found) if found is not None else None
                except Exception:
                    n = None
            emit('h.binding', w - waited, c, ts=int(frame.timestamp_ms), wait=round(waited * 1000, 3), n=n,
                 kind='joints' if joints else 'camera', fork=bool(getattr(self, '_forked', False)))
            return r
        cls.process = process_

    def p_exemplar(m):
        m.ExemplarEvents.process = timed('h.exemplar', lambda a, k, r: dict(ts=int(a[1].timestamp_ms)))(
            m.ExemplarEvents.process)
        m.PoseChannels.process = timed('h.pose_channels', lambda a, k, r: dict(ts=int(a[1].timestamp_ms)))(
            m.PoseChannels.process)

    def p_track_exemplar(m):
        m.TrackExemplar.process = timed('h.exemplar', lambda a, k, r: dict(ts=int(a[1].timestamp_ms)))(
            m.TrackExemplar.process)

    def p_repetition(m):
        m.RepetitionCounter.process = timed('h.repetition', lambda a, k, r: dict(ts=int(a[1].timestamp_ms)))(
            m.RepetitionCounter.process)

    def p_engine(m):
        m.Gamst.push_signal = timed('h.store', lambda a, k, r: dict(name=a[1] if len(a) > 1 else k.get('name'), ts=k.get('timestamp_ms')))(
            m.Gamst.push_signal)

    def p_inputs(m):
        cls = m.VideoFileInput
        frames = cls.frames

        async def frames_(self):
            gen = frames(self)
            while True:
                w0, c0 = _pc(), _pt()
                try:
                    item = await gen.__anext__()
                except StopAsyncIteration:
                    return
                emit('h.decode', _pc() - w0, _pt() - c0, ts=int(item.timestamp_ms), h=int(item.data.shape[0]))
                yield item
        cls.frames = frames_

    def p_selectors(m):
        """Event-loop idle: time blocked in select() with a timeout (nothing ready to run: waiting on workers)."""
        for name in ('KqueueSelector', 'PollSelector', 'SelectSelector'):
            cls = getattr(m, name, None)
            if cls is None:
                continue
            sel = cls.select

            def select(self, timeout=None, _sel=sel):
                w0 = _pc()
                r = _sel(self, timeout)
                w = _pc() - w0
                if w > 0.0002:
                    _idle[0] += w
                _idle[1] += 1
                return r
            cls.select = select

    _idle = [0., 0]
    _start = (_pc(), _pt(), time.time())

    def _bye():
        emit('_total', _pc() - _start[0], _pt() - _start[1], idle_ms=round(_idle[0] * 1000, 1), selects=_idle[1])
        _out.flush()
    import atexit
    atexit.register(_bye)
    import signal

    def _term(signum, frame_):
        _bye()
        os._exit(128 + signum)

    PATCHES = {
        'gamst.providers.rtmw_pose': [p_rtmw, p_rtmw_plugin],
        'gamst.providers.face_detect': [p_face],
        'gamst.providers.person_match': [p_match],
        'gamst.providers.model_workers': [p_workers],
        'gamst.providers.person_binding': [p_binding],
        'gamst.providers.pose_exemplar': [p_exemplar],
        'gamst.providers.repetition': [p_repetition],
        'gamst.providers.track_exemplar': [p_track_exemplar],
        'gamst.engine': [p_engine],
        'gamst.inputs': [p_inputs],
        'selectors': [p_selectors],
    }

    class _Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name not in PATCHES:
                return None
            for finder in sys.meta_path:
                if finder is self:
                    continue
                spec = getattr(finder, 'find_spec', lambda *a: None)(name, path, target)
                if spec is not None:
                    break
            else:
                return None
            loader = spec.loader
            exec_module = loader.exec_module

            def exec_patched(module, _exec=exec_module, _name=name):
                _exec(module)
                for patch in PATCHES[_name]:
                    try:
                        patch(module)
                    except Exception as error:      # a missing class: the run goes on unmeasured there
                        _out.write(json.dumps(dict(s='_patch_error', mod=_name, p=patch.__name__, e=repr(error))) + '\n')
            try:
                loader.exec_module = exec_patched
            except Exception:
                return None
            return spec

    if 'selectors' in sys.modules:
        p_selectors(sys.modules['selectors'])
        del PATCHES['selectors']
    sys.meta_path.insert(0, _Finder())

    # a worker ends by SIGTERM / stdin close: flush its totals
    try:
        signal.signal(signal.SIGTERM, _term)
    except Exception:
        pass
