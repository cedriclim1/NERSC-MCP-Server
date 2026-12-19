"""Subprocess discipline (DESIGN.md §3): list argv, timeout, never shell=True,
never a traceback across the MCP boundary. All SLURM interaction goes through run().
"""

from __future__ import annotations

import subprocess
from time import monotonic
from typing import Callable, Optional, Sequence, Tuple

DEFAULT_TIMEOUT = 30


def _partial(data: bytes | str | None) -> str:
    return data.decode(errors="replace") if isinstance(data, bytes) else data or ""


def _run_with_extension(argv, timeout, stdin_text, extend_timeout):
    """Keep the same process alive while determining the remaining wait."""
    started = monotonic()
    with subprocess.Popen(list(argv), text=True, errors="replace",
                          stdin=subprocess.PIPE if stdin_text is not None else None,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            try:
                out, detail = proc.communicate(stdin_text, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                remaining = extend_timeout(_partial(exc.stdout) + "\n" + _partial(exc.stderr))
                out, detail = proc.communicate(timeout=remaining)
            return proc.returncode, out, detail
        except subprocess.TimeoutExpired:
            proc.kill()
            out, detail = proc.communicate()
            elapsed = monotonic() - started
            return 124, out, f"timeout after {elapsed:.0f}s: {' '.join(argv)}\n{detail}"
        except BaseException:
            proc.kill()
            raise


def run(argv: Sequence[str], timeout: int = DEFAULT_TIMEOUT,
        stdin_text: Optional[str] = None, *,
        extend_timeout: Callable[[str], float] | None = None) -> Tuple[int, str, str]:
    """Run a command, optionally allowing one extra wait based on partial output."""
    try:
        if extend_timeout is not None:
            return _run_with_extension(argv, timeout, stdin_text, extend_timeout)
        proc = subprocess.run(
            list(argv), capture_output=True, text=True, timeout=timeout,
            input=stdin_text,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        return 124, _partial(exc.stdout), f"timeout after {timeout}s: {' '.join(argv)}\n{_partial(exc.stderr)}"
    except FileNotFoundError:
        return 127, "", f"command not found: {argv[0]}"
    except OSError as exc:  # pragma: no cover - environment-specific
        return 126, "", f"os error running {argv[0]}: {exc}"


def parse_squeue_table(text: str) -> list:
    """Parse `squeue ... -o '%i|%j|%T|%r|%M|%l|%S|%V' --noheader` pipe-tables.

    Only the name field (%j) can itself contain '|', so the six trailing fields
    are taken from the right and the name is whatever remains in the middle.
    """
    jobs = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 8 or not parts[0]:
            continue
        tail = parts[-6:]
        jobs.append({
            "jobid": parts[0], "name": "|".join(parts[1:-6]), "state": tail[0],
            "reason": tail[1], "elapsed": tail[2], "time_limit": tail[3],
            "start_estimate": tail[4], "submitted": tail[5],
        })
    return jobs


def parse_sacct_table(text: str) -> list:
    """Parse `sacct -P -o JobID,JobName,State,ExitCode,Elapsed,ReqMem,MaxRSS,Reason` output."""
    rows = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return rows
    header = [h.strip() for h in lines[0].split("|")]
    for line in lines[1:]:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != len(header):
            continue
        rows.append(dict(zip([h.lower() for h in header], parts)))
    return rows
