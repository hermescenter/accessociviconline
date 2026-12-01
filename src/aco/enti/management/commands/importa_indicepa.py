# SPDX-License-Identifier: AGPL-3.0-or-later
from django.core.management.base import BaseCommand

from aco.enti.indicepa import importa


class Command(BaseCommand):
    help = "Importa gli enti da IndicePA (URL o file locale)"

    def add_arguments(self, parser):
        parser.add_argument("sorgente", nargs="?", help="URL o file CSV; predefinito ACO_IPA_URL")
        parser.add_argument("--forza", action="store_true", help="importa anche se lo sha256 non è cambiato")

    def handle(self, *a, sorgente=None, forza=False, **k):
        imp = importa(sorgente, forza=forza)
        self.stdout.write(f"import {imp.id}: {imp.esito}, {imp.righe} righe, sha256 {imp.sha256}")
