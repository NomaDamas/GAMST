"""Run a model the fastest way this machine allows, with the same weights: device, precision and engine chosen at load.

GAMST never trades a model for a weaker one to gain speed (the owner's rule); it makes the chosen model faster where
the hardware allows. A model's config may say ``"device": "auto"``, ``"precision": "auto"``, ``"engine": "auto"``
(the default of the sports models); :func:`plan` resolves them on the machine the worker runs on:

=============================  ==========  =========  ==============================================================
machine                        device      precision  engine (what the model supports, best first)
=============================  ==========  =========  ==============================================================
NVIDIA GPU with TensorRT       cuda        fp16       ``tensorrt`` (built once per GPU and cached), else ``compile``
NVIDIA GPU                     cuda        fp16       ``compile`` (CUDA graphs / TorchScript), else ``torch``
Apple silicon                  mps         fp32       ``torch`` (fp16 only where a model was measured with it)
CPU                            cpu         fp32       ``torch``
=============================  ==========  =========  ==============================================================

An explicit value is honoured and refused when the machine cannot do it (``"device": "cuda"`` without a GPU). The
resolved plan goes into the model's version string and its records, so every run says how its models ran.
"""
from __future__ import annotations

import functools
import os
import re

DEVICES = ('auto', 'cuda', 'mps', 'cpu')
PRECISIONS = ('auto', 'fp16', 'fp32')
ENGINES = ('auto', 'tensorrt', 'compile', 'torch')


@functools.lru_cache(maxsize=1)
def hardware():
    """What this interpreter can use: device kinds, the GPU's name, and whether TensorRT imports."""
    found = dict(cuda=False, mps=False, gpu=None, capability=None, tensorrt=False)
    try:
        import torch
    except ImportError:
        return found
    if torch.cuda.is_available():
        found.update(cuda=True, gpu=torch.cuda.get_device_name(0),
                     capability='.'.join(map(str, torch.cuda.get_device_capability(0))))
        try:
            import tensorrt  # noqa: F401
            found['tensorrt'] = True
        except ImportError:
            pass
    elif getattr(torch.backends, 'mps', None) is not None and torch.backends.mps.is_available():
        found['mps'] = True
    return found


def plan(device='auto', precision='auto', engine='auto', *, engines=('torch',), fp16_on=('cuda',), found=None):
    """The resolved ``{device, precision, engine, label}`` for a model that supports ``engines`` (best first) and runs
    in half precision on the devices in ``fp16_on``."""
    for name, value, allowed in (('device', device, DEVICES), ('precision', precision, PRECISIONS),
                                 ('engine', engine, ENGINES)):
        if value not in allowed:
            raise ValueError(f'{name} is one of {allowed}, not {value!r}')
    found = hardware() if found is None else found
    if device == 'auto':
        device = 'cuda' if found['cuda'] else 'mps' if found['mps'] else 'cpu'
    elif device in ('cuda', 'mps') and not found[device]:
        raise ValueError(f'device {device} is not available on this machine')
    if precision == 'auto':
        precision = 'fp16' if device in fp16_on else 'fp32'
    elif precision == 'fp16' and device == 'cpu':
        raise ValueError('fp16 runs on a GPU (cuda or mps), not on the CPU')
    usable = [name for name in engines if name == 'torch' or device == 'cuda' and (
        name == 'compile' or name == 'tensorrt' and found['tensorrt'])]
    if engine == 'auto':
        engine = usable[0] if usable else 'torch'
    elif engine not in usable:
        raise ValueError(f'engine {engine} is not usable here for this model (usable: {usable or ["torch"]})')
    label = f"{device}{'/' + found['gpu'] if device == 'cuda' and found['gpu'] else ''} {precision} {engine}"
    return dict(device=device, precision=precision, engine=engine, label=label)


def engine_dir(weights, plan_):
    """Where a built engine for these weights on this GPU is cached: next to the weights, per GPU and engine."""
    found = hardware()
    gpu = re.sub(r'[^A-Za-z0-9]+', '-', found.get('gpu') or 'cpu').strip('-').lower()
    folder = os.path.join(os.path.dirname(os.path.abspath(weights)), 'engines', f"{gpu}-{plan_['engine']}-{plan_['precision']}")
    os.makedirs(folder, exist_ok=True)
    return folder
