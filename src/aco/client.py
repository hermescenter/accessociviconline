# SPDX-License-Identifier: AGPL-3.0-or-later
"""Client minimo dell'API privata (07 § 4), per programmi come analisi-spesa-ict.

Solo colla su ``httpx`` (già nella base): un metodo per chiamata, nessuna logica propria.
Non esiste un metodo per approvare: l'approvazione resta di una persona (API-R22).

    from aco.client import Client
    with Client("http://127.0.0.1:8000", token) as aco:
        aco.crea_campagna("cloud-2027", "Contratti cloud", casella="ricerca@pec.esempio.it")
        aco.carica_enti("cloud-2027", righe=[{"codice_ipa": "c_h501", "documenti": ["…"]}])
        rapporto = aco.prova("cloud-2027")
        pdf = aco.prova_pdf("cloud-2027", "c_h501")
"""
import os

import httpx


class ErroreApi(Exception):
    def __init__(self, risposta: httpx.Response):
        self.status = risposta.status_code
        try:
            self.dettaglio = risposta.json().get("detail")
        except ValueError:
            self.dettaglio = risposta.text
        super().__init__(f"{self.status}: {self.dettaglio}")


class Client:
    """``url`` e ``token`` di default da ``ACO_URL`` e ``ACO_TOKEN``."""

    def __init__(self, url: str | None = None, token: str | None = None, *, timeout: float = 60,
                 transport: httpx.BaseTransport | None = None):
        url = (url or os.environ.get("ACO_URL") or "http://127.0.0.1:8000").rstrip("/")
        token = token or os.environ.get("ACO_TOKEN")
        if not token:
            raise ValueError("token mancante (ACO_TOKEN)")
        self._h = httpx.Client(base_url=f"{url}/api/v1", timeout=timeout, transport=transport,
                               headers={"Authorization": f"Bearer {token}"})

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        self._h.close()

    def _chiama(self, metodo: str, percorso: str, **kw) -> httpx.Response:
        r = self._h.request(metodo, percorso, **kw)
        if r.status_code >= 400:
            raise ErroreApi(r)
        return r

    def campagna(self, codice: str) -> dict:
        return self._chiama("GET", f"/campagne/{codice}").json()

    def crea_campagna(self, codice: str, titolo: str, **campi) -> dict:
        """``campi``: pubblica, tipo, richiedente, casella, limiti, descrizione, ident_esterno."""
        return self._chiama("POST", "/campagne", json={"codice": codice, "titolo": titolo, **campi}).json()

    def carica_enti(self, codice: str, *, righe: list[dict] | None = None, csv: str | None = None,
                    variabili_comuni: dict | None = None) -> dict:
        if csv is not None:
            return self._chiama("POST", f"/campagne/{codice}/enti", content=csv.encode("utf-8"),
                                headers={"Content-Type": "text/csv"}).json()
        return self._chiama("POST", f"/campagne/{codice}/enti",
                            json={"righe": righe or [], "variabili_comuni": variabili_comuni}).json()

    def prova(self, codice: str) -> dict:
        return self._chiama("POST", f"/campagne/{codice}/prova").json()

    def prova_pdf(self, codice: str, codice_ipa: str) -> bytes:
        return self._chiama("GET", f"/campagne/{codice}/prova/{codice_ipa}.pdf").content

    def attiva(self, codice: str, nota: str | None = None) -> dict:
        return self._chiama("POST", f"/campagne/{codice}/attivazione", json={"nota": nota}).json()

    def pratiche(self, *, campagna: str | None = None, aggiornate_dopo: str | None = None, limite: int = 500):
        """Itera su tutte le pagine."""
        offset = 0
        while True:
            par = {k: v for k, v in {"campagna": campagna, "aggiornate_dopo": aggiornate_dopo,
                                     "limit": limite, "offset": offset}.items() if v is not None}
            d = self._chiama("GET", "/pratiche", params=par).json()
            yield from d["items"]
            offset += len(d["items"])
            if not d["items"] or offset >= d["count"]:
                return
