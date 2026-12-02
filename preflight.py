"""Run isolation proof without importing application dependencies."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    root = Path(tempfile.mkdtemp(prefix="osi53-")).resolve(strict=True)
    identity = root.stat()
    try:
        child = subprocess.run(
            [sys.executable, "-B", "-c",
             "from isolation import prove; import sys; prove(sys.argv[1]); print('gates-ok')",
             str(root)],
            env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True, check=False,
        )
        print(child.stdout, end="")
        print(child.stderr, end="", file=sys.stderr)
        return child.returncode
    finally:
        if root.is_symlink() or root.resolve(strict=True) != root or root.stat() != identity:
            raise RuntimeError("Cleanup ownership check failed; preserve owned root")
        shutil.rmtree(root)


if __name__ == "__main__":
    raise SystemExit(main())
