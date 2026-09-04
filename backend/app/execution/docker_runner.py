"""The ONLY module in this backend that imports the Docker SDK
(docs/phase-5-design.md §1). Nothing here is reachable from an agent tool
directly - only app/execution/worker.py calls into this module, and only
after app/services/experiment_runs.py has already re-validated everything
server-side (docs/experiment-security.md §6).

Concrete container configuration matches docs/experiment-security.md §5:
non-root user, read-only rootfs, no privileged mode, no docker.sock
mount, capabilities dropped, network disabled by default, hard resource
limits, and a wall-clock watchdog independent of Docker's own timeout
handling.
"""

import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import docker
from docker.errors import DockerException, NotFound
from docker.types import DeviceRequest

from app.logging_config import get_logger

logger = get_logger(__name__)

SANDBOX_DIR = Path(__file__).resolve().parent.parent.parent / "sandbox"
IMAGE_TAG = "research-copilot-sandbox:py311"
PIDS_LIMIT = 256
STOP_GRACE_SECONDS = 10

_client_lock = threading.Lock()
_client: docker.DockerClient | None = None

_gpu_lock = threading.Lock()
_gpu_probe_result: tuple[bool, str] | None = None


def get_client() -> docker.DockerClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = docker.from_env()
        return _client


def docker_available() -> tuple[bool, str]:
    """A cheap reachability probe - used at backend startup and by
    /security-status, never assumed."""
    try:
        get_client().ping()
        return True, ""
    except DockerException as exc:
        return False, str(exc)


def ensure_image_built() -> None:
    """Idempotent: builds the fixed sandbox image once if it doesn't
    already exist. Never rebuilds silently on every startup (expensive) -
    only when the tag is missing."""
    client = get_client()
    try:
        client.images.get(IMAGE_TAG)
        return
    except NotFound:
        pass
    logger.info("Building sandbox image %s from %s", IMAGE_TAG, SANDBOX_DIR)
    client.images.build(path=str(SANDBOX_DIR), tag=IMAGE_TAG, rm=True)
    logger.info("Sandbox image %s built", IMAGE_TAG)


def gpu_available() -> tuple[bool, str]:
    """Real capability probe (docs/phase-5-design.md §12): actually try to
    start a trivial container requesting a GPU device. Cached after the
    first call - never re-probed per run. Never assumed True from the
    host having an NVIDIA driver; Docker Desktop's GPU passthrough is a
    separate, unverified layer."""
    global _gpu_probe_result
    with _gpu_lock:
        if _gpu_probe_result is not None:
            return _gpu_probe_result
        client = get_client()
        try:
            client.containers.run(
                IMAGE_TAG,
                "true",
                device_requests=[DeviceRequest(count=1, capabilities=[["gpu"]])],
                remove=True,
                network_mode="none",
            )
            _gpu_probe_result = (True, "")
        except Exception as exc:  # noqa: BLE001 - any failure means "not available"
            _gpu_probe_result = (False, str(exc))
        return _gpu_probe_result


@dataclass
class ResourceLimits:
    cpu: float = 1.0
    memory_gb: float = 2.0
    gpu: int = 0
    timeout_minutes: int = 10


@dataclass
class RunSpec:
    run_ref: str
    code: str
    dataset_mounts: dict[str, str] = field(default_factory=dict)  # host_path -> "/sandbox/input/<ref>"
    resources: ResourceLimits = field(default_factory=ResourceLimits)
    network_enabled: bool = False
    host_output_dir: Path = field(default_factory=Path)
    host_code_dir: Path = field(default_factory=Path)


@dataclass
class RunOutcome:
    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    peak_memory_mb: float | None
    wall_seconds: float
    container_id: str | None


def _write_code_file(spec: RunSpec) -> Path:
    spec.host_code_dir.mkdir(parents=True, exist_ok=True)
    code_path = spec.host_code_dir / "experiment.py"
    code_path.write_text(spec.code, encoding="utf-8")
    return code_path


