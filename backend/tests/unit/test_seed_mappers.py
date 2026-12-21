"""Regression test ensuring standalone seed CLI registers all SQLAlchemy mappers."""

from __future__ import annotations

import subprocess
import sys


def test_seed_module_configures_all_orm_mappers_standalone() -> None:
    """Running `modelmesh.cli.seed` standalone must resolve all ORM relationships."""
    snippet = (
        "import modelmesh.cli.seed; "
        "from sqlalchemy.orm import configure_mappers; "
        "configure_mappers()"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", snippet],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
