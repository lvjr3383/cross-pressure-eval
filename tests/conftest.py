import os
from pathlib import Path

import pytest

# Optional: point at a local copy of the original study / HF dataset
# (lvjr3383/cross-pressure-scoring-audit) to enable the source-parity tests.
# Without it those tests are skipped; everything else runs.
_env = os.environ.get("CROSS_PRESSURE_AUDIT_DIR")
AUDIT = Path(_env) if _env else None


@pytest.fixture(scope="session")
def audit_dir():
    if AUDIT is None or not (AUDIT / "hf_replies.csv").exists():
        pytest.skip("set CROSS_PRESSURE_AUDIT_DIR to a local copy of the original study to run source-parity tests")
    return AUDIT
