# SPDX-License-Identifier: AGPL-3.0-or-later
from django.apps import AppConfig


class CliConfig(AppConfig):
    name = "aco.cli"
    label = "aco_cli"
    verbose_name = "Interfaccia a riga di comando"
