"""All third-party imports occur after inherited OS policies are proven."""

import contextlib
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import sys
import traceback
import uuid

from isolation import prove


BASE = Path(__file__).resolve().parent
PIN = "d0b397f85b602e8f146be0d0373b28bba2ca2b74"


def contained(path, root):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or not path.resolve().is_relative_to(root):
        raise ValueError("invalid storage")
    for part in [path, *path.parents]:
        if part.is_symlink():
            raise ValueError("invalid storage")
    return path


def provenance(root):
    manifest = json.loads((BASE / "provenance.json").read_text())
    if manifest["commit"] != PIN:
        raise ValueError("invalid pin")
    if hashlib.sha256((root.parent / "source.tar").read_bytes()).hexdigest() != manifest["archive_sha256"]:
        raise ValueError("invalid archive")
    spec = importlib.util.find_spec("mlflow")
    package = Path(spec.origin).parent
    actual = {str(p.relative_to(package)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in package.rglob("*.py")}
    if actual != manifest["files"]:
        raise ValueError("installed package differs from pinned archive")


def execute(root, mode):
    os.chdir(root)
    prove(root)
    provenance(root)
    from sqlalchemy.engine import URL, make_url

    db = contained(root / "history.sqlite", root)
    uri = URL.create("sqlite", database=str(db)).render_as_string(hide_password=False)
    if Path(make_url(uri).database) != db:
        raise ValueError("invalid database URL")
    os.environ["MLFLOW_TRACKING_URI"] = uri
    os.environ["MLFLOW_REGISTRY_URI"] = uri
    from mlflow.tracking import MlflowClient
    from comparison import compare

    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    store = client._tracking_client.store
    artifact = contained(root / "artifacts", root)
    artifact.mkdir()
    artifact_uri = artifact.as_uri()
    try:
        experiment = client.create_experiment("synthetic-" + uuid.uuid4().hex,
                                              artifact_location=artifact_uri)
        if client.get_experiment(experiment).artifact_location != artifact_uri:
            raise ValueError("invalid artifact location")
        if Path(store.engine.url.database).resolve() != db:
            raise ValueError("invalid store database")
        for filename in (db, Path(str(db) + "-wal"), Path(str(db) + "-shm")):
            contained(filename, root)
        result = compare(client, experiment, artifact_uri, mode)
        # Validate all generated paths before emitting the sole report.
        for path in root.rglob("*"):
            contained(path, root)
        return result
    finally:
        store.engine.dispose()


def main():
    root = Path(sys.argv[1])
    try:
        logging.disable(logging.CRITICAL)
        # Keep library migration/progress messages inside the owned root.
        with (root / "execution.log").open("w") as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                result = execute(root, sys.argv[2])
        print(json.dumps(result, separators=(",", ":"), allow_nan=False))
        return 0
    except Exception as exc:
        from comparison import ComparisonError
        with (root / "execution.log").open("a") as log:
            traceback.print_exc(file=log)
        print("error: metric comparison failed", file=sys.stderr)
        return 42 if isinstance(exc, ComparisonError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
