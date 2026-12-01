# SPDX-License-Identifier: AGPL-3.0-or-later
"""«aco eventi rigioca» (01 CA-06, 03 WF-R02): lo stato di ogni pratica ricostruito dagli
eventi ``pratica.stato_cambiato`` deve coincidere con la proiezione in ``pratica``; la
catena degli hash deve essere integra."""
from collections import defaultdict

from aco.core import eventi
from aco.core.models import Evento


def rigioca() -> dict:
    from aco.pratiche.models import Pratica

    stato = defaultdict(lambda: "bozza")
    salti = []
    for pid, dati in (Evento.objects.filter(tipo="pratica.stato_cambiato").order_by("id")
                      .values_list("pratica_id", "dati").iterator()):
        if dati.get("da") != stato[pid]:
            salti.append({"pratica_id": pid, "atteso": stato[pid], "evento_da": dati.get("da")})
        stato[pid] = dati.get("a")
    diverse = [{"codice": c, "proiezione": s, "dagli_eventi": stato[i]}
               for i, c, s in Pratica.objects.values_list("id", "codice", "stato").iterator() if stato[i] != s]
    catena = eventi.verifica_catena()
    return {"pratiche": Pratica.objects.count(), "diverse": diverse, "salti": salti,
            "catena_errori": catena, "ok": not (diverse or salti or catena)}
