---
title: "API REST e MCP: esempi"
description: "Come un programma (per esempio analisi-spesa-ict) crea una campagna, carica gli enti, fa la prova a secco e legge gli esiti; come un assistente legge le pratiche via MCP."
---

# API REST e MCP: esempi

**Versione 0.1 (1/12/2026), M4.** Specifica: [07](spec/07-api-sicurezza.md) (API), [04](spec/04-campagne-scheduler.md) (campagne), [13](spec/13-mcp.md) (MCP), [05](spec/05-llm.md) (interpretazione). La documentazione OpenAPI generata da django-ninja è su `/api/v1/docs` (schema in `/api/v1/openapi.json`) dell'istanza.

## Token

Il token si crea dalla CLI (in seguito anche dalla web) e si mostra una volta sola; nel database resta solo lo sha256.

```console
$ aco token crea "analisi-spesa-ict" --giorni 180
aco_loc_k3J9xQ2a_…
```

Va sempre nell'intestazione `Authorization: Bearer …`. Un token messo nella query string (`?token=…`) viene **revocato** subito e la richiesta riceve 400 (API-R19).

## Campagna da programma

1. Crea la campagna (stato `bozza`):

```http
POST /api/v1/campagne
Authorization: Bearer aco_loc_…
Content-Type: application/json

{"codice": "spesaict-cloud-2027", "titolo": "Contratti cloud 2025", "pubblica": true,
 "casella": "ricerca@pec.esempio.it", "limiti": {"invii_giorno_campagna": 200}}
```

I limiti possono solo essere più stretti di quelli dell'istanza (1 richiesta ogni 7 giorni per ente, 500 invii al giorno per campagna, 3 al giorno per dominio PEC): `{"invii_giorno_campagna": 900}` riceve 422.

2. Carica gli enti, da CSV o da JSON. Le righe dello stesso ente diventano **una** pratica (al massimo 5 documenti); le righe non valide tornano con il motivo.

```http
POST /api/v1/campagne/spesaict-cloud-2027/enti
Content-Type: text/csv

codice_ipa,cig,oggetto_gara
c_e472,9A1B2C3D4E,Servizi cloud IaaS
c_e472,7C6B5A4D3E,Backup in cloud
c_h501,8F7E6D5C4B,Migrazione al Polo Strategico Nazionale
```

```json
{"righe_accettate": 3, "scartate": [],
 "enti": {"c_e472": {"pratiche": 1, "righe_accorpate": 2, "data_prevista": "2027-01-11"},
          "c_h501": {"pratiche": 1, "righe_accorpate": 1, "data_prevista": "2027-01-11"}}}
```

Oppure da filtri su IndicePA, con documenti comuni a tutti gli enti:

```json
{"regione": "Umbria", "categoria": "L6", "variabili_comuni": {"documenti": ["Contratti di servizi cloud 2025"]}}
```

3. Prova a secco (obbligatoria): calendario previsto, collo di bottiglia per dominio, primi testi; nessun invio, nessuno slot.

```http
POST /api/v1/campagne/spesaict-cloud-2027/prova
```

