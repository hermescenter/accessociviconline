# SPDX-License-Identifier: AGPL-3.0-or-later
"""URL: salute (09 OBS-R02) e API REST django-ninja (07, M4) su /api/v1/."""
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


from aco.api.rest import api  # noqa: E402

from django.urls import include  # noqa: E402

from aco.web.statici import statico  # noqa: E402

urlpatterns = [path("salute", salute), path("static/<path:percorso>", statico), path("api/v1/", api.urls), path("", include("aco.web.urls"))]
