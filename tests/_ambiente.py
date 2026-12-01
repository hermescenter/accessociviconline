# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plugin caricato con -p prima di pytest-django: cartella dati e chiave dei test."""
import os
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent / ".lavoro" / "test-dati"
os.environ["ACO_DATI"] = str(_BASE)
os.environ.setdefault("ACO_SECRET_KEY", "chiave-dei-test")


def modo_ok(p, atteso):
    """Bit di permesso POSIX: su Windows non esistono (chmod tocca solo la sola lettura), quindi non si controllano."""
    import stat
    import sys
    if sys.platform == "win32":
        return True
    return stat.S_IMODE(Path(p).stat().st_mode) == atteso
