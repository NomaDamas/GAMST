"""Hardware-aware, explicit GAMST role installation and profile generation.

The one setup path of GAMST: ``gamst setup plan|apply``, the MCP ``plan_setup`` /
``apply_setup`` tools and ``gamst recipe setup`` all call :func:`make_plan` and
:func:`apply_plan`. A plan names roles and registry candidates; apply installs exactly
the planned packages, downloads only pinned weights through :func:`download_weight`
(SHA256 and, where pinned, size verified) and writes the shared GAMST profile that
:class:`gamst.profile.ProfileRuntime` and recipes read.

Where packages go is a property of the registry entry, not of the caller:

* a model candidate goes into its registry ``environment``, one virtual environment per
  environment under ``<prefix>/venvs``, and runs there as an isolated ProcessProvider worker;
  the environment also installs the caller's GAMST (:func:`gamst_requirement`);
* what the Pipeline process itself imports (``kind`` "input" / "view" roles and ``in_process``
  candidates, :func:`gamst.crew.registry.runs_in_host`) goes into the running interpreter.

``isolation="current"`` is the explicit alternative: everything into the running interpreter.

Weights live under one root, ``~/.cache/gamst/models/<model>/<file>`` (``GAMST_MODELS`` overrides
the root); see :func:`model_directory`.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

from .. import __version__
from ..profile import default_profile_path
from .diagnostics import Requirement, check as diagnose
from .host_limits import HOST_LIMIT_MODES
from .os_profiles import profile as os_profile
from .registry import GOALS, ROLES, TIERS, Weight, cv2_distributions, runs_in_host, candidate as registry_candidate
from .resources import ResourceCapacity, ResourceRequest

PROFILE_VERSION = 1
DEFAULT_PREFIX = Path.home() / ".local" / "share" / "gamst"
DEFAULT_PROFILE = default_profile_path()
NEWEST_PYTHON = "3.13"      # the newest interpreter the pinned packages (torch 2.8) have wheels for
UV = "uv==0.9.11"           # fetches a managed Python when the machine has none that fits (:func:`_base_python`)
ISOLATION = ("venv", "current")
CURRENT = "current"


class SetupError(RuntimeError):
    """A plan or host cannot be applied without changing its meaning."""


def _run(args, **options):
    command = [str(arg) for arg in args]
    try:
        return subprocess.run(command, check=True, capture_output=True, text=True, **options)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()[-4000:]
        raise SetupError(f"command failed ({error.returncode}): {command[0]}\n{detail}") from error


def _memory_bytes():
    try:
        if platform.system() == "Darwin":
            return int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def _cuda_bytes():
    command = shutil.which("nvidia-smi")
    if not command:
        return 0
    try:
        result = subprocess.run(
            [command, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True, timeout=5,
        )
        sizes = [int(line.strip()) * 1024 ** 2 for line in result.stdout.splitlines() if line.strip()]
        return max(sizes, default=0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def models_root():
    """The one weight root: ``GAMST_MODELS``, else ``~/.cache/gamst/models``."""
    return Path(os.environ.get("GAMST_MODELS") or Path.home() / ".cache" / "gamst" / "models").expanduser().absolute()


def model_directory(model, names, models=None):
    """Directory that holds one model's files: ``<models or the root>/<model>``.

    ``models`` may also be an existing flat directory (an older ``--models DIR``): it is used as it
    is only when it holds every one of ``names`` and the per-model directory does not. Nothing new
    is ever written flat, because names such as ``config.json`` collide across models.
    """
    root = models_root() if models is None else Path(models).expanduser().absolute()
    own = root / model
    if not all((own / name).is_file() for name in names) and names and all((root / name).is_file() for name in names):
        return root
    return own


def gamst_requirement():
    """What a worker environment installs as GAMST: exactly what the caller is running.

    A source checkout is installed in place (editable, so the worker and the caller can never run
    different code); a release or a pinned git install is pinned.
    """
    root = Path(__file__).resolve().parents[2]
    project = root / "pyproject.toml"
    if project.is_file() and re.search(r'^name\s*=\s*"gamst-sdk"', project.read_text(encoding="utf-8"), re.MULTILINE):
        commit = None
        if (root / ".git").exists():
            try:
                commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True, capture_output=True,
                                        text=True, timeout=10).stdout.strip() or None
            except (OSError, subprocess.SubprocessError):
                commit = None
        return {"kind": "checkout", "path": str(root), "commit": commit}
    requirement = "gamst-sdk==" + __version__
    try:
        from importlib import metadata
        distribution = metadata.distribution("gamst-sdk")
        origin = json.loads(distribution.read_text("direct_url.json") or "{}")
        commit = (origin.get("vcs_info") or {}).get("commit_id")
        if distribution.version == __version__ and commit and origin["vcs_info"].get("vcs") == "git":
            requirement = f"gamst-sdk @ git+{origin['url']}@{commit}"
    except (metadata.PackageNotFoundError, KeyError, ValueError):
        pass
    return {"kind": "release", "requirement": requirement}


def detect_hardware():
    """Read host capacity only; never capture media or change host settings."""
    runtime = os_profile()
    accelerator = runtime.accelerator
    vram = _cuda_bytes()
    if accelerator == "cuda-possible":
        accelerator = "cuda" if vram else "cpu"
    if accelerator == "mps":
        tier = "apple-mps"
    elif accelerator == "cuda":
        tier = "cuda-ge80gb" if vram >= 80 * 1024 ** 3 else "cuda-ge24gb" if vram >= 24 * 1024 ** 3 else "cuda-lt24gb"
    else:
        tier = "cpu-only"
    return {
        "os": runtime.os,
        "arch": runtime.arch,
        "python": runtime.python,
        "accelerator": accelerator,
        "tier": tier,
        "ram_bytes": _memory_bytes(),
        "vram_bytes": vram,
        "disk_free_bytes": shutil.disk_usage(Path.home()).free,
    }


ONNX_IDENTITY_PROFILES = ("face.embedding", "body.embedding")     # SCRFD + LVFace, PersonViT / OSNet (ONNX Runtime)


def onnx_device(hardware=None):
    """Where the ONNX identity models (SCRFD, LVFace, PersonViT) run on this host, the same weights everywhere:
    ``{"device", "compute_units", "host"}``. Apple silicon: CoreML on the GPU (``CPUAndGPU``, fp32: on the owner's
    clips its embeddings and decisions were the CPU's, docs/measurements/identity-coreml-2026-11-30.md); an NVIDIA GPU
    (``nvidia-smi`` reports memory): CUDA; otherwise the CPU. ``hardware``: a :func:`detect_hardware` result."""
    host = hardware if hardware is not None else detect_hardware()
    accelerator = host.get("accelerator")
    if accelerator == "mps" or (host.get("os") == "darwin" and host.get("arch") in ("arm64", "aarch64")):
        from ..providers.person_match import COREML_DEFAULT_UNITS
        return {"device": "coreml", "compute_units": COREML_DEFAULT_UNITS, "host": "Apple silicon"}
    if accelerator == "cuda":
        return {"device": "cuda", "compute_units": None, "host": "NVIDIA GPU"}
    return {"device": "cpu", "compute_units": None, "host": f"{host.get('os') or '?'} {host.get('arch') or '?'} without a GPU"}


def _normalize_hardware(value):
    if value is None:
        return detect_hardware()
    if not isinstance(value, dict):
        raise ValueError("hardware must be an object")
    result = dict(value)
    tier = result.get("tier")
    if tier not in TIERS:
        raise ValueError("hardware tier must be one of " + ", ".join(TIERS))
    result.setdefault("accelerator", "mps" if tier == "apple-mps" else "cuda" if tier.startswith("cuda-") else "cpu")
    result.setdefault("os", platform.system().lower())
    result.setdefault("arch", platform.machine().lower())
    result.setdefault("python", platform.python_version())
    for key in ("ram_bytes", "vram_bytes", "disk_free_bytes"):
        result.setdefault(key, 0)
        if type(result[key]) is not int or result[key] < 0:
            raise ValueError(key + " must be a non-negative integer")
    return result


def _parse_override(item):
    if not isinstance(item, str) or "=" not in item:
        raise ValueError("override must have the form role=model")
    role, model = item.split("=", 1)
    if role not in ROLES or not model:
        raise ValueError("unknown override role or empty model: " + role)
    return role, model


def _custom_candidate(role_id, specification):
    if role_id != "vision.detect" or not specification.startswith("custom:"):
        return None
    raw = specification[len("custom:"):]
    path = Path(raw).expanduser()
    if not path.is_absolute() or not path.is_file():
        raise ValueError("custom detection requires an existing absolute checkpoint path")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    candidate = copy.deepcopy(ROLES[role_id].candidates["custom"])
    object.__setattr__(candidate, "weights", (Weight(path.name, path.as_uri(), digest.hexdigest(), path.stat().st_size, "measured local file"),))
    return candidate


def _closure(role_ids):
    selected = set(role_ids)
    pending = list(role_ids)
    while pending:
        role_id = pending.pop()
        if role_id not in ROLES:
            raise ValueError("unknown role: " + role_id)
        for dependency in ROLES[role_id].dependencies:
            if dependency not in selected:
                selected.add(dependency)
                pending.append(dependency)
    return sorted(selected)


def _device(candidate, hardware):
    accelerator = hardware["accelerator"]
    if accelerator in candidate.devices:
        return accelerator
    if "cpu" in candidate.devices:
        return "cpu"
    return accelerator


def _version_tuple(value):
    match = re.match(r"^(\d+)\.(\d+)", str(value))
    return tuple(int(part) for part in match.groups()) if match else (0, 0)


def _environment(role_id, model, isolation):
    """The install environment of one role, decided by the registry (never by a saved plan)."""
    if isolation == CURRENT or runs_in_host(role_id, model):
        return CURRENT
    chosen = registry_candidate(role_id, model)
    return chosen.environment or chosen.id


def _install_entries(roles, isolation):
    """Install entries for planned role selections: one per environment, plus the running interpreter."""
    install = {}
    for role_id, selection in roles.items():
        packages = selection.get("packages") or []
        if not packages:
            continue
        environment = _environment(role_id, selection["model"], isolation)
        current = environment == CURRENT
        entry = install.setdefault(environment, {
            "environment": environment,
            "python": platform.python_version() if current else registry_candidate(role_id, selection["model"]).python,
            "gamst": None if current else gamst_requirement(),
            "packages": [], "roles": [], "models": [],
        })
        for package in packages:
            if package not in entry["packages"]:
                entry["packages"].append(package)
        entry["roles"].append(role_id)
        entry["models"].append(selection["model"])
    return list(install.values())


def make_plan(goals=(), overrides=(), hardware=None, *, roles=None, dependencies=True, isolation="venv"):
    """Resolve goals, dependencies and model overrides without installing anything.

    ``roles`` ({role: model}) selects roles directly, e.g. the parts of a recipe;
    ``dependencies=False`` plans exactly those roles (the recipe composes what a role
    would otherwise pull in). ``isolation`` is ``"venv"`` or ``"current"`` (module docstring).
    """
    if isinstance(goals, str):
        goals = [part for part in goals.split(",") if part]
    if isinstance(overrides, dict):
        overrides = [role + "=" + model for role, model in overrides.items()]
    goals = list(goals)
    if isolation not in ISOLATION:
        raise ValueError("isolation must be one of " + ", ".join(ISOLATION))
    if not goals and not roles:
        raise ValueError("at least one goal is required")
    unknown = set(goals) - set(GOALS)
    if unknown:
        raise ValueError("unknown goals: " + ", ".join(sorted(unknown)))
    parsed_overrides = dict(_parse_override(item) for item in overrides)
    for role_id, model in (roles or {}).items():
        parsed_overrides.setdefault(*_parse_override(role_id + "=" + model))
    role_ids = {role for goal in goals for role in GOALS[goal]} | set(parsed_overrides)
    role_ids = _closure(role_ids) if dependencies else sorted(role_ids)
    host = _normalize_hardware(hardware)
    warnings = []
    roles = {}

    for role_id in role_ids:
        role = ROLES[role_id]
        override = parsed_overrides.get(role_id)
        model = override or role.defaults[host["tier"]]
        custom = _custom_candidate(role_id, model) if override else None
        if custom is not None:
            candidate = custom
            model = "custom"
        else:
            if model not in role.candidates:
                raise ValueError(f"unknown model {model!r} for {role_id}; choose from {', '.join(role.candidates)}")
            candidate = role.candidates[model]
        device = _device(candidate, host)
        diagnostic = diagnose(
            Requirement(python_minor=_version_tuple(candidate.python)[1], accelerator=None),
            python_version=_version_tuple(host["python"]), arch=host["arch"],
            os_name=host["os"], accelerator=host["accelerator"],
        )
        if diagnostic.status == "incompatible" and (isolation == CURRENT or runs_in_host(role_id, model)):
            warnings.append(f"{role_id}: {model} requires Python {candidate.python} or newer; host has {host['python']}")
        if device not in candidate.devices:
            warnings.append(f"{role_id}: {model} does not support {host['accelerator']}; supported devices: {', '.join(candidate.devices)}")
        if host["accelerator"] == "cuda" and candidate.min_vram_bytes > host["vram_bytes"]:
            warnings.append(f"{role_id}: {model} requires at least {candidate.min_vram_bytes / 1024 ** 3:g} GiB VRAM; detected {host['vram_bytes'] / 1024 ** 3:g} GiB")
        if model == "qwen3.5.9b" and host["accelerator"] != "cuda":
            warnings.append("vision.semantic_scene: Qwen3.5-9B requires CUDA with at least 24 GiB VRAM")
        if not candidate.automatic:
            warnings.append(f"{role_id}: {model} needs its documented manual preparation; apply will refuse an incomplete bundle")
        if "non-commercial" in candidate.license.lower():
            warnings.append(f"{role_id}: {model} is for non-commercial use only: {candidate.license}")
        if any(weight.sha256 is None or weight.url is None for weight in candidate.weights):
            warnings.append(f"{role_id}: {model} has unpinned weights or no source URL; apply requires pinned downloadable files")
        if role.capture_fps:
            warnings.append(f"{role_id}: tossed-coin rotation requires >= {role.capture_fps} fps capture; about 240 fps is recommended for 36-40 turns/s")

        selection = candidate.as_dict()
        device_models = {"qwen3.asr_1_7b", "nemotron3", "video_depth.large", "factorizephys", "smolvlm.500m"}
        if "device" in selection["config"] or model in device_models:
            selection["config"]["device"] = device
        if selection.get("provider_profile") == "rtmw.pose":    # ONNX Runtime's names, not torch's
            selection["config"]["device"] = "coreml" if onnx_device(host)["device"] == "coreml" else "auto"
        selection.update({"model": model, "role": role_id})
        if selection.get("provider_profile") in ONNX_IDENTITY_PROFILES:
            # not written into the config: the run chooses again on its own host (perception_parts.identity_device)
            selection["runs_on"] = onnx_device(host)
        roles[role_id] = selection

    ram = sum(item["resources"]["ram_bytes"] for item in roles.values())
    vram = sum(item["resources"]["vram_bytes"] for item in roles.values())
    disk = sum(item["resources"]["disk_bytes"] + sum(weight["size_bytes"] for weight in item["weights"]) for item in roles.values())
    ResourceCapacity(ram_bytes=host["ram_bytes"], vram_bytes=host["vram_bytes"])
    ResourceRequest(ram_bytes=ram, vram_bytes=vram)
    if host["ram_bytes"] and ram > host["ram_bytes"]:
        warnings.append(f"plan reserves {ram / 1024 ** 3:.1f} GiB RAM, above detected {host['ram_bytes'] / 1024 ** 3:.1f} GiB")
    if host["accelerator"] == "cuda" and host["vram_bytes"] and vram > host["vram_bytes"]:
        warnings.append(f"plan reserves {vram / 1024 ** 3:.1f} GiB VRAM, above detected {host['vram_bytes'] / 1024 ** 3:.1f} GiB")
    if host["disk_free_bytes"] and disk > host["disk_free_bytes"]:
        warnings.append(f"plan needs about {disk / 1024 ** 3:.1f} GiB disk, above available {host['disk_free_bytes'] / 1024 ** 3:.1f} GiB")
    install = _install_entries(roles, isolation)
    for entry in install:
        mixed = cv2_distributions(entry["packages"])
        if len(mixed) > 1:
            warnings.append(f"environment {entry['environment']} would hold {' and '.join(sorted(mixed))}, which overwrite each "
                            "other's cv2 files; plan with isolation venv to keep them apart")
    if "accounting" not in HOST_LIMIT_MODES:
        raise AssertionError("accounting host-limit mode disappeared")
    return {
        "version": PROFILE_VERSION,
        "hardware": host,
        "goals": goals,
        "isolation": isolation,
        "roles": roles,
        "install": install,
        "totals": {"ram_bytes": ram, "vram_bytes": vram, "disk_bytes": disk},
        "warnings": list(dict.fromkeys(warnings)),
        "host_limits": "accounting; setup does not claim cgroup or OS enforcement",
    }


def _validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("version") != PROFILE_VERSION:
        raise SetupError("plan must be a version 1 object")
    if not isinstance(plan.get("roles"), dict) or not plan["roles"]:
        raise SetupError("plan has no roles")
    isolation = plan.get("isolation", "venv")
    if isolation not in ISOLATION:
        raise SetupError("plan isolation must be one of " + ", ".join(ISOLATION))
    host = _normalize_hardware(plan.get("hardware"))
    for role_id, selection in plan["roles"].items():
        if role_id not in ROLES or not isinstance(selection, dict):
            raise SetupError("plan contains an unknown role")
        model = selection.get("model")
        if model not in ROLES[role_id].candidates:
            raise SetupError(f"plan contains unknown model {model!r} for {role_id}")
        candidate = ROLES[role_id].candidates[model]
        if model != "custom" and selection.get("packages") != list(candidate.packages):
            raise SetupError(f"planned packages differ from the registry for {role_id}")
        declared = candidate.as_dict()
        for key in ("provider_profile", "environment", "python", "source", "in_process"):
            if selection.get(key) != declared[key]:
                raise SetupError(f"planned {key} differs from the registry for {role_id}")
        if model != "custom" and selection.get("weights") != [weight.as_dict() for weight in candidate.weights]:
            raise SetupError(f"planned weights differ from the registry for {role_id}")
        if not candidate.automatic:
            raise SetupError(f"{role_id}: {model} requires documented manual preparation, not automatic apply")
        for weight in candidate.weights:
            if not weight.url or not weight.sha256:
                raise SetupError(f"{role_id}: {model} has no complete pinned download; provision it explicitly")
        # A worker environment brings its own interpreter (_base_python); only what runs in this one is bound to it.
        if (isolation == CURRENT or runs_in_host(role_id, model)) and \
                _version_tuple(host["python"]) < _version_tuple(candidate.python):
            raise SetupError(f"{role_id}: Python {candidate.python}+ is required")
    install = plan.get("install")
    if not isinstance(install, list) or any(not isinstance(entry, dict) for entry in install):
        raise SetupError("plan has no install environments")
    gamst = gamst_requirement()
    for entry in install:
        if entry.get("environment") == CURRENT:
            # The packages land in the running interpreter; the plan must have been made for it.
            if entry.get("python") != platform.python_version():
                raise SetupError("plan installs into a different interpreter than this one")
        elif entry.get("gamst") != gamst:
            raise SetupError(f"plan was made for another GAMST ({entry.get('gamst')}); this one is {gamst}. Make a new plan")
    if install != _install_entries(plan["roles"], isolation):
        raise SetupError("planned install environments differ from the selected roles")
    return plan


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verified_file(path, expected):
    """``path`` if it exists and matches its pinned SHA256; SetupError otherwise (run setup)."""
    path = Path(path)
    if not path.is_file():
        raise SetupError(f"missing {path}; run gamst setup (or gamst recipe setup <recipe>)")
    actual = _sha256(path)
    if actual != expected:
        raise SetupError(f"{path}: sha256 mismatch (expected {expected}, got {actual})")
    return path


def _copy(source, output):
    """Copy a stream; its sha256 and size."""
    digest, size = hashlib.sha256(), 0
    while True:
        block = source.read(1024 * 1024)
        if not block:
            return digest.hexdigest(), size
        output.write(block)
        digest.update(block)
        size += len(block)


def _unpack(archive, member, output):
    """Copy the one file called ``member`` out of a zip, wherever it lies in it; nothing else is read or written."""
    try:
        with zipfile.ZipFile(archive) as packed:
            found = [item for item in packed.infolist() if item.filename.rsplit("/", 1)[-1] == member]
            if len(found) != 1:
                raise SetupError(f"expected one {member} in the downloaded zip, found {len(found)}")
            with packed.open(found[0]) as source, output.open("wb") as target:
                return _copy(source, target)
    except zipfile.BadZipFile as error:
        raise SetupError(f"the download that should hold {member} is not a zip (the host may have answered with a web "
                         "page, e.g. a Google Drive quota notice); try again later") from error


def _tls():
    """Certificates for downloads: certifi, else the copy inside pip (python.org's macOS Python finds none by itself)."""
    for name in ("certifi", "pip._vendor.certifi"):
        try:
            return ssl.create_default_context(cafile=importlib.import_module(name).where())
        except (ImportError, OSError):
            continue
    return ssl.create_default_context()


def download_weight(weight, destination):
    """Atomically download one file, refusing every digest or size mismatch. With ``member`` the URL is a zip: that file
    is unpacked from it, its digest is the pinned one, and the zip is removed."""
    destination = Path(destination)
    expected = weight.get("sha256")
    url = weight.get("url")
    if not expected or not re.fullmatch(r"[0-9a-f]{64}", expected) or not url:
        raise SetupError("a pinned URL and lowercase SHA256 are required")
    name = weight.get("name")
    if not isinstance(name, str) or Path(name).name != name:
        raise SetupError("weight name must be a plain filename")
    if destination.exists():
        actual = _sha256(destination)
        if actual != expected:
            raise SetupError(f"{name}: existing file sha256 mismatch (expected {expected}, got {actual})")
        return {"name": name, "path": str(destination), "sha256": actual, "bytes": destination.stat().st_size, "cached": True}
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".partial")
    temporary.unlink(missing_ok=True)
    member = weight.get("member")
    archive = destination.with_name(destination.name + ".zip.partial")
    try:
        context = _tls()
        try:
            with urllib.request.urlopen(url, timeout=120, context=context) as response, \
                    (archive if member else temporary).open("wb") as output:
                actual, size = _copy(response, output)
        except urllib.error.URLError as error:
            raise SetupError(f"{name}: could not download {url}: {error}") from error
        if member:
            actual, size = _unpack(archive, member, temporary)
        expected_size = weight.get("size_bytes")
        if weight.get("size_source") == "pinned source bytes" and size != expected_size:
            raise SetupError(f"{name}: expected {expected_size} bytes, got {size}")
        if actual != expected:
            raise SetupError(f"{name}: sha256 mismatch (expected {expected}, got {actual})")
        temporary.replace(destination)
        return {"name": name, "path": str(destination), "sha256": actual, "bytes": size, "cached": False}
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    finally:
        archive.unlink(missing_ok=True)


def _venv_python(target):
    return target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _base_python(required, prefix):
    """An interpreter for a worker environment, ``required`` .. :data:`NEWEST_PYTHON`: this one, one on the PATH, else a
    managed Python that uv downloads into ``<prefix>/pythons`` (uv itself: the one on the PATH, else installed into
    ``<prefix>/tools/uv``)."""
    low, high = _version_tuple(required), _version_tuple(NEWEST_PYTHON)
    if low <= _version_tuple(platform.python_version()) <= high:
        return sys.executable
    for minor in range(low[1], high[1] + 1):
        found = shutil.which(f"python3.{minor}")
        if found:
            return found
    uv = shutil.which("uv")
    if not uv:
        tools = prefix / "tools" / "uv"
        uv = tools / ("Scripts/uv.exe" if os.name == "nt" else "bin/uv")
        if not uv.is_file():
            _run([sys.executable, "-m", "venv", tools])
            _run([_venv_python(tools), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", UV])
    environment = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(prefix / "pythons"), UV_PYTHON_PREFERENCE="only-managed",
                       UV_PYTHON_INSTALL_BIN="0")
    _run([uv, "python", "install", required], env=environment)
    return _run([uv, "python", "find", "--no-project", required], env=environment).stdout.strip()


def _exported(candidate, weights, directory, prefix):
    """The ONNX file of a candidate whose authors publish a PyTorch checkpoint (:class:`gamst.crew.registry.Export`).

    The torch environment (about 1 GB) and the checkpoint are needed only here and are removed; the note beside the file
    records its digest and what it was made from, so a later setup verifies it and converts nothing again."""
    export = candidate.export
    output = directory / export.output
    note = output.with_name(output.name + ".export.json")
    made_from = {weight["name"]: weight["sha256"] for weight in weights}
    if output.exists():
        recorded = json.loads(note.read_text(encoding="utf-8")) if note.is_file() else {}
        actual = _sha256(output)
        if recorded.get("made_from") != made_from or recorded.get("sha256") != actual:
            raise SetupError(f"{output}: not the file setup converted from the pinned checkpoint; move it away and run setup again")
        return {"name": output.name, "path": str(output), "sha256": actual, "bytes": output.stat().st_size, "cached": True}
    directory.mkdir(parents=True, exist_ok=True)
    prefix.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="export-", dir=prefix) as work:
        work = Path(work)
        files = {weight["name"]: download_weight(weight, work / weight["name"])["path"] for weight in weights}
        _run([_base_python(candidate.python, prefix), "-m", "venv", work / "venv"])
        python = _venv_python(work / "venv")
        _run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", *export.packages])
        script = Path(__file__).resolve().parents[1] / "providers" / export.script
        # -I: the script needs torch only; gamst/providers must not shadow installed packages
        printed = _run([python, "-I", script, files[export.source], files[export.checkpoint], work / output.name]).stdout
        result = json.loads(printed.strip().splitlines()[-1])
        difference = result.get("max_abs_diff")
        if difference is None or not difference <= export.tolerance:
            raise SetupError(f"{output.name}: the converted model differs from PyTorch by {difference} (allowed {export.tolerance})")
        actual = _sha256(work / output.name)
        partial = output.with_name(output.name + ".partial")
        shutil.move(work / output.name, partial)
        note.write_text(json.dumps({"sha256": actual, "made_from": made_from, "max_abs_diff": difference,
                                    "packages": list(export.packages)}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        partial.replace(output)
    return {"name": output.name, "path": str(output), "sha256": actual, "bytes": output.stat().st_size, "cached": False}


def _install_current(entry):
    """Install planned requirements into the running interpreter."""
    packages = list(entry["packages"])
    if any(not isinstance(package, str) or package.startswith("-") or "\n" in package for package in packages):
        raise SetupError("unsafe package requirement")
    _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *packages])
    return sys.executable, "installed"


def _install_environment(entry, prefix):
    if entry["environment"] == CURRENT:
        return _install_current(entry)
    environment = entry["environment"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", environment):
        raise SetupError("unsafe environment name")
    expected_packages = list(entry["packages"])
    if any(not isinstance(package, str) or package.startswith("-") or "\n" in package for package in expected_packages):
        raise SetupError("unsafe package requirement")
    target = prefix / "venvs" / environment
    python = _venv_python(target)
    marker = target / ".gamst-crew-install.json"
    gamst = entry["gamst"]
    # A checkout is installed in place, so a new commit needs no reinstall.
    base = ["-e", gamst["path"]] if gamst["kind"] == "checkout" else [gamst["requirement"]]
    desired = {"packages": expected_packages, "gamst": base}
    if marker.exists() and json.loads(marker.read_text()) == desired and python.is_file():
        return str(python), "cached"
    if not python.is_file():
        _run([_base_python(entry["python"], prefix), "-m", "venv", target])
    _run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *base, *expected_packages])
    marker.write_text(json.dumps(desired, sort_keys=True), encoding="utf-8")
    return str(python), "installed"


