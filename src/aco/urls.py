# SPDX-License-Identifier: AGPL-3.0-or-later
"""URL. Per M1 solo l'endpoint pubblico di salute (09 OBS-R02); le API ninja arrivano con M2."""
from django.db import connection
from django.http import HttpResponse
from django.urls import path


def salute(request):
    """200 «ok» se il database risponde, altrimenti 503; nessun dettaglio (OBS-R02)."""
    try:
        with connection.cursor() as c:
            c.execute("select 1")
    except Exception:
        return HttpResponse("errore", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [path("salute", salute)]
