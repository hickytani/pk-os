#!/usr/bin/env python3
"""Validate authored Hey PK tool-planning data and report integrity metadata."""

import json
import sys

from intelligence.src.local_training import validate_planning_bundle


if __name__ == "__main__":
    try:
        print(json.dumps(validate_planning_bundle(), indent=2, sort_keys=True))
    except (ValueError, OSError) as exc:
        print(f"Planning dataset validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