def _install_source(source, prefix, model):
    if not source:
        return None
    if set(source) != {"url", "revision"} or not re.fullmatch(r"[0-9a-f]{40}", source["revision"]):
        raise SetupError("source requires a URL and full pinned revision")
    target = prefix / "sources" / model
    if target.exists():
        if not (target / ".git").is_dir():
            raise SetupError(f"source directory exists but is not a checkout: {target}")
        actual = subprocess.check_output(["git", "-C", str(target), "rev-parse", "HEAD"], text=True).strip()
        if actual != source["revision"]:
            raise SetupError(f"existing {model} checkout is not at the planned revision")
        return str(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    _run(["git", "clone", "--no-checkout", source["url"], target])
    try:
        _run(["git", "-C", target, "checkout", "--detach", source["revision"]])
    except BaseException:
        shutil.rmtree(target)
        raise
    return str(target)


def _role_config(selection, weight_paths, source_dir):
    model = selection["model"]
    config = copy.deepcopy(selection.get("config") or {})
    first = next(iter(weight_paths), None)
    if model.startswith("rfdetr.") or model == "custom":
        config.update(path=first["path"], sha256=first["sha256"])
    elif model.startswith("yoloe."):
        checkpoint = next(item for item in weight_paths if item["name"].startswith("yoloe-"))
        encoder = next(item for item in weight_paths if item["name"] == "mobileclip2_b.ts")
        config.update(checkpoint_path=checkpoint["path"], checkpoint_sha256=checkpoint["sha256"],
                      encoder_path=encoder["path"], encoder_sha256=encoder["sha256"],
                      runtime_root=str(Path(checkpoint["path"]).parent))
    elif model.startswith("rtmw."):
        pose = next(item for item in weight_paths if item["name"] == "end2end.onnx")
        detector = next(item for item in weight_paths if item["name"] == "yolox_m_humanart.onnx")
        config.update(path=pose["path"], sha256=pose["sha256"], det_path=detector["path"], det_sha256=detector["sha256"])
    elif model.startswith(("yolo26.", "siglip.", "tracknetv3.", "personvit.", "osnet.")):       # one file
        config.update(path=first["path"], sha256=first["sha256"])
    elif model.startswith("ppocr."):
        detector = next(item for item in weight_paths if "_det_" in item["name"])
        recogniser = next(item for item in weight_paths if "_rec_" in item["name"])
        config.update(det_path=detector["path"], det_sha256=detector["sha256"], rec_path=recogniser["path"],
                      rec_sha256=recogniser["sha256"])
    elif model.startswith("mediapipe.") or model in ("silero.vad", "yamnet", "depth_anything_v2.small"):
        config.update(path=first["path"], sha256=first["sha256"])
    elif (selection.get("config") or {}).get("backend") in ("sherpa-zipformer", "voxtral-mlx"):
        files = {item["name"]: item["sha256"] for item in weight_paths}
        main = max(weight_paths, key=lambda item: item.get("bytes") or 0)
        config.update(path=str(Path(first["path"]).parent), files=files, sha256=main["sha256"])
    elif model == "faster_whisper.align_large_v3_turbo":
        weights = next(item for item in weight_paths if item["name"] == "model.bin")
        config.update(model_path=str(Path(weights["path"]).parent), sha256=weights["sha256"])
    elif model.startswith("lvface.") and any(item["name"] == "det_10g.onnx" for item in weight_paths):
        face = next(item for item in weight_paths if item["name"].startswith("LVFace-"))
        detector = next(item for item in weight_paths if item["name"] == "det_10g.onnx")
        config.update(path=face["path"], sha256=face["sha256"], detector_path=detector["path"],
                      detector_sha256=detector["sha256"])
    elif model.startswith(("sherpa.", "lvface.")):
        config.update(path=first["path"], sha256=first["sha256"])
    elif model == "faster_whisper.small":
        config["model_path"] = str(Path(first["path"]).parent)
    elif model == "qwen3.asr_1_7b.transformers":
        files = {item["name"]: item["sha256"] for item in weight_paths}
        config.update(model_path=str(Path(first["path"]).parent), files=files,
                      sha256=files["model-00001-of-00002.safetensors"])
    elif model == "qwen3.forced_aligner_0_6b":
        weights = next(item for item in weight_paths if item["name"] == "model.safetensors")
        config.update(path=str(Path(weights["path"]).parent), sha256=weights["sha256"])
    elif model in ("nemotron3", "sortformer.v2_1", "diarizen.large_s80_v2", "pyannote.community1"):
        # The bundle directory (a weight named "plda/plda.npz" lies two levels below it); the loader verifies its files.
        config["path"] = str(Path(first["path"]).parents[len(Path(first["name"]).parts) - 1])
    elif model == "video_depth.large":
        config.update(path=first["path"], sha256=first["sha256"], source_dir=source_dir)
    elif model == "ps4.bsrnn_real":
        # The publisher's directory: inference.py (the network, pinned) next to the checkpoint.
        weights = next(item for item in weight_paths if item["name"] == "checkpoint_epoch037.pt")
        config.update(directory=str(Path(weights["path"]).parent), sha256=weights["sha256"])
    elif model.startswith("efficienttam."):
        config.update(checkpoint_path=first["path"], checkpoint_sha256=first["sha256"], source_dir=source_dir,
                      runtime_root=str(Path(first["path"]).parent / "runtime"))
    elif model.startswith("lightasd."):
        config.update(checkpoint_path=first["path"], sha256=first["sha256"], source_dir=source_dir)
    elif model == "factorizephys":
        config.update(checkpoint_path=first["path"], checkpoint_sha256=first["sha256"], source_dir=source_dir)
    return config


def weights_directory(model, weights, models_dir, bundle=False):
    """Where apply keeps one model's files: its own directory, or an existing flat one that verifies.

    A ``bundle`` (its loader reads the whole directory) always gets its own.
    """
    names = [weight["name"] for weight in weights]
    directory = model_directory(model, names, models_dir)
    own = (models_root() if models_dir is None else Path(models_dir).expanduser().absolute()) / model
    if bundle:
        return own
    if directory != own and any(_sha256(directory / weight["name"]) != weight["sha256"] for weight in weights):
        return own  # another model's file under the same name
    return directory


def apply_plan(plan, *, prefix=None, profile_path=None, models_dir=None):
    """Apply exactly a validated plan and atomically write the shared GAMST profile.

    ``models_dir`` replaces the weight root; a flat directory that already holds a model's verified
    files is read in place, never moved and never written to.
    """
    _validate_plan(plan)
    isolation = plan.get("isolation", "venv")
    prefix = Path(prefix or DEFAULT_PREFIX).expanduser().absolute()
    profile_path = Path(profile_path or default_profile_path()).expanduser().absolute()
    prefix.mkdir(parents=True, exist_ok=True)
    pythons = {}
    environments = []
    for entry in plan.get("install", []):
        python, status = _install_environment(entry, prefix)
        pythons[entry["environment"]] = python
        environments.append({"environment": entry["environment"], "python": python, "status": status})

    profile_roles = {}
    artifacts = []
    for role_id, selection in plan["roles"].items():
        model = selection["model"]
        downloaded = []
        weights = selection.get("weights", [])
        chosen = registry_candidate(role_id, model)
        directory = weights_directory(model, weights, models_dir, chosen.bundle or chosen.export is not None) \
            if weights else None
        if chosen.export is not None:
            result = _exported(chosen, weights, directory, prefix)
            downloaded.append(result)
            artifacts.append(result)
        for weight in weights if chosen.export is None else ():
            result = download_weight(weight, directory / weight["name"])
            downloaded.append(result)
            artifacts.append(result)
        source_dir = _install_source(selection.get("source"), prefix, model.replace(".", "-"))
        config = _role_config(selection, downloaded, source_dir)
        profile_roles[role_id] = {
            "model": model,
            "provider_profile": selection.get("provider_profile"),
            "python": pythons.get(_environment(role_id, model, isolation)),
            "config": config,
        }

    existing = {"version": PROFILE_VERSION, "hardware": plan["hardware"], "roles": {}}
    if profile_path.exists():
        value = json.loads(profile_path.read_text(encoding="utf-8"))
        if value.get("version") != PROFILE_VERSION or not isinstance(value.get("roles"), dict):
            raise SetupError("existing profile is not a version 1 GAMST profile")
        existing = value
    existing["hardware"] = plan["hardware"]
    existing["roles"].update(profile_roles)
    # every candidate set up is kept by name too, so a recipe that names another candidate of a role (a stack, a
    # realtime fallback) finds it after a later setup made a different one the role's default (recipes.installed)
    existing.setdefault("candidates", {}).update({entry["model"]: entry for entry in profile_roles.values()})
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = profile_path.with_name(profile_path.name + ".tmp")
    temporary.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(profile_path)
    return {"profile": str(profile_path), "prefix": str(prefix), "roles": profile_roles,
            "environments": environments, "artifacts": artifacts}


def format_plan(plan):
    lines = [f"Hardware: {plan['hardware']['tier']} ({plan['hardware']['accelerator']})", "Roles:"]
    for role_id, selection in plan["roles"].items():
        lines.append(f"  {role_id}: {selection['model']} [{selection.get('provider_profile') or 'direct GAMST adapter'}]")
    if plan["install"]:
        lines.append("Install:")
        for entry in plan["install"]:
            if entry["environment"] == CURRENT:
                where = f"this interpreter (Python {entry['python']})"
            else:
                gamst = entry["gamst"]
                where = f"{entry['environment']} (Python {entry['python']}+, GAMST {gamst.get('path') or gamst['requirement']})"
            lines.append(f"  {where}: {', '.join(entry['packages'])}")
    totals = plan["totals"]
    lines.append("Totals (planning reservations):")
    lines.append(f"  disk {totals['disk_bytes'] / 1024 ** 3:.2f} GiB; RAM {totals['ram_bytes'] / 1024 ** 3:.2f} GiB; VRAM {totals['vram_bytes'] / 1024 ** 3:.2f} GiB")
    if plan["warnings"]:
        lines.append("Warnings:")
        lines.extend("  - " + warning for warning in plan["warnings"])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gamst setup", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)
    plan_parser = subparsers.add_parser("plan", help="select roles and show the explicit install plan")
    plan_parser.add_argument("--goals", required=True, help="comma-separated goals: " + ", ".join(GOALS))
    plan_parser.add_argument("--override", action="append", default=[], metavar="ROLE=MODEL")
    plan_parser.add_argument("--isolation", choices=ISOLATION, default="venv",
                             help="venv: one environment per model (default); current: everything into this interpreter")
    plan_parser.add_argument("--json", action="store_true")
    apply_parser = subparsers.add_parser("apply", help="install only a saved plan")
    apply_parser.add_argument("plan", type=Path)
    apply_parser.add_argument("--prefix", type=Path)
    apply_parser.add_argument("--profile", type=Path)
    apply_parser.add_argument("--models", type=Path, help="weight root (default GAMST_MODELS or ~/.cache/gamst/models)")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            plan = make_plan(args.goals, args.override, isolation=args.isolation)
            print(json.dumps(plan, indent=2) if args.json else format_plan(plan))
        else:
            result = apply_plan(json.loads(args.plan.read_text(encoding="utf-8")), prefix=args.prefix, profile_path=args.profile,
                                models_dir=args.models)
            from ..media_tools import install as install_media_tools
            result["media_tools"] = install_media_tools()
            print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, SetupError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        print(f"setup: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
