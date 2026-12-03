"""Normalisation of the volatile fields in a compiled brief (test-support helper).

Briefs are byte-reproducible for a fixed database state and a fixed ``as_of``.
Observation ids (uuid4) and any wall-clock timestamps carried by seeded
observations are volatile between a fixture generation run and a test run, so
they are replaced before a checked-in fixture is compared.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from briefs.compiler import canonicalise

OBSERVATION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
GENERATED_AT = re.compile(r'"generated_at":"[^"]+"')

VOLATILE = (
    # Observation ids are uuid4 and appear both as field values and inside the
    # observation summaries quoted by a brief.
    (OBSERVATION_ID, "<observation_id>"),
    (GENERATED_AT, "<generated_at>"),
)


def normalise(payload: dict[str, Any]) -> dict[str, Any]:
    """Return the canonical text and bundle id with volatile fields blanked."""
    canonical = canonicalise(payload)
    for pattern, replacement in VOLATILE:
        canonical = pattern.sub(replacement, canonical)
    return {
        "canonical": canonical,
        "bundle_id": hashlib.sha256(canonical.encode("ascii")).hexdigest(),
    }
