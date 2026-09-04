"""ExperimentPolicyValidator (spec §17, docs/experiment-security.md §4).

Static AST inspection of agent-generated experiment code, run BEFORE a
sandbox container is ever created. This is layer 2 of 7 in the defense-in-
depth chain (docs/experiment-security.md §3) - it is a cheap, early
rejection filter for obviously-bad code, NOT the security boundary itself.
The container (layer 4) remains fully enforced even for code that passes
this check. A match never silently strips/rewrites the code - it blocks
the run and reports exactly what was found.
"""

import ast
from dataclasses import dataclass

# Modules whose mere import is flagged - process/network/low-level-syscall
# primitives that have no legitimate use inside a sandboxed experiment
# script (docs/experiment-security.md §4).
_FORBIDDEN_MODULES = {
    "subprocess": "process execution",
    "socket": "raw network access",
    "ctypes": "low-level/native code access",
    "pty": "pseudo-terminal / shell spawning",
    "multiprocessing": "process spawning (sandbox pids_limit evasion risk)",
}

# Network-client modules - only forbidden when the run's network_enabled
# is False (checked by the caller, see validate()).
_NETWORK_MODULES = {"requests", "urllib", "urllib.request", "http.client", "ftplib", "httpx", "aiohttp"}

_FORBIDDEN_OS_ATTRS = {
    "system", "popen", "exec", "execl", "execle", "execlp", "execlpe", "execv", "execve",
    "execvp", "execvpe", "fork", "forkpty", "spawnl", "spawnle", "spawnlp", "spawnlpe",
    "spawnv", "spawnve", "spawnvp", "spawnvpe",
}

_SECRET_NAME_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")


@dataclass
class PolicyViolation:
    rule: str
    detail: str
    line: int


def _module_root(name: str) -> str:
    return name.split(".")[0]


class _Visitor(ast.NodeVisitor):
    def __init__(self, network_enabled: bool) -> None:
        self.network_enabled = network_enabled
        self.violations: list[PolicyViolation] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = _module_root(alias.name)
            if root in _FORBIDDEN_MODULES:
                self.violations.append(
                    PolicyViolation("forbidden_import", f"import {alias.name} ({_FORBIDDEN_MODULES[root]})", node.lineno)
                )
            elif not self.network_enabled and (root in _NETWORK_MODULES or alias.name in _NETWORK_MODULES):
                self.violations.append(
                    PolicyViolation("network_import", f"import {alias.name} (network is disabled for this run)", node.lineno)
                )
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        root = _module_root(module)
        if root in _FORBIDDEN_MODULES:
            self.violations.append(
                PolicyViolation("forbidden_import", f"from {module} import ... ({_FORBIDDEN_MODULES[root]})", node.lineno)
            )
        elif not self.network_enabled and (root in _NETWORK_MODULES or module in _NETWORK_MODULES):
            self.violations.append(
                PolicyViolation("network_import", f"from {module} import ... (network is disabled for this run)", node.lineno)
            )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func

        # eval()/exec()/compile() with a non-literal argument.
        if isinstance(func, ast.Name) and func.id in ("eval", "exec", "compile"):
            arg0 = node.args[0] if node.args else None
            if arg0 is not None and not isinstance(arg0, ast.Constant):
                self.violations.append(
                    PolicyViolation("dynamic_exec", f"{func.id}() called with a non-literal argument", node.lineno)
                )

        # os.system / os.popen / os.exec* / os.fork / os.spawn*
        if isinstance(func, ast.Attribute) and func.attr in _FORBIDDEN_OS_ATTRS:
            base = func.value
            if isinstance(base, ast.Name) and base.id == "os":
                self.violations.append(
                    PolicyViolation("forbidden_os_call", f"os.{func.attr}(...)", node.lineno)
                )

        # os.environ.get(...) / os.getenv(...) targeting a secret-shaped name.
        if isinstance(func, ast.Attribute) and func.attr == "getenv" and isinstance(func.value, ast.Name) and func.value.id == "os":
            self._check_secret_arg(node)
        if isinstance(func, ast.Attribute) and func.attr == "get":
            base = func.value
            if isinstance(base, ast.Attribute) and base.attr == "environ" and isinstance(base.value, ast.Name) and base.value.id == "os":
                self._check_secret_arg(node)

        # open("/absolute/path", ...) outside /sandbox/
        if isinstance(func, ast.Name) and func.id == "open" and node.args:
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                path = arg0.value
                if path.startswith("/") and not path.startswith("/sandbox/") and not path.startswith("/tmp/"):
                    self.violations.append(
                        PolicyViolation("filesystem_escape", f"open('{path}', ...) - outside /sandbox", node.lineno)
                    )

        self.generic_visit(node)

    def _check_secret_arg(self, node: ast.Call) -> None:
        if not node.args:
            return
        arg0 = node.args[0]
        if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
            name = arg0.value.upper()
            if any(name.endswith(suffix) for suffix in _SECRET_NAME_SUFFIXES):
                self.violations.append(
                    PolicyViolation(
                        "secret_env_access",
                        f"reads env var '{arg0.value}' (secret-shaped name; no secrets are injected into the sandbox anyway)",
                        node.lineno,
                    )
                )

    def visit_Subscript(self, node: ast.Subscript) -> None:
        # os.environ["SOME_KEY"]
        base = node.value
        if isinstance(base, ast.Attribute) and base.attr == "environ" and isinstance(base.value, ast.Name) and base.value.id == "os":
            key = node.slice
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                name = key.value.upper()
                if any(name.endswith(suffix) for suffix in _SECRET_NAME_SUFFIXES):
                    self.violations.append(
                        PolicyViolation(
                            "secret_env_access",
                            f"reads os.environ['{key.value}'] (secret-shaped name)",
                            node.lineno,
                        )
                    )
        self.generic_visit(node)


def validate(code: str, *, network_enabled: bool = False) -> list[PolicyViolation]:
    """Returns an empty list if the code passes; otherwise every finding
    (never just the first) so a rejection message can be fully explicit."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [PolicyViolation("syntax_error", str(exc), exc.lineno or 0)]
    visitor = _Visitor(network_enabled=network_enabled)
    visitor.visit(tree)
    return visitor.violations


def format_violations(violations: list[PolicyViolation]) -> str:
    return "; ".join(f"line {v.line}: {v.rule} - {v.detail}" for v in violations)


__all__ = ["PolicyViolation", "validate", "format_violations"]
