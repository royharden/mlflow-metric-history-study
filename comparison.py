"""Bounded synthetic metric comparison, invoked only by the confined worker."""

import math


EXPECTED = {"baseline": [0.5, 0.75], "candidate": [0.5, 1.0], "final_delta": 0.25}


class ComparisonError(ValueError):
    pass


def validated(samples):
    if len(samples) != 2:
        raise ComparisonError("invalid history")
    values = {}
    for key, step, value in samples:
        if key != "coverage" or type(step) is not int or step not in (0, 1) or step in values:
            raise ComparisonError("invalid history")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ComparisonError("invalid history")
        values[step] = float(value)
    return [values[step] for step in (0, 1)]


def report(baseline, candidate):
    left, right = validated(baseline), validated(candidate)
    result = {"baseline": left, "candidate": right, "final_delta": right[1] - left[1]}
    if result != EXPECTED:
        raise ComparisonError("unexpected comparison")
    return result


def compare(client, experiment, artifact_uri, mode="normal"):
    batches = {
        "baseline": [("coverage", 0, 0.5), ("coverage", 1, 0.75)],
        "candidate": [("coverage", 0, 0.5), ("coverage", 1, 1.0)],
    }
    if mode == "duplicate":
        batches["candidate"][1] = ("coverage", 0, 1.0)
    elif mode == "missing":
        batches["candidate"].pop()
    elif mode == "nonfinite":
        batches["candidate"][1] = ("coverage", 1, float("nan"))
    elif mode == "invalid-key":
        batches["candidate"][1] = ("other", 1, 1.0)
    elif mode == "delta":
        batches["candidate"][1] = ("coverage", 1, 0.75)
    # Validate both bounded batches before the first run or metric write.
    for samples in batches.values():
        validated(samples)
    runs = {}
    ended = set()
    try:
        for name, samples in batches.items():
            run = client.create_run(experiment, run_name=name)
            runs[name] = run.info.run_id
            for key, step, value in samples:
                client.log_metric(run.info.run_id, key, value, step=step, timestamp=0)
            client.set_terminated(run.info.run_id)
            ended.add(run.info.run_id)
        if len(set(runs.values())) != 2:
            raise ComparisonError("cross-run contamination")
        histories = {}
        for name, run_id in runs.items():
            observed = client.get_run(run_id)
            if (observed.info.experiment_id != experiment or observed.info.run_name != name
                    or observed.info.status != "FINISHED"
                    or observed.info.artifact_uri != artifact_uri + "/" + run_id + "/artifacts"):
                raise ComparisonError("invalid run scope")
            # Reverse to ensure validation does not depend on library return order.
            histories[name] = [(m.key, m.step, m.value)
                               for m in reversed(client.get_metric_history(run_id, "coverage"))]
        if mode == "cross-run":
            histories["candidate"] = histories["baseline"]
        elif mode == "mutant":
            baseline_final = validated(histories["baseline"])[1]
            histories["candidate"] = [(key, step, baseline_final if step == 1 else value)
                                      for key, step, value in histories["candidate"]]
        return report(histories["baseline"], histories["candidate"])
    finally:
        for run_id in runs.values():
            if run_id not in ended:
                client.set_terminated(run_id, status="KILLED")
