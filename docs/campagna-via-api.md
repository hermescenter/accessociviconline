---
title: "Programmare una campagna via API"
description: "Guida per chi scrive un programma che prepara campagne di accesso civico su un'istanza di Accesso Civico Online: token, client Python, righe, prova a secco e PDF di prova; approvazione e invio restano a una persona."
---

# Programmare una campagna via API

**Versione 0.3 (2/12/2026), M6.** Esempi di base e regole in [API REST e MCP](api.md); specifica in [04](spec/04-campagne-scheduler.md) e [07](spec/07-api-sicurezza.md). Primo cliente: lo strumento `tools/accesso_civico/campagna_aco.py` di [analisi-spesa-ict](https://analisi-spesa-ict.mxmap.it/progetto/accesso-civico-campagne/).

## Il flusso in breve

| passo | chi | come |
|---|---|---|
| 1. token | persona | `aco token crea "osservatorio" --giorni 90` (mostrato una volta) |
| 2. campagna in bozza | programma | `POST /api/v1/campagne` |
| 3. righe (enti e documenti) | programma | `POST /api/v1/campagne/{codice}/enti`, CSV o JSON |
| 4. prova a secco | programma | `POST /api/v1/campagne/{codice}/prova` |
| 5. PDF di prova per ente (fac-simile senza firma né documento; solo in `prova_a_secco`) | programma o persona | `GET /api/v1/campagne/{codice}/prova/{codice_ipa}.pdf` |
| 6. approvazione | **solo persona** | web (`/io/campagne/{codice}/`) o `aco campagna approva`; con token → 403 |
| 7. avvio e invii | persona, poi scheduler | `POST …/attivazione`; gli invii seguono limiti e rampa |
| 8. esiti | programma | `GET /api/v1/pratiche?campagna=…&aggiornate_dopo=…` |

Un programma può fare da solo i passi 2-5 e 8. Il passo 6 non esiste via API (API-R22): un programma non può far partire richieste verso gli enti.

## Client Python

Il pacchetto include `aco.client`, una colla minima su `httpx` (già fra le dipendenze di base). URL e token si leggono da `ACO_URL` e `ACO_TOKEN` se non si passano.

```python
from aco.client import Client, ErroreApi

with Client() as aco:  # ACO_URL=http://127.0.0.1:8000 ACO_TOKEN=aco_loc_…
    aco.crea_campagna("at-irraggiungibili-2026-12", "Sezione AT non raggiungibile",
                      tipo="semplice", casella="ricerca@pec.esempio.it",
                      descrizione="Enti con Amministrazione trasparente irraggiungibile da almeno 7 giorni")
    r = aco.carica_enti("at-irraggiungibili-2026-12", righe=[
        {"codice_ipa": "c_h501", "documenti": ["Dati sui contratti pubblici (art. 37 d.lgs. 33/2013)"]},
    ])
    print(r["righe_accettate"], r["scartate"])        # scarti con motivo: ente_sconosciuto, ente_senza_pec…
    rapporto = aco.prova("at-irraggiungibili-2026-12")
    assert rapporto["esito"] == "ok", rapporto["errori"]
    open("c_h501.pdf", "wb").write(aco.prova_pdf("at-irraggiungibili-2026-12", "c_h501"))
```

Chi non vuole installare il pacchetto usa `httpx` o `requests` direttamente:

```python
import httpx
h = httpx.Client(base_url="http://127.0.0.1:8000/api/v1", headers={"Authorization": f"Bearer {token}"})
h.post("/campagne", json={"codice": "c1", "titolo": "Prova", "tipo": "semplice"}).raise_for_status()
h.post("/campagne/c1/enti", content=b"codice_ipa,documenti\nc_h501,Registro degli accessi\n",
       headers={"Content-Type": "text/csv"})
h.post("/campagne/c1/prova").json()
pdf = h.get("/campagne/c1/prova/c_h501.pdf").content
```

## Regole utili

- **Righe**: `codice_ipa` obbligatorio; `documenti` (tipi di documento: lista, o testo separato da `;`) e/o `cig` (+ `oggetto_gara`, `anno_gara`); ogni altra colonna diventa variabile della pratica (per esempio `periodo`, `finalita`, `norma`, `ufficio`). Righe dello stesso ente → una pratica con al massimo 5 tipi di documento, chiesti per ciascuno di al massimo 10 CIG (04 CAM-R04, CAM-R04b; dalla 0.2 di questa pagina, decisione di Fabio del 2/12/2026). Con una categoria che ha `variabili_obbligatorie: [cig]` una riga senza CIG è scartata. Ricaricare **sostituisce** l'elenco e riporta la campagna in bozza.
- **Categoria e ambito**: una campagna può riferirsi a una [categoria di richiesta](spec/17-categorie-richiesta.md) (`categoria_richiesta`, con override per riga); per le società con obbligazioni quotate il modello v4 aggiunge da solo il blocco «Ambito di applicazione» se l'istanza ha importato l'ambito soggettivo (`aco ambito aggiorna`, [spec 18](spec/18-ambito-soggettivo.md)). Le campagne dell'osservatorio sono descritte nelle pagine [campagne di accesso civico ICT](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/) e [società con obbligazioni quotate](https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/).
- **Prova a secco**: compone il testo di ogni pratica e il calendario; non scrive slot né messaggi; vale 7 giorni e solo per le stesse righe e lo stesso template. Il rapporto completo (con dati personali) resta nell'archivio privato dell'istanza; l'API restituisce i primi 5 testi.
- **PDF di prova**: è il testo che partirebbe, in **fac-simile** (riquadro «FAC-SIMILE», senza firma e senza copia del documento d'identità, D-22), con codice `ACO-PROVA` al posto del codice pratica; solo con la campagna in `prova_a_secco` (altrimenti 409); non si archivia e non lascia eventi. Risponde 404 per un ente fuori dalle righe valide, 409 se la via di invio non è valida (casella non domicilio digitale senza firma o documento). L'intestazione `X-Sha256-Testo` è l'impronta del testo.
- **Idempotenza**: il codice della campagna è unico; ricreare lo stesso codice risponde 409. Un programma che riparte legge `GET /campagne/{codice}` e ricarica le righe solo se la campagna è ancora in `bozza` o `prova_a_secco`.
- **Errori**: 401 token non valido, 403 azione riservata a una persona, 404 non tuo o inesistente, 409 stato non ammesso, 422 dati non validi. `aco.client` li solleva come `ErroreApi(status, dettaglio)`.

## Registro delle revisioni

- **0.3 (2/12/2026).** PDF di prova in fac-simile e solo in `prova_a_secco` (allineato a D-22 e a [API REST e MCP](api.md)); URL dell'approvazione da web; categoria di richiesta e ambito soggettivo; link alle campagne dell'osservatorio.
- **0.2 (2/12/2026).** Fino a 10 CIG dello stesso ente per richiesta, 5 tipi di documento.
- **0.1 (2/12/2026).** Prima stesura (M6).