Il PDF che partirebbe a un ente, in fac-simile (codice `ACO-PROVA`, senza firma né documento d'identità, non archiviato; solo dopo una prova riuscita, altrimenti 409): `GET /api/v1/campagne/spesaict-cloud-2027/prova/c_h501.pdf`. Client Python e guida passo passo: [Programmare una campagna via API](campagna-via-api.md).

4. **Approvazione: solo da persona.** `POST …/approvazione` con un token risponde **403**; si approva dalla CLI locale (`aco campagna approva spesaict-cloud-2027`) o, quando ci sarà, dalla sessione web. La prova vale 7 giorni e solo per le righe e il template su cui è stata fatta.

5. Avvio: `POST …/attivazione` porta la campagna `approvata` in `in_invio`. Non invia nulla: lo scheduler (job `campagne_giro` ogni 5 minuti, solo lun-ven 9-12) mette in coda le pratiche con la rampa (50, 200, 500 al giorno), 1 richiesta ogni N giorni per ente e i limiti della casella. Una campagna `sospesa` riprende solo con `{"nota": "…"}`.

6. Esiti, ogni notte:

```http
GET /api/v1/pratiche?campagna=spesaict-cloud-2027&aggiornate_dopo=2027-02-01T00:00:00Z&limit=100&offset=0
```

Ogni pratica porta `variabili.documenti` (con i CIG), `righe_campagna` (i numeri di riga del CSV), `stato`, `esito`, `esito_parziale`, le scadenze e l'ultima `interpretazione` della risposta. Le liste sono paginate (`limit` ≤ 500, `offset`, `count`).

## API pubblica (senza token)

`/api/v1/pub/campagne`, `/pub/campagne/{codice}`, `/pub/campagne/{codice}/pratiche`, `/pub/campagne/{codice}/eventi?dopo=`, `/pub/campagne/{codice}/statistiche`, `/pub/pratiche/{codice}`, `/pub/enti?testo=`, `/pub/enti/{codice_ipa}`, `/pub/registro?dopo=`. Solo campagne pubbliche, pratiche senza dati del richiedente; ciò che non è pubblico risponde 404.

## Revisioni e classificazione

`GET /api/v1/revisioni` elenca la coda; `POST /api/v1/revisioni/{id}/decisione` con `{}` conferma la proposta, con `{"tipo": "diniego", "motivi_diniego": ["richiesta_massiva"]}` la corregge (riga separata con l'autore, 05 LLM-R42). `GET /api/v1/classificazioni/coda` e `POST /api/v1/classificazioni` sono la stessa coda dell'MCP.

## MCP

```json
{"mcpServers": {"accesso-civico": {"command": "aco", "args": ["mcp"]}}}
```

L'MCP è **spento di default**: serve l'extra `pip install "accessociviconline[mcp]"` e `mcp_abilitato = true` in `config.toml` (o `ACO_MCP_ABILITATO=true`). Il testo delle risposte esce oscurato (codice fiscale, email, IBAN, telefono, nome del richiedente) e senza nome né PEC del richiedente. `aco mcp` (stdio) espone in lettura campagne, pratiche, messaggi, eventi, enti e revisioni, più `coda_da_classificare` e `classifica_risposta`: la classificazione è una **proposta** che passa gli stessi controlli di un LLM (citazioni letterali) e va in revisione umana. Non esistono strumenti per inviare, approvare, attivare, sospendere, segnalare ad ANAC o gestire token (13 MCP-R16). `aco mcp --pubblico` espone solo il profilo pubblico.

## Interpretazione delle risposte

Il job `risposte_interpreta` (ogni 15 minuti) classifica le risposte degli enti: prima regole certe (ricevuta di protocollo, risposta automatica: applicate da sole), poi, **solo se attivato** (`llm_attivo = true` in `config.toml` o `ACO_LLM_ATTIVO=true`, spento di default) e installato l'extra `accessociviconline[llm]`, la libreria [`llm`](https://llm.datasette.io/) con il modello `llm_modello`. Senza LLM resta una proposta a parole chiave con confidenza bassa: decide sempre una persona (`aco risposte coda`, `aco risposte conferma <id> [--tipo …] [--motivo …]`).

## Webhook, idempotenza e limiti (07 § 6, API-R07, R11, R21)

```bash
# webhook sulla propria campagna: il segreto compare solo qui
curl -X POST -H "Authorization: Bearer $ACO_TOKEN" -H "Content-Type: application/json" \
  -d '{"campagna":"contratti-cloud-2026","url":"https://ricevente.esempio.it/aco","eventi":["pec.consegnata","risposta.classificata"]}' \
  http://127.0.0.1:8000/api/v1/webhook
# ripetere un POST senza duplicati (stessa chiave per 7 giorni)
curl -X POST -H "Authorization: Bearer $ACO_TOKEN" -H "Idempotency-Key: $(uuidgen)" ...
```

Le consegne hanno le intestazioni `webhook-id`, `webhook-timestamp`, `webhook-signature` (Standard Webhooks): il ricevente le verifica, per esempio, con `standardwebhooks.Webhook(segreto).verify(corpo, intestazioni)` e deduplica su `id`. Oltre i limiti (60 richieste/minuto per IP senza token, 600 per token) la risposta è 429 con `Retry-After`. `aco verifica-audit` ricalcola la catena del registro di audit.
