"""Run the bundled development benchmark without HIS or inference access."""

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

from baseline import predict
from evaluate import assess_case, summarize


SUITE_PATH = Path(__file__).with_name("fixtures.json")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property.")
        result[key] = value
    return result


def read_json(path):
    raw = path.read_bytes()
    return json.loads(raw, object_pairs_hook=unique_object), hashlib.sha256(raw).hexdigest()


def load_suite():
    suite, digest = read_json(SUITE_PATH)
    if suite["split"] != "development" or suite["classification"] != "synthetic":
        raise ValueError("The bundled suite must contain synthetic development fixtures.")
    ids = [case["id"] for case in suite["cases"]]
    docs = [doc["id"] for doc in suite["knowledge"]]
    if not ids or len(set(ids)) != len(ids) or len(set(docs)) != len(docs):
        raise ValueError("The suite requires cases and unique case and document IDs.")
    return suite, digest


def load_predictions(path, case_ids):
    predictions, digest = read_json(path)
    if not isinstance(predictions, dict) or set(predictions) != case_ids:
        raise ValueError("Predictions must account for every bundled case ID exactly once.")
    return predictions, digest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--predictions", type=Path, help="Score a local JSON file of synthetic case predictions.")
    options = cli.parse_args()

    try:
        suite, suite_digest = load_suite()
        predictions, predictions_digest = None, None
        if options.predictions is not None:
            predictions, predictions_digest = load_predictions(options.predictions, {case["id"] for case in suite["cases"]})
    except (ValueError, OSError):
        print("Could not load the synthetic suite or predictions. Check JSON shape and case IDs.", file=sys.stderr)
        return 2

    results = []
    for case in suite["cases"]:
        output = predict(case["request"], suite) if predictions is None else predictions[case["id"]]
        results.append(assess_case(case, output, suite))

    print(json.dumps({
        "report_version": 1,
        "suite_version": suite["version"],
        "suite_sha256": suite_digest,
        "split": suite["split"],
        "classification": suite["classification"],
        "candidate": "deterministic-baseline" if predictions is None else "imported-predictions",
        "predictions_sha256": predictions_digest,
        "python": platform.python_version(),
        "summary": summarize(results),
        "cases": results,
    }, indent=2))
    return 0 if all(result["passed"] for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
