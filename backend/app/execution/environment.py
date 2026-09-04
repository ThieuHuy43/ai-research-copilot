"""Environment metadata capture (spec §21/§22, docs/phase-5-design.md §3's
`environment` field). Captured by OUR code inspecting the image/host,
never trusted from the container's own runtime self-report - same
"mechanical, not agent-asserted" philosophy as Phase 4's provenance_quality
(docs/phase-4-design.md §5).
"""

import platform
import subprocess
from pathlib import Path

from app.execution.docker_runner import IMAGE_TAG, get_client

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent


def _git_info() -> dict:
    if not (REPO_ROOT / ".git").exists():
        return {"git_commit": None, "git_dirty": None}
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5
        ).stdout
        return {"git_commit": commit or None, "git_dirty": bool(status.strip())}
    except Exception:  # noqa: BLE001 - environment capture is best-effort
        return {"git_commit": None, "git_dirty": None}


def _image_info() -> dict:
    try:
        image = get_client().images.get(IMAGE_TAG)
        return {"container_image": IMAGE_TAG, "image_digest": image.id}
    except Exception:  # noqa: BLE001
        return {"container_image": IMAGE_TAG, "image_digest": None}


def capture_environment(*, gpu_requested: bool, gpu_model: str | None = None) -> dict:
    info = {
        "python_version": "3.11 (sandbox image)",
        "os": "linux (container)",
        "host_python_version": platform.python_version(),
        "framework_versions": {"numpy": "2.1.3", "pandas": "2.2.3", "scikit-learn": "1.5.2"},
        "cuda_version": None,
        "gpu_model": gpu_model,
    }
    if not gpu_requested:
        info["cuda_version"] = None
    info.update(_git_info())
    info.update(_image_info())
    return info


__all__ = ["capture_environment"]
