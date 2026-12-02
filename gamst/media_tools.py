"""Where GAMST finds ffmpeg and ffprobe: the PATH, else the copy that setup downloaded.

They read the sound of a video file and write H.264. ``gamst recipe setup`` and ``gamst setup apply`` call
:func:`install`; it downloads the pinned static builds (:data:`gamst.crew.registry.MEDIA_TOOLS`) only when the machine
has none, into ``~/.local/share/gamst/tools/ffmpeg`` (``GAMST_TOOLS`` replaces that folder). A run never downloads.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil

NAMES = ('ffmpeg', 'ffprobe')


def folder():
    return Path(os.environ.get('GAMST_TOOLS') or Path.home() / '.local' / 'share' / 'gamst' / 'tools' / 'ffmpeg').expanduser()


def find(name):
    """The program's path, or None."""
    own = folder() / (name + ('.exe' if os.name == 'nt' else ''))
    return shutil.which(name) or (str(own) if own.is_file() else None)


def install():
    """Download what :func:`find` does not find; ``{name: path or None}`` (None: no pinned build for this machine)."""
    from .crew.registry import FFMPEG_STATIC, MEDIA_TOOLS
    from .crew.setup import download_weight
    arch = platform.machine().lower()
    arch = {'aarch64': 'arm64', 'amd64': 'x86_64'}.get(arch, arch)
    builds = MEDIA_TOOLS.get((platform.system().lower(), arch), {})
    for name in NAMES:
        if find(name) is None and name in builds:
            file, sha256, size = builds[name]
            target = folder() / (name + ('.exe' if os.name == 'nt' else ''))
            download_weight(dict(name=target.name, url=FFMPEG_STATIC + file, sha256=sha256, size_bytes=size,
                                 size_source='pinned source bytes'), target)
            target.chmod(0o755)
    return {name: find(name) for name in NAMES}
