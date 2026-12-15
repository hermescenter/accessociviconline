---
title: "API REST e MCP: esempi"
description: "Come un programma (per esempio analisi-spesa-ict) crea una campagna, carica gli enti, fa la prova a secco e legge gli esiti; come un assistente legge le pratiche via MCP."
---

# API REST e MCP: esempi

**Versione 0.10 (9/12/2026), M4, revisioni di ogni tipo, difensore civico e coda di pubblicazione, scambi della pratica con allegati e schede (D-32), più caselle PEC per campagna, categorie di richiesta, fino a 10 CIG per richiesta, ambito soggettivo.** Specifica: [07](spec/07-api-sicurezza.md) (API), [04](spec/04-campagne-scheduler.md) (campagne), [13](spec/13-mcp.md) (MCP), [05](spec/05-llm.md) (interpretazione). La documentazione OpenAPI generata da django-ninja è su `/api/v1/docs` (schema in `/api/v1/openapi.json`) dell'istanza.

## Token

Il token si crea dalla CLI (in seguito anche dalla web) e si mostra una volta sola; nel database resta solo lo sha256.

```console
$ aco token crea "analisi-spesa-ict" --giorni 180
aco_loc_k3J9xQ2a_…
```

Va sempre nell'intestazione `Authorization: Bearer …`. Un token messo nella query string (`?token=…`) viene **revocato** subito e la richiesta riceve 400 (API-R19).

Ambiti (13 MCP-R13): un token vale per l'API REST (`api`) e per MCP su HTTP (`mcp`); con `--ambito` si limita a uno dei due (`aco token crea "assistente" --ambito mcp`). Un token senza l'ambito giusto riceve 403.

## Campagna da programma

1. Crea la campagna (stato `bozza`):

```http
POST /api/v1/campagne
Authorization: Bearer aco_loc_…
Content-Type: application/json

{"codice": "spesaict-cloud-2027", "titolo": "Contratti cloud 2025", "pubblica": true,
 "casella": "invio1@pec.esempio.it", "caselle_invio": ["invio2@pec.esempio.it", "invio3@pec.esempio.it"],
 "casella_ricezione": "risposte@pec.esempio.it", "limiti": {"invii_giorno_campagna": 200}}
```

Caselle (decisione di Fabio del 2/12/2026, D-27): `casella` è la casella di invio principale, `caselle_invio` le altre del pool (ogni nuova richiesta va a quella con più capacità libera, 04 CAM-R03b), `casella_ricezione` il domicilio digitale per le risposte scritto nella richiesta e in `Reply-To` (04 CAM-R03c); tutte del richiedente, con il ruolo giusto (una casella di sola ricezione nel pool riceve 422). Facoltativi: senza, la campagna invia e riceve da `casella` come prima. La lettura privata della campagna li restituisce. Orario: `{"finestra_oraria": [9, 12]}` restringe la finestra 0-24 dell'istanza.

I limiti possono solo essere più stretti di quelli dell'istanza (1 richiesta ogni 7 giorni per ente, 500 invii al giorno per campagna; nessun limite per dominio PEC destinatario di default, decisione di Fabio del 2/12/2026): `{"invii_giorno_campagna": 900}` riceve 422. Una campagna può accendere il limite per dominio, per esempio `{"invii_giorno_dominio": 3}`; se l'istanza l'ha riacceso, una campagna può solo stringerlo (`{"invii_giorno_dominio": 5}` con l'istanza a 3 riceve 422).

2. Carica gli enti, da CSV o da JSON. Le righe dello stesso ente diventano **una** pratica: al massimo 5 **tipi** di documento, chiesti per ciascuno di al massimo 10 CIG dello stesso ente (04 CAM-R04, CAM-R04b); le righe non valide tornano con il motivo (per esempio `variabili_non_valide: 11 CIG, massimo 10`). Colonne per i contratti: `cig` (uno o più, separati da `,` o `;`), `oggetto_gara`, `anno_gara`. I limiti `tipi_documento_per_richiesta` (5) e `cig_per_richiesta` (10) si possono solo stringere in `limiti`. Per la sequenza «prima richiesta singola, poi una al mese» (04 CAM-R04c, CAM-R04d): una campagna con `{"richiesta_singola": true, "giorni_fra_richieste_per_ente": 30}` accetta solo pratiche con un tipo di documento e al massimo un CIG; le campagne successive con `{"prima_richiesta_singola": true, "giorni_fra_richieste_per_ente": 30}` partono verso un ente solo dopo la sua richiesta singola e a 30 giorni dall'invio precedente.

