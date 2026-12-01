# SPDX-License-Identifier: AGPL-3.0-or-later
"""Endpoint /salute (09 OBS-R02)."""
import pytest


@pytest.mark.django_db
def test_salute(client):
    r = client.get("/salute")
    assert r.status_code == 200 and r.content == b"ok"
