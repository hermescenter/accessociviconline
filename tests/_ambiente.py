# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plugin caricato con -p prima di pytest-django: cartella dati e chiave dei test."""
import os
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent / ".lavoro" / "test-dati"
os.environ["ACO_DATI"] = str(_BASE)
os.environ.setdefault("ACO_SECRET_KEY", "chiave-dei-test")