```http
POST /api/v1/campagne/spesaict-cloud-2027/enti
Content-Type: text/csv

codice_ipa,cig,oggetto_gara,anno_gara
c_e472,9A1B2C3D4E,Servizi cloud IaaS,2024
c_e472,7C6B5A4D3E,Backup in cloud,2025
c_h501,8F7E6D5C4B,Migrazione al Polo Strategico Nazionale,2023
```

```json
{"righe_accettate": 3, "scartate": [],
 "enti": {"c_e472": {"pratiche": 1, "righe_accorpate": 2, "tipi_documento": 1, "cig": 2, "data_prevista": "2027-01-11"},
          "c_h501": {"pratiche": 1, "righe_accorpate": 1, "tipi_documento": 1, "cig": 1, "data_prevista": "2027-01-11"}}}
```

Oppure da filtri su IndicePA, con documenti comuni a tutti gli enti:

```json
{"regione": "Umbria", "categoria": "L6", "variabili_comuni": {"documenti": ["Contratti di servizi cloud 2025"]}}
```

3. Prova a secco (obbligatoria): calendario previsto, carico per dominio PEC (informativo; vincolo solo se il limite per dominio è acceso), primi testi; nessun invio, nessuno slot.

```http
POST /api/v1/campagne/spesaict-cloud-2027/prova
```

