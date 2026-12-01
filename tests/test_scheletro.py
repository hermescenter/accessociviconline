# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prova di fumo: il progetto Django si carica."""
from django.conf import settings


def test_app_installate():
    for app in ("aco.core", "aco.enti", "aco.cli", "aco.lavori"):
        assert app in settings.INSTALLED_APPS
