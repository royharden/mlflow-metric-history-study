# Synthetic MLflow metric histories

Compare two synthetic experiment runs using metric histories stored in a fresh
local SQLite database. The comparison validates coverage values at steps 0 and
1 and reports the difference between the final steps.

```json
{"baseline":[0.5,0.75],"candidate":[0.5,1.0],"final_delta":0.25}
```

## Requirements

Use Linux x86-64 with Landlock ABI 5 or newer, libseccomp, Python 3.10, Git and
uv. The workload verifies local write and network restrictions before importing
MLflow. It uses fixture data and an owned temporary store.

The external dependency is [MLflow](https://github.com/mlflow/mlflow) at commit
`d0b397f85b602e8f146be0d0373b28bba2ca2b74`. See the [upstream Apache 2.0
license](https://github.com/mlflow/mlflow/blob/d0b397f85b602e8f146be0d0373b28bba2ca2b74/LICENSE.txt).
The original run built MLflow skinny 3.17.2 from that source with SQLAlchemy
2.0.55 and Alembic 1.20.1. The installed version label alone cannot establish
source identity. This repository contains the study code. Prepare the external
dependency separately and retain its package licenses and notices.

## Prepare dependencies

From this repository, set `MLFLOW_CHECKOUT` to an existing checkout of the
public MLflow repository. Dependency preparation may require network access.
Use a fresh checkout of the study so `.provision/source` does not exist.

```sh
set -eu
pin=d0b397f85b602e8f146be0d0373b28bba2ca2b74
mkdir -p .provision
git -C "$MLFLOW_CHECKOUT" archive --format=tar "$pin" mlflow libs/skinny LICENSE.txt README.md > .provision/source.tar
python3.10 -B provision.py --extract-only
uv pip install --no-config --cache-dir .provision/uv-cache --python-version 3.10 --target .provision/site-packages --exclude-newer 2026-10-22 ./.provision/source 'sqlalchemy==2.0.55' 'alembic==1.20.1'
tar -cf .provision/dependencies.tar -C .provision/site-packages .
```

## Run offline

```sh
python3.10 -B preflight.py
python3.10 -B run_comparison.py
python3.10 -B -m unittest -v test_comparison.py
```

The worker checks the archive digest and installed MLflow Python files against
the generated pin manifest. Tests cover independent stores, invalid histories
and an incorrect comparison result. Keep the generated manifest, package
archives, libraries and runtime data local.