Il PDF che partirebbe a un ente, in fac-simile (codice `ACO-PROVA`, senza firma né documento d'identità, non archiviato; solo dopo una prova riuscita, altrimenti 409): `GET /api/v1/campagne/spesaict-cloud-2027/prova/c_h501.pdf`. Client Python e guida passo passo: [Programmare una campagna via API](campagna-via-api.md).

Finché la campagna è in `bozza` o `prova_a_secco` si modifica con `PATCH /api/v1/campagne/{codice}` (titolo, descrizione, pubblica, limiti, ident_esterno, casella, caselle_invio, casella_ricezione), con l'`ETag` dell'ultima lettura in `If-Match`: senza → 428, se la campagna è cambiata nel frattempo → 412 (API-R08). La modifica riporta la campagna in `bozza`: la prova va ripetuta.

```http
GET /api/v1/campagne/spesaict-cloud-2027          → ETag: "9c1f…"
PATCH /api/v1/campagne/spesaict-cloud-2027
If-Match: "9c1f…"
Content-Type: application/json

{"titolo": "Contratti cloud 2025-2026"}
```

4. **Approvazione: solo da persona.** `POST …/approvazione` con un token risponde **403**; si approva dalla CLI locale (`aco campagna approva spesaict-cloud-2027`) o, quando ci sarà, dalla sessione web. La prova vale 7 giorni e solo per le righe e il template su cui è stata fatta.

5. Avvio: `POST …/attivazione` porta la campagna `approvata` in `in_invio`. Non invia nulla: lo scheduler (job `campagne_giro` ogni 5 minuti, tutti i giorni salvo le esclusioni opzionali dell'istanza, distribuendo gli invii a ritmo costante nelle 24 ore o nella `finestra_oraria` della campagna) mette in coda le pratiche con la rampa (50, 200, 500 al giorno), 1 richiesta ogni N giorni per ente e i limiti della casella. Una campagna `sospesa` riprende solo con `{"nota": "…"}`.

6. Esiti, ogni notte:

```http
GET /api/v1/pratiche?campagna=spesaict-cloud-2027&aggiornate_dopo=2027-02-01T00:00:00Z&limit=100&offset=0
```

Le letture hanno un `ETag`: con `If-None-Match` la risposta è 304 se nulla è cambiato (API-R10). Le pubbliche hanno `Cache-Control: public, max-age=300`, le private `private, no-cache`.

Ogni pratica porta `variabili.documenti` (con i CIG), `righe_campagna` (i numeri di riga del CSV), `stato`, `esito`, `esito_parziale`, le scadenze e l'ultima `interpretazione` della risposta. Le liste sono paginate (`limit` ≤ 500, `offset`, `count`).

7. Riesame in blocco delle mancate risposte (03 WF-R09, D-05): `GET /api/v1/campagne/{codice}/riesame` mostra quante e quali pratiche partirebbero; la conferma invia PEC agli enti, quindi è un'approvazione e si fa solo dalla web o dalla CLI (`aco pratica riesame --silenzi --campagna … --conferma`): `POST …/riesame` con un token risponde 403 (API-R22).

## Categorie di richiesta e ripiego (spec 17)

Una categoria è il blocco riusabile del [modello di richiesta](legale/modello-richiesta.md): destinatari, documenti richiesti (≤ 5, con segnaposto come `{cig}`), documenti esclusi, ripiego per motivo ostativo, finalità. Esempi: `esempi/categorie/` del repository.

```
POST /api/v1/categorie                      (JSON o Content-Type: application/yaml; una o più categorie)
→ 201 [{"codice": "ict-c-psn-progetti", "versione": 1, "sha256": "…", "nuova_versione": true}]
GET  /api/v1/categorie                      elenco con l'ultima versione (anche /pub/categorie, senza token)
GET  /api/v1/categorie/ict-c-psn-progetti?versione=1&formato=yaml
POST /api/v1/campagne  {"codice": "psn-2027", "titolo": "…", "categoria_richiesta": "ict-c-psn-progetti@1"}
```

Le righe senza `documenti` usano quelli della categoria, con i CIG di tutte le righe dello stesso ente; una riga può sovrascrivere `documenti`, `documenti_esclusi`, `ripiego` (anche come testo, o `ripiego_motivi_ostativi`), `finalita`, `periodo`, `riferimento`. Un contenuto uguale all'ultima versione non crea versioni; nuove versioni solo da chi ha creato la categoria o da un amministratore (altrimenti 403).

Dopo un diniego o un accoglimento parziale classificato (pratica in `riesame_da_decidere`): `GET /api/v1/pratiche/{codice}/ripiego` mostra le voci di ripiego pertinenti ai motivi del diniego, con un indizio di presenza nella risposta; `POST` con `{"ricevute": ["…"], "decisione": null}` registra il confronto: tutte arrivate → pratica chiusa con esito `parziale` e `ripiego.esito_dettaglio = "parziale_utile"`; altrimenti la proposta è il riesame, con gli argomenti già scritti che entrano nel PDF del riesame (l'invio resta da web o CLI).

## Ambito soggettivo per ente (spec 18)

Dati pubblici dell'osservatorio analisi-spesa-ict, importati con `aco ambito aggiorna` (URL `ACO_AMBITO_URL`, `--da-file` o `--istantanea`); nessuna scrittura via API.

```
GET /api/v1/pub/ambito?esito=escludere      elenco paginato (categoria art. 2-bis, controllo, titoli, url_analisi, fonte)
GET /api/v1/pub/ambito/06382641006          un ente per codice fiscale (404 se manca)
```

Quando il destinatario di una richiesta ha titoli e una conclusione, il modello `richiesta_generalizzato` v4 aggiunge il blocco «Ambito di applicazione» con i titoli e l'URL dell'analisi.

## Pratica singola in bozza

`POST /api/v1/pratiche` con `{"codice_ipa": "c_h501", "documenti": ["contratti cloud 2025"]}` (facoltativi `tipo`, `richiedente`, `casella`, `periodo`, `finalita`, `chiave_idempotenza`) crea una pratica in `bozza` e risponde `{codice, stato: "bozza", data_prevista, url_approvazione, verifiche}`. Per l'accesso generalizzato `verifiche` contiene le tre causali di rigetto (`massiva`, `onerosa`, `elaborazione`), ciascuna con i `motivi` che la richiesta scrive all'ente e gli `avvisi` sulle formulazioni da rivedere, come «tutti gli atti» o «numero di» (17 CAT-R25). Lo stesso blocco, riassunto per tutte le righe, è nel rapporto della prova a secco della campagna. Non parte nulla: la persona apre `url_approvazione`, controlla l'anteprima con firma e documento e approva. `data_prevista` è indicativa, non riservata. È la stessa funzione dello strumento MCP `crea_bozza_pratica`.

## API pubblica (senza token)

`/api/v1/pub/campagne`, `/pub/campagne/{codice}`, `/pub/campagne/{codice}/pratiche`, `/pub/campagne/{codice}/eventi?dopo=`, `/pub/campagne/{codice}/statistiche`, `/pub/pratiche/{codice}`, `/pub/enti?testo=`, `/pub/enti/{codice_ipa}`, `/pub/registro?dopo=`. Solo campagne pubbliche, pratiche senza dati del richiedente; ciò che non è pubblico risponde 404. Il registro contiene anche l'evento giornaliero `audit.ancora` con l'ultimo hash del registro di audit (07 SEC-R15): chi lo conserva può accorgersi di una riscrittura.

## Revisioni e classificazione

`GET /api/v1/revisioni` elenca la coda; `POST /api/v1/revisioni/{id}/decisione` con `{}` conferma la proposta, con `{"tipo": "diniego", "motivi_diniego": ["richiesta_massiva"]}` la corregge (riga separata con l'autore, 05 LLM-R42). Le altre revisioni (posta non collegata, ricevute orfane, anomalie PEC, scadenze) si decidono con `{"azione": "collega", "codice": "ACO-…"}`, `{"azione": "estraneo"}`, `{"azione": "estranea"}` o `{"azione": "chiudi", "decisione": "consegna_valida"}`; la segnalazione ANAC solo dalla web o dalla CLI (403). `POST /api/v1/pratiche/{codice}/difensore-civico` e `/esito-difensore` registrano ricorso ed esito del difensore civico (T25, T26); correzione del destinatario, riformulazione e segnalazione ANAC rispondono 403 a un token (partono verso l'ente o verso ANAC: le decide una persona). `GET /api/v1/pubblicazione` elenca i documenti delle campagne pubbliche con la copia oscurata da rivedere. `GET /api/v1/classificazioni/coda` e `POST /api/v1/classificazioni` sono la stessa coda dell'MCP.

## MCP

```json
{"mcpServers": {"accesso-civico": {"command": "aco", "args": ["mcp"]}}}
```

L'MCP è **spento di default**: serve l'extra `pip install "accessociviconline[mcp]"` e `mcp_abilitato = true` in `config.toml` (o `ACO_MCP_ABILITATO=true`). Con MCP abilitato `aco serve` espone anche Streamable HTTP (senza stato, risposte JSON) su `/mcp/pub` (profilo pubblico, senza token) e `/mcp` (profilo privato con `Authorization: Bearer` e un token con ambito `mcp`, MCP-R12): stessi limiti di frequenza dell'API, token in query revocato, audit di ogni chiamata. Sul server imposta `url_pubblico` (es. `ACO_URL_PUBBLICO=https://aco.esempio.it`) e `allowed_hosts`: servono al controllo di `Host` e `Origin` e ai link `url_approvazione`.

```json
{"mcpServers": {"accesso-civico": {"type": "http", "url": "https://aco.esempio.it/mcp",
  "headers": {"Authorization": "Bearer aco_live_…"}}}}
```
 Il testo delle risposte esce oscurato (codice fiscale, email, IBAN, telefono, nome del richiedente) e senza nome né PEC del richiedente. `aco mcp` (stdio) espone in lettura campagne, pratiche, messaggi, eventi, enti e revisioni, più `prova_campagna` (prova a secco, nessun invio), `crea_bozza_pratica` (pratica in bozza da approvare dalla web) e `coda_da_classificare` e `classifica_risposta`: la classificazione è una **proposta** che passa gli stessi controlli di un LLM (citazioni letterali) e va in revisione umana. Non esistono strumenti per inviare, approvare, attivare, sospendere, segnalare ad ANAC o gestire token (13 MCP-R16). `aco mcp --pubblico` espone solo il profilo pubblico.

## Interpretazione delle risposte

Il job `risposte_interpreta` (ogni 15 minuti) classifica le risposte degli enti. Dal 7/12/2026 (decisione di Fabio, D-30) il motore predefinito è **solo LLM** (`interpretazione_motore = "llm"`): le regole fisse (ricevuta di protocollo, risposta automatica) girano ma restano un segnale registrato; decide la proposta dell'LLM, **solo se attivato** (`llm_attivo = true` in `config.toml` o `ACO_LLM_ATTIVO=true`, spento di default) e installato l'extra `accessociviconline[llm]`, con il modello `llm_modello`. Senza LLM ogni risposta va in revisione: decide sempre una persona (`aco risposte coda`, `aco risposte conferma <id> [--tipo …] [--motivo …]`). Con `interpretazione_motore = "regole+llm"` torna il comportamento di prima (ricevute e risposte automatiche applicate dalle regole).

## Scambi della pratica: conversazione, file e schede (D-32, spec 08 § 8.3, 20 § 2bis)

```bash
# conversazione in ordine cronologico (aco.scambi/1): corpo diviso in testo, citazione e coda;
# allegati ad albero (contenitori, cartelle, file con url), scheda dei metadati di ogni file
curl -H "Authorization: Bearer $ACO_TOKEN" http://127.0.0.1:8000/api/v1/pratiche/ACO-2027-7K3Q9M/scambi
# un file (i .p7m arrivano già sbustati) o un contenitore originale (ZIP, email allegata)
curl -OJ -H "Authorization: Bearer $ACO_TOKEN" http://127.0.0.1:8000/api/v1/pratiche/ACO-2027-7K3Q9M/messaggi/12/file/3
# correzione umana della scheda: solo i campi indicati cambiano, la proposta del modello resta
curl -X POST -H "Authorization: Bearer $ACO_TOKEN" -H "Content-Type: application/json" \
  -d '{"che_cosa":"Offerta economica dell'"'"'aggiudicatario","cig":["9A1B2C3D4E"],"soddisfa":"richiesta"}' \
  http://127.0.0.1:8000/api/v1/pratiche/ACO-2027-7K3Q9M/messaggi/12/file/3/scheda
```

Il job `risposte_descrivi` (ogni 15 minuti) registra i documenti di ogni messaggio in entrata e, con l'LLM attivo, compila la scheda di ogni file, anche dentro ZIP ed email allegate e anche per i messaggi non classificati come risposta. Le firme digitali non compaiono mai: nessuna verifica, nessuno stato (D-32).

## Analisi delle risposte: schemi di estrazione e KPI (spec 20)

```bash
# schema di estrazione della campagna (YAML o JSON); stesso contenuto = nessuna versione nuova
curl -X POST -H "Authorization: Bearer $ACO_TOKEN" -H "Content-Type: application/yaml" \
  --data-binary @esempi/estrazione/cmp-ict-d.yaml http://127.0.0.1:8000/api/v1/schemi-estrazione
# metadati estratti dalle risposte, in modo incrementale (id > dopo); CSV: una riga per valore
curl -H "Authorization: Bearer $ACO_TOKEN" "http://127.0.0.1:8000/api/v1/campagne/ict-d-d1-g1/estrazioni?dopo=0"
# KPI della campagna (JSON o CSV); per le campagne pubbliche anche /api/v1/pub/campagne/{codice}/kpi
curl -H "Authorization: Bearer $ACO_TOKEN" "http://127.0.0.1:8000/api/v1/campagne/ict-d-d1-g1/kpi?formato=csv"
# conferma, correzione o scarto di una proposta di estrazione
curl -X POST -H "Authorization: Bearer $ACO_TOKEN" -H "Content-Type: application/json" \
  -d '{"azione":"correggi","valori":[{"campo":"importo","valore":"50.000 euro"}]}' \
  http://127.0.0.1:8000/api/v1/estrazioni/42/decisione
```

Il webhook `estrazione.completata` porta solo identificatori e conteggi; i valori si leggono con `/estrazioni`. Guida: [Analisi delle risposte](analisi-risposte.md).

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

## Registro delle revisioni

- **0.10 (9/12/2026).** Lacune emerse dalla demo (#21): decisione via API anche su posta non collegata, ricevute orfane, anomalie PEC e scadenze; difensore civico (T25, T26); 403 per correzione del destinatario, riformulazione e segnalazione ANAC; elenco della coda di pubblicazione con oscuramento.
- **0.9 (9/12/2026).** Scambi della pratica (`/pratiche/{codice}/scambi`), scaricamento dei file dei messaggi, correzione della scheda dei metadati, job `risposte_descrivi`; firme digitali ignorate (D-32).
- **0.8 (7/12/2026).** Interpretazione solo LLM per default (D-30); schemi di estrazione, estrazioni, KPI e webhook `estrazione.completata` (D-31, spec 20).
- **0.7 (3/12/2026).** Invii 7 giorni su 7 e ritmo costante (D-29).
- **0.6 (2/12/2026).** Pool di caselle di invio, casella di ricezione e `finestra_oraria` (D-27).
- **0.5 (2/12/2026).** Ambito soggettivo (spec 18) e nessun limite per dominio PEC di default.
- **0.4 (2/12/2026).** Categorie di richiesta (spec 17) e fino a 10 CIG dello stesso ente per richiesta.
- **0.3 (2/12/2026).** Webhook, `Idempotency-Key`, limiti di frequenza, ETag, ambiti dei token, pratica singola in bozza (#12).
- **0.2 (2/12/2026).** PDF di prova per ente in fac-simile, client Python (M6).
- **0.1 (1/12/2026).** Prima stesura con M4.
