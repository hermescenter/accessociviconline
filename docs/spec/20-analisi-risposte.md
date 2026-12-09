---
title: "20 — Analisi delle risposte: schema di estrazione e KPI"
description: "Framework configurabile per analizzare le risposte degli enti: estrazione completa del testo dei documenti, scheda dei metadati di ogni file, interpretazione solo via LLM, schema di estrazione per campagna (domande, campi, validazione, mappatura ai metadati del consumatore), KPI dichiarativi calcolati dal software, esportazione via API, CSV, JSON e webhook."
---

# 20 — Analisi delle risposte: schema di estrazione e KPI

**Versione 0.3 (9/12/2026), attuata senza risposte reali (#19, #20, #21).** Requisiti **ANR-Rnn**. Dipende da: 01 § 5.10bis (tabelle), 05 (LLM, pacchetti di compito, revisione umana), 07 (API, webhook), 17 (categorie di richiesta), 19 (campagna permanente: documenti restituiti al cliente). Primo consumatore: l'osservatorio [analisi-spesa-ict](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/#analisi-delle-risposte) (mxmap-it/analisi-spesa-ict#91).

## 1. Perché (decisioni di Fabio del 7/12/2026)

- **(a)** All'inizio l'interpretazione delle risposte si fa **solo via LLM**: una pipeline semplice e completa. Dopo, misurando, si scorporano pezzi in software dedicato (regole, classificatori addestrati, [#8](https://github.com/hermescenter/accessociviconline/issues/8)) per ridurre il costo computazionale. Le regole di oggi restano come **segnale registrato**, per il confronto futuro.
- **(b)** Per ogni campagna si dichiara **quali domande** pone la richiesta e **quali metadati** le risposte devono arricchire. Serve un **framework configurabile** per l'analisi delle risposte e per i **KPI** da estrarre, configurato per l'osservatorio.

| esempio | che cosa succede |
|---|---|
| un comune risponde con un capitolato PDF scansionato | OCR (se installato), testo registrato con sha256; l'LLM dice che è un capitolato del CIG X, che soddisfa la voce 1; estrae prodotto «AWS EC2», produttore `amazon`, modello `iaas`; il software valida e l'osservatorio riceve `giurisdizione: EXTRA-UE`, `cloud: incluso-certo` |
| un ente nega il contratto ma manda il listino | tipo `diniego_parziale`, motivo `5bis_c2_c`; il listino soddisfa la voce di ripiego «elenco dei prodotti con quantità e prezzi unitari»; i prezzi unitari diventano metadati |
| la stessa campagna dopo un mese | KPI: risposte entro 30 giorni, tempo mediano, dinieghi per motivo, documenti ottenuti su richiesti, costo LLM per risposta, per campagna e per categoria di ente |

## 2. Testo completo dei documenti

- **ANR-R01.** Ogni risposta si scompone in **documenti**: il corpo (D0) e ogni allegato, anche dentro contenitori, in ordine di lettura (D1, D2, …). Ogni documento e il suo testo estratto vanno nell'archivio content-addressed (sha256) e in una riga `testo_documento` (01 § 5.10bis) con percorso (`allegati.zip/contratto.pdf.p7m/contratto.pdf`), livello, metodo, esito, pagine, caratteri e versione dello strumento. Modulo `aco.risposte.estrai_testo` (funzioni pure) e `aco.risposte.documenti` (registro).
- **ANR-R02.** Formati, tutti con librerie già presenti (nessuna dipendenza nuova obbligatoria): corpo `text/plain` o HTML ripulito; PDF con `pypdf`; `.p7m` CAdES con `asn1crypto` (DER/BER, poi base64 o PEM), anche annidati; DOCX, ODT e XLSX con `zipfile` e `xml.etree` (paragrafi, righe di tabella con le celle separate da « | », al massimo 500 righe per foglio); ZIP; `.eml` annidati; testo semplice, CSV, XML, HTML (ripulito: niente markup, script o stili; i `blockquote` diventano righe citate «> »). **Firme digitali = rumore tecnico** (decisione D-32 del 9/12/2026): i `.p7m` si sbustano in silenzio, senza verificare la firma, e il documento interno prende il nome senza `.p7m`; `daticert.xml`, `smime.p7s`, le firme staccate `.p7s`, le marche temporali `.tsr` e le parti `application/pkcs7-signature` non diventano documenti, neppure dentro ZIP ed email allegate (`estrai-testo-v2`). Nessuna verifica di PAdES o XAdES.
- **ANR-R03.** PDF con meno di 100 caratteri per pagina in media e immagini passano all'**OCR**, facoltativo: OCRmyPDF (extra `[ocr]`) se c'è, altrimenti `pytesseract` o il comando `tesseract` sulle immagini delle pagine, lingua `ita`. File temporanei solo nella cartella dati dell'istanza (`lavoro/ocr`), mai in `/tmp` condiviso. Senza OCR il documento ha esito `ocr_non_disponibile`.
- **ANR-R04.** Limiti (05 § 9): al massimo 3 livelli di contenitori in tutto (il quarto è `profondita`), ZIP con al massimo 50 file (oltre: `troppi_file`, archivio intero rifiutato), 200 MB decompressi misurati a flusso con un contatore (oltre: `troppo_grande`), nessun percorso con `..`, assoluto o con lettera di unità (`percorso_non_ammesso`), membri cifrati `cifrato`. Nulla si scrive su disco fuori dall'archivio. Un documento senza testo utile (esiti diversi da `ok` e `contenitore`) non blocca gli altri, ma toglie gli **effetti automatici** alla risposta e aggiunge «testo_insufficiente in N documenti» al motivo della revisione; se l'intera risposta ha meno di 50 caratteri di contenuto (le intestazioni non contano) non parte nessuna chiamata e la revisione è `testo_insufficiente`.
- **ANR-R05.** Testo inviato all'LLM: corpo, poi ogni documento preceduto da `=== DOCUMENTO Dn: nome (sha256 …, k pagine, metodo: …, esito: …) ===` (05 LLM-R83); pseudonimizzato come in 05 LLM-R24.
- **ANR-R06.** Una seconda lettura dello stesso messaggio riusa le righe `testo_documento` della stessa versione dello strumento (`estrai-testo-v2` dal 9/12/2026): niente OCR ripetuto (05 LLM-R82).

## 2bis. Ogni file ha la sua scheda (decisione D-32 di Fabio del 9/12/2026)

- **ANR-R08.** Per **ogni file** di ogni messaggio in entrata, anche dentro ZIP, `.p7m` ed email allegate e anche quando il messaggio non è classificato come risposta (posta ordinaria, messaggio non riconosciuto, messaggio non ancora collegato), l'LLM (pacchetto `descrivi` v001, 05 LLM-R35) compila la **scheda dei metadati** `aco.metadati-documento/1`: che cos'è in parole semplici (`che_cosa`) e la categoria (stesso elenco di `che_documento`), titolo, ente o autore, data, numero e data di protocollo se ci sono, CIG, voci della richiesta a cui corrisponde, se soddisfa la richiesta, il ripiego (con la voce), in parte, per niente o è incerto, sintesi breve, citazioni letterali e confidenza. Il software controlla citazioni (alla lettera nel testo del file), CIG (della pratica), voci e voce di ripiego (esistenti) e normalizza le date; ciò che non passa si toglie, resta fra gli `errori` e la confidenza scende a 0. Una riga `metadati_documento` (01 § 5.10bis) per file, evento `documento.descritto`. Stesse garanzie di ANR-R21 (temperatura 0, schema, cache, registro dei costi, testo pseudonimizzato). Il nome del contenitore si passa al modello, il `.p7m` mai.
- **ANR-R09.** Il job `risposte_descrivi` (ogni 15 minuti) registra subito i documenti di ogni messaggio in entrata, anche senza LLM (la pagina della pratica li mostra), poi compila le schede mancanti; per i messaggi che non passano dall'interpretazione lancia anche l'estrazione dei campi (ANR-R20). L'interpretazione (`risposte_interpreta`) compila le schede dei messaggi che classifica. Idempotente: un file con una scheda non si richiede.
- **ANR-R09b.** Una persona **corregge** la scheda dalla pagina della pratica (08 OPS-R24) o con `POST /api/v1/pratiche/{codice}/messaggi/{id}/file/{n}/scheda`: riga nuova `corretta` con l'autore e confidenza 1, la proposta resta; i campi non indicati restano quelli della riga precedente; CIG, voci e `soddisfa` si controllano come per l'LLM.

## 3. Interpretazione solo via LLM e classificazione dei documenti

- **ANR-R07.** Il motore si sceglie con `interpretazione_motore` (05 LLM-R36b): `llm` (predefinito, decisione (a)), `regole+llm`, `regole`. Il pacchetto `interpreta` v002 (05 LLM-R35: istruzioni Jinja2, schema `aco.interpretazione/2`, esempi sintetici, parametri, LEGGIMI; registro in `istruzioni/REGISTRO.md`) classifica la risposta come oggi e, **per ogni documento ricevuto**, dice: che documento è (`che_documento`, elenco chiuso), a quali voci della richiesta corrisponde (`voci_richieste`, numeri dei tipi di documento), a quali CIG (`cig`), se soddisfa la richiesta, il ripiego (con la voce esatta), solo in parte, per niente o è incerto, con citazione e confidenza. Il software controlla che il documento `Dn` esista nel messaggio, che i CIG siano della pratica, che voce richiesta e voce di ripiego esistano e che la citazione sia nel testo; le voci sbagliate si tolgono e la confidenza scende a 0 (revisione).

## 4. Schema di estrazione

### 4.1 Formato `aco.schema-estrazione/1`

- **ANR-R10.** Uno schema si scrive in YAML o JSON, si importa con `aco estrazione importa`, `POST /api/v1/schemi-estrazione` (JSON o `application/yaml`), e si legge con `GET /api/v1/schemi-estrazione[/{codice}]` (anche `?formato=yaml`). Validazione con pydantic, campi sconosciuti rifiutati, importazione tutto o niente.
- **ANR-R11.** Ogni versione è immutabile (trigger `trg_schema_estrazione_versione_immutabile`) e identificata dallo sha256 del JSON canonico (come 17 CAT-R02); importare lo stesso contenuto non crea versioni.
- **ANR-R12.** Uno schema dichiara a che cosa si applica: `applica_a.campagne` (codici, anche con `*`) e/o `applica_a.categorie` (codici di 17). Per una campagna vale l'ultima versione dello schema che la nomina per codice; se nessuno, quello della sua categoria; se nessuno, niente estrazione e KPI predefiniti (ANR-R31).

| chiave | obbligatoria | contenuto |
|---|---|---|
| `codice`, `nome`, `descrizione` | sì, sì, no | identificativo stabile (`[a-z0-9-]`, 3-60) |
| `applica_a` | sì | `{campagne: [...], categorie: [...]}` |
| `soglia_confidenza` | no (0,8) | in [0,5; 1]: sopra, un valore valido conta come «sopra soglia» nei KPI |
| `consumatore` | no | `{nome, url, versione_mappa, webhook}`: chi riceve i metadati |
| `domande` | sì (≥ 1) | `{codice, testo, voci_richieste, campi}`: le domande che la richiesta pone e i campi che rispondono |
| `campi` | sì (≥ 1) | vedi sotto |
| `kpi` | no | vedi § 5 |

Campo: `nome` (`[a-z][a-z0-9_]`), `descrizione` (istruzione per l'LLM), `tipo` (`testo`, `numero`, `importo_eur`, `data`, `booleano`, `enum`, `cig`, `paese`, `elenco`), `valori` e `sinonimi` (per `enum`), `unita`, `obbligatorio`, `ripetibile` (una riga per voce: listini, servizi), `citazione` (`obbligatoria` predefinita o `facoltativa`), `validazione` (`min`, `max`, `regex`, `lunghezza_max`), `consumatore` (`{campo, asse, mappa, nota}`: dove va il valore nei dati del consumatore e, con `mappa`, come si traduce; i booleani si mappano con le chiavi `"true"`/`"false"`).

```yaml
formato: aco.schema-estrazione/1
codice: contratti-cloud
nome: Contratti cloud
applica_a: {campagne: ["cloud-*"]}
domande:
  - {codice: Q1, testo: "Quale prodotto è stato comprato, ed è cloud?", voci_richieste: [1], campi: [prodotto, cloud]}
campi:
  - {nome: prodotto, tipo: testo, ripetibile: true, obbligatorio: true, descrizione: "Prodotto o piattaforma"}
  - nome: cloud
    tipo: booleano
    descrizione: "Servizio cloud (IaaS, PaaS, SaaS)? sì/no"
    consumatore: {campo: imbuto.asse_cloud, asse: cloud, mappa: {"true": incluso-certo, "false": escluso-certo}}
kpi:
  - {codice: tasso_risposta_30g, nome: Risposte entro 30 giorni, misura: quota, filtro: {inviata: true},
     numeratore: {giorni_prima_risposta: {"<=": 30}}, per: [campagna, categoria_ente], unita: "%"}
```

### 4.2 Estrazione e validazione

- **ANR-R20.** Dopo l'interpretazione, se la campagna ha uno schema e l'LLM è disponibile, il pacchetto `estrai` v001 (05 LLM-R35) legge **ogni documento con testo** della risposta (il corpo solo se è l'unico testo o se l'interpretazione lo indica come documento) e propone i valori dei campi: `{campo, valore, riga, cig, citazione, confidenza}` (output `aco.estrazione/1`). Le risposte senza contenuto (protocollo, chiarimenti, diniego totale, …) non si estraggono; se una persona corregge il tipo, `aco estrazione estrai` le riprende. Si estraggono anche i file dentro i contenitori e gli allegati dei messaggi della pratica non classificati come risposta (job `risposte_descrivi`, ANR-R09).
- **ANR-R21.** Stesse garanzie di ogni chiamata (05): temperatura 0, output vincolato, validazione `jsonschema` con un nuovo tentativo, cache per sha256 di (testo, pacchetto, modello, parametri), registro `chiamata_llm` con token, durata e costo, testo pseudonimizzato.
- **ANR-R22.** Il **software**, non il modello, valida e normalizza ogni valore: campo dichiarato; tipo (importi e numeri all'italiana «1.234,56 €», «12 mila»; date «03/02/2027» e «3 febbraio 2027» lette giorno-mese-anno; sì/no; `enum` con i sinonimi; CIG di 10 caratteri; paesi in codice ISO); regole di validazione; **citazione presente alla lettera** nel testo del documento (dopo la normalizzazione di 05 LLM-R20) se obbligatoria; CIG fra quelli della pratica; campi obbligatori presenti. Un valore che non passa resta registrato con `valido: false`, gli errori e confidenza 0; non conta nei KPI «sopra soglia» e il consumatore lo riceve marcato.
- **ANR-R23.** Ogni documento estratto è una riga `estrazione` (stato `proposta`) con la chiamata, i valori, gli errori, la confidenza minima fra i valori validi, e un evento `estrazione.completata`. Idempotente per (messaggio, documento, versione dello schema).
- **ANR-R26.** Una persona **conferma**, **corregge** (con i valori, rivalidati; la citazione diventa facoltativa) o **scarta** una proposta: riga nuova con l'autore, la proposta resta (come 05 LLM-R42). Web (pagina della campagna), API `POST /api/v1/estrazioni/{id}/decisione`, CLI `aco estrazione decidi`.
- **ANR-R27.** Revisione umana come oggi (05 LLM-R41): l'estrazione non cambia mai stato, esito o scadenze della pratica.

## 5. KPI dichiarativi

- **ANR-R30.** Un KPI è una **misura** (`conteggio`, `quota`, `somma`, `media`, `mediana`, `rapporto`) su un **universo** (`pratiche`, `documenti`, `valori`) con `filtro`, `numeratore` (quota), `valore` e `divisore` (somma, media, mediana, rapporto), gruppi `per`, `unita`, `frequenza`, `pubblico`, `calcolato_da` (`piattaforma` o `consumatore`). Nessuna formula eseguita: solo operatori chiusi (uguaglianza, `<=`, `<`, `>=`, `>`, `!=`, `in`, `non_in`, `esiste`, `contiene`), così un file di configurazione non esegue codice. Un attributo elenco in `per` (es. `motivi_diniego`) divide il gruppo per valore e il denominatore resta il gruppo. Modulo `aco.risposte.kpi`.
- **ANR-R31.** Senza schema valgono tre KPI predefiniti: risposte entro 30 giorni, tempo mediano di risposta, dinieghi per motivo.
- **ANR-R32.** Attributi delle pratiche: `campagna`, `categoria_ente`, `inviata`, `risposto`, `n_risposte`, `giorni_prima_risposta` (dalla consegna alla prima risposta), `risposta_entro_30g`, `stato`, `esito`, `esito_parziale`, `tipo_risposta`, `motivi_diniego`, `diniego`, `parziale`, `ripiego_soddisfatto` (17 CAT-R34), `documenti_richiesti` (tipi × CIG), `documenti_ottenuti` (coppie voce-CIG coperte da documenti classificati `richiesta` o `parziale` nelle interpretazioni **applicate**), `riesame_inviato`, `silente_al_riesame` (nessuna risposta 30 giorni dopo il riesame), `costo_llm_eur`. Dei valori: `campo`, `valore`, `valido`, `confidenza`, `sopra_soglia`, `stato`, `cig`. Dei documenti: `metodo`, `esito`, `leggibile`, `livello`, `caratteri`.
- **ANR-R33.** I KPI si leggono con `GET /api/v1/campagne/{codice}/kpi` (JSON o `?formato=csv`), nella pagina della campagna (sezione «Analisi delle risposte», con lo scarico in CSV e JSON) e con `aco estrazione kpi`; per le campagne **pubbliche** quelli con `pubblico: true` anche in `GET /api/v1/pub/campagne/{codice}/kpi` e nella pagina pubblica della campagna: solo aggregati, nessun valore per pratica.
- **ANR-R34.** I KPI con `calcolato_da: consumatore` si dichiarano nello schema (per documentarli) ma li calcola chi riceve i metadati con i suoi dati (es. euro di contratti incerti risolti): la piattaforma li elenca senza valori.
- **ANR-R35.** I KPI si calcolano a ogni lettura dagli eventi e dalle righe registrate: nessun numero salvato a parte che possa divergere.

## 6. Esportazione verso il consumatore

- **ANR-R40.** `GET /api/v1/campagne/{codice}/estrazioni?dopo=<id>` restituisce le estrazioni correnti (per ogni documento l'ultima riga: una decisione umana supera la proposta) con id maggiore di `dopo`, nel formato `aco.estrazione-export/1`: schema, versione e sha256, pratica, ente (codice IPA, codice fiscale, categoria), contratti (CIG e anno), messaggio, tipo della risposta, documento (D, sha256, nome, `che_documento`), valori con validità, confidenza, citazione e mappatura al consumatore, errori. `?formato=csv` dà una riga per valore. Stessi dati con `aco estrazione esporta` e dalla pagina della campagna.
- **ANR-R41.** Webhook `estrazione.completata` (07 § 6, nome stabile): solo identificatori e conteggi (`estrazione_id`, `messaggio_id`, `schema`, `schema_versione`, `documento_sha256`, `stato`, `campi_validi`, `campi_non_validi`), mai i valori; il consumatore li legge con ANR-R40.

## 7. Esempi

`esempi/estrazione/` contiene i cinque schemi delle campagne A-E dell'osservatorio analisi-spesa-ict (copia di `config/accesso-civico/estrazione/cmp-ict-{a..e}.yaml` di quel repository): convenzioni (listino: prodotto, marchio, codice, prezzo unitario, unità; transato per amministrazione e anno; allegati ricevuti), acquisti (prodotti, quantità, prezzi, importo, periodo, modello di servizio, fornitore tecnologico), PSN (servizi, tipologia, fornitore tecnologico, region, paese dei dati, importo, piano dei fabbisogni), contratti incerti e residuo PNRR (prodotto, cloud sì/no, modello di servizio, fornitore tecnologico, rivenditore o produttore, paese e region dei dati, importo, durata), con la mappatura agli assi dell'imbuto dell'osservatorio e dieci KPI. Sono **proposte**, nessuna risposta reale.

## 8. Criteri di accettazione

1. Una risposta con PDF, `.pdf.p7m` (DER), `.docx.p7m` (base64), ZIP con ODT, XLSX ed `.eml` annidato, immagine e `daticert.xml` produce i documenti attesi con percorsi, livelli e metodi; `daticert.xml` non c'è.
2. ZIP con 51 file, con `../`, oltre il contatore di byte, con un quarto livello: esiti `troppi_file`, `percorso_non_ammesso`, `troppo_grande`, `profondita`.
3. Un PDF scansionato senza OCR: esito `ocr_non_disponibile`, revisione con `testo_insufficiente`, nessun effetto automatico; solo un PDF scansionato e un corpo vuoto: nessuna chiamata.
4. Con il motore `llm` e l'LLM finto: ricevuta di protocollo applicata con il segnale delle regole registrato; diniego per l'art. 5-bis c. 2 lett. c in revisione con il motivo; parziale con listino che soddisfa il ripiego; capitolato scansionato letto con l'OCR; p7m con contratto; ZIP con tre documenti estratti uno per uno; chiarimenti senza estrazione. Con il motore `regole` nessuna chiamata.
5. Stesso testo due volte: una sola chiamata (cache), costo e token registrati.
6. Documento inesistente, CIG estraneo, voce di ripiego inventata: voci tolte, errori «documento…», confidenza 0. Valore con citazione inventata: `valido: false`, confidenza 0.
7. Correzione umana con valore valido: riga `corretta` che supera la proposta nell'esportazione; con valore non valido: rifiutata.
8. Schemi: reimportazione senza versione nuova; modifica = versione 2; `UPDATE` rifiutato dal trigger; risoluzione per codice di campagna e per categoria; schemi non validi rifiutati per intero.
9. KPI, API (JSON e CSV, `dopo`), decisione via API, webhook senza valori, KPI pubblici solo per campagne pubbliche, CLI e pagina web.
10. (0.2) Una risposta con `.p7m`, ZIP con cartelle e un `.p7m` dentro, `.p7s` staccata, email allegata, `daticert.xml` e `smime.p7s`: albero `contratto.pdf`, `atti.zip/atti/determina.pdf`, `atti.zip/offerta.txt`, `inoltro.eml/Testo dell'email`, `inoltro.eml/listino.txt`; nessuna traccia di `p7m`, `p7s`, `smime`, `daticert`, `postacert` nella pagina e nell'API.
11. (0.2) Con l'LLM finto: una scheda per ognuno dei 5 file della risposta e dello stesso messaggio arrivato come posta ordinaria; citazione e CIG inventati tolti con confidenza 0; seconda passata senza chiamate; senza LLM il job registra solo i documenti. Correzione da web e API: riga nuova, proposta che resta, valori non validi rifiutati.

Test: `tests/test_analisi_risposte.py` e `tests/test_scambi.py` (LLM finto deterministico `tests/llm_finto.py`, documenti sintetici).

## 9. Che cosa resta

- Misura sull'insieme di riferimento (05 § 6) per `interpreta` v002 ed `estrai` v001 con le prime risposte reali ([#9](https://github.com/hermescenter/accessociviconline/issues/9), [#10](https://github.com/hermescenter/accessociviconline/issues/10)); finché manca, tutto tranne ricevute e risposte automatiche va in revisione.
- Scorporo in software dedicato (decisione (a)): confronto fra il segnale delle regole e la decisione dell'LLM, classificatori addestrati ([#8](https://github.com/hermescenter/accessociviconline/issues/8)).
- ~~Coda web di revisione delle estrazioni campo per campo~~ fatta il 9/12/2026 (#21): `/io/estrazioni/` elenca le proposte correnti delle proprie pratiche (ultima riga per messaggio, documento e schema); `/io/estrazioni/<id>/` mostra ogni campo con valore, citazione, confidenza ed errori di validazione; la persona corregge un valore o toglie un campo (azione `correggi` di ANR-R25: riga nuova, la proposta resta, valori non validi rifiutati), conferma senza modifiche o scarta. Stesso servizio di API e CLI (`estrai.decidi`).
- Formati `.rar`, `.7z`, `.msg`, `.doc`, `.ods` (oggi `non_supportato`, revisione).

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.3 | 2026-12-09 | coda web delle estrazioni campo per campo (#21, lacuna emersa dalla demo): elenco e scheda per campo con correzione, rimozione, conferma e scarto |
| 0.2 | 2026-12-09 | decisione D-32 di Fabio (#20): firme digitali come rumore tecnico in ANR-R02 (p7m sbustati in silenzio, `.p7s`, `.tsr` e file della busta mai documenti, anche nei contenitori; `estrai-testo-v2`); nuovo § 2bis: scheda dei metadati di ogni file con il pacchetto `descrivi` v001 (ANR-R08), job `risposte_descrivi` (ANR-R09), correzione umana da web e API (ANR-R09b); estrazione anche per i file dei messaggi non classificati; criteri 10-11 |
| 0.1 | 2026-12-07 | prima stesura e attuazione (decisioni di Fabio del 7/12/2026, #19): estrazione completa del testo (ANR-R01..R06), interpretazione solo LLM con classificazione per documento (ANR-R07), schema di estrazione versionato (ANR-R10..R12, R20..R27), KPI dichiarativi (ANR-R30..R35), esportazione e webhook (ANR-R40, R41); schemi A-E dell'osservatorio come esempi |
