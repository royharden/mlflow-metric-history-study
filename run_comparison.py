"""Fresh owned store and sanitized environment for every invocation."""

import os
import io
from functools import lru_cache
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


BASE = Path(__file__).resolve().parent
ERROR = "error: metric comparison failed\n"


@lru_cache(maxsize=2)
def archive_bytes(name):
    return (BASE / ".provision" / name).read_bytes()


def run(mode="normal"):
    root = Path(tempfile.mkdtemp(prefix="osi53-")).resolve(strict=True)
    identity = (root.stat().st_dev, root.stat().st_ino)
    try:
        dependencies = root / "dependencies"
        dependencies.mkdir()
        # One mounted-drive read avoids thousands of P9 RPCs for tar headers.
        data = archive_bytes("dependencies.tar")
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in archive:
                destination = dependencies / member.name
                if not destination.resolve().is_relative_to(dependencies):
                    raise ValueError("Invalid dependency archive")
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.extractfile(member).read())
                else:
                    raise ValueError("Dependency archive links are forbidden")
        (root / "source.tar").write_bytes(archive_bytes("source.tar"))
        writable = root / "store"
        writable.mkdir()
        env = {"PATH": os.defpath, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONPATH": str(dependencies),
               "PYTHONNOUSERSITE": "1", "MLFLOW_DISABLE_TELEMETRY": "true",
               "DO_NOT_TRACK": "1", "OTEL_SDK_DISABLED": "true",
               "OTEL_TRACES_EXPORTER": "none", "OTEL_METRICS_EXPORTER": "none",
               "OTEL_LOGS_EXPORTER": "none", "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_PYTHON_REFRESH": "quiet",
               "GIT_CONFIG_GLOBAL": str(writable / "gitconfig"),
               "MPLCONFIGDIR": str(writable / "cache"), "SQLITE_TMPDIR": str(writable / "tmp")}
        for directory in ("home", "tmp", "cache", "config", "data"):
            (writable / directory).mkdir()
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            env[name] = str(writable / "home")
        for name in ("TEMP", "TMP", "TMPDIR"):
            env[name] = str(writable / "tmp")
        for name, directory in (("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config"),
                                ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "data")):
            env[name] = str(writable / directory)
        completed = subprocess.run(
            [sys.executable, "-B", "-S", str(BASE / "worker.py"), str(writable), mode],
            env=env, cwd=writable, capture_output=True, text=True, check=False, timeout=180,
        )
        # No library diagnostic context reaches the caller, even for startup failures.
        if completed.returncode:
            return (1 if completed.returncode == 42 else 2), "", ERROR
        return 0, completed.stdout, ""
    except Exception:
        return 2, "", ERROR
    finally:
        if (root.is_symlink() or root.resolve(strict=True) != root
                or (root.stat().st_dev, root.stat().st_ino) != identity):
            raise RuntimeError("Cleanup ownership verification failed; preserve owned root: " + str(root))
        try:
            shutil.rmtree(root)
        except OSError as exc:
            raise RuntimeError("Cleanup failed; close handles and remove owned root: " + str(root)) from exc


if __name__ == "__main__":
    code, output, error = run()
    sys.stdout.write(output)
    sys.stderr.write(error)
    raise SystemExit(code)