def start_container(spec: RunSpec) -> str:
    """Creates and starts (but does not wait on) the sandbox container.
    Returns the Docker container id."""
    client = get_client()
    ensure_image_built()
    _write_code_file(spec)
    spec.host_output_dir.mkdir(parents=True, exist_ok=True)

    binds = {
        str(spec.host_code_dir.resolve()): {"bind": "/sandbox/code", "mode": "ro"},
        str(spec.host_output_dir.resolve()): {"bind": "/sandbox/output", "mode": "rw"},
    }
    for host_path, container_path in spec.dataset_mounts.items():
        binds[str(Path(host_path).resolve())] = {"bind": container_path, "mode": "ro"}

    device_requests = []
    if spec.resources.gpu > 0:
        device_requests = [DeviceRequest(count=spec.resources.gpu, capabilities=[["gpu"]])]

    container = client.containers.run(
        IMAGE_TAG,
        ["python", "/sandbox/code/experiment.py"],
        name=f"research-copilot-run-{spec.run_ref.lower()}-{uuid.uuid4().hex[:8]}",
        detach=True,
        read_only=True,
        tmpfs={"/tmp": "size=256m"},
        volumes=binds,
        network_mode="bridge" if spec.network_enabled else "none",
        nano_cpus=int(spec.resources.cpu * 1_000_000_000),
        mem_limit=f"{spec.resources.memory_gb}g",
        pids_limit=PIDS_LIMIT,
        security_opt=["no-new-privileges"],
        cap_drop=["ALL"],
        privileged=False,
        device_requests=device_requests,
        environment={},  # deliberately empty - no secrets, no host env passthrough
        auto_remove=False,
    )
    return container.id


def poll_status(container_id: str) -> str:
    """'running' | 'exited' | 'not_found' | other Docker status string."""
    client = get_client()
    try:
        container = client.containers.get(container_id)
        container.reload()
        return container.status
    except NotFound:
        return "not_found"


def wait_with_timeout(container_id: str, timeout_minutes: int, poll_interval_seconds: float = 2.0) -> RunOutcome:
    """Watchdog: polls status/stats ourselves rather than trusting Docker's
    own --stop-timeout alone (docs/experiment-security.md §8), so a forced
    kill and status="timeout" are recorded at the exact moment we decide
    to act, not inferred after the fact."""
    client = get_client()
    container = client.containers.get(container_id)
    deadline = time.monotonic() + timeout_minutes * 60
    start = time.monotonic()
    peak_memory_mb: float | None = None
    timed_out = False

    while True:
        container.reload()
        try:
            stats = container.stats(stream=False)
            usage = stats.get("memory_stats", {}).get("usage")
            if usage:
                mb = usage / (1024 * 1024)
                peak_memory_mb = mb if peak_memory_mb is None else max(peak_memory_mb, mb)
        except Exception:  # noqa: BLE001 - stats are best-effort, never fatal
            pass

        if container.status in ("exited", "dead"):
            break
        if time.monotonic() >= deadline:
            timed_out = True
            _forced_stop(container)
            container.reload()
            break
        time.sleep(poll_interval_seconds)

    wall_seconds = time.monotonic() - start
    exit_code = None
    try:
        container.reload()
        exit_code = container.attrs.get("State", {}).get("ExitCode")
    except Exception:  # noqa: BLE001
        pass

    stdout = ""
    stderr = ""
    try:
        stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
        stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    return RunOutcome(
        exit_code=exit_code,
        timed_out=timed_out,
        stdout=stdout,
        stderr=stderr,
        peak_memory_mb=peak_memory_mb,
        wall_seconds=wall_seconds,
        container_id=container_id,
    )


def _forced_stop(container) -> None:
    try:
        container.stop(timeout=STOP_GRACE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    try:
        container.reload()
        if container.status not in ("exited", "dead"):
            container.kill()
    except Exception:  # noqa: BLE001
        pass


def cancel_container(container_id: str) -> None:
    """Graceful stop, then forced kill if it doesn't exit
    (docs/experiment-security.md §8) - never leaves an orphaned container."""
    client = get_client()
    try:
        container = client.containers.get(container_id)
    except NotFound:
        return
    _forced_stop(container)


def remove_container(container_id: str) -> None:
    client = get_client()
    try:
        container = client.containers.get(container_id)
        container.remove(force=True)
    except NotFound:
        pass


def cleanup_run_dirs(host_code_dir: Path, host_output_dir_keep: Path | None = None) -> None:
    """Removes the per-run scratch code directory (never the output
    directory, which is where the Result Collector reads from - that is
    cleaned up, if at all, by the caller after collection)."""
    shutil.rmtree(host_code_dir, ignore_errors=True)


__all__ = [
    "ResourceLimits",
    "RunSpec",
    "RunOutcome",
    "docker_available",
    "ensure_image_built",
    "gpu_available",
    "start_container",
    "poll_status",
    "wait_with_timeout",
    "cancel_container",
    "remove_container",
    "cleanup_run_dirs",
    "IMAGE_TAG",
]
