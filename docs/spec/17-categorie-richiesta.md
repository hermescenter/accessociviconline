---
title: "Specifica tecnica 17: categorie di richiesta"
description: "La categoria di richiesta come oggetto riusabile e versionato: formato YAML/JSON, gestione da web, API, CLI e MCP, campagne che la usano con override per riga, modello di richiesta v2 e confronto con il ripiego dopo un diniego parziale."
---

# 17 — Categorie di richiesta

**Versione 0.4 (15/12/2026), attuata (#16; 0.3: modello v6, CAT-R24; 0.4: modello v7 e le tre verifiche, CAT-R25, #33).** Riferimenti: [modello di richiesta](../legale/modello-richiesta.md) 0.2 (testo base + blocco di categoria, clausola di ripiego per i motivi ostativi), [04](04-campagne-scheduler.md) (campagne), [05](05-llm.md) (classificazione delle risposte), [03](03-workflow-termini.md) (stati ed esiti), [01](01-dominio-dati.md) § 5.4bis (tabelle). Origine: indicazione di Fabio del 2/12/2026, «rendere il più possibile funzionalità riusabili in Accesso Civico Online»; il primo uso sono le quattro campagne ICT dell'osservatorio analisi-spesa-ict.

Prefisso dei requisiti: **CAT-**.

## 1. Perché

Il modello di richiesta 0.2 separa un testo base, uguale per tutti, da un **blocco di categoria** che dice a chi si scrive, che cosa si chiede, che cosa non si chiede e che cosa basta se l'ente oppone un limite dell'art. 5-bis. Finora quel blocco viveva fuori dalla piattaforma (nei file delle campagne del cliente) e arrivava come variabili di testo libero di ogni pratica. Come oggetto di dominio diventa riusabile da chiunque usi la piattaforma, confrontabile fra versioni, e serve anche **dopo** la risposta: il ripiego dice se un accoglimento parziale è comunque utile.

| esempio | cosa cambia |
|---|---|
| un'associazione chiede a 300 comuni i contratti di videosorveglianza | importa una categoria già scritta da altri, cambia il periodo, crea la campagna |
| un comune nega i piani del PSN «per sicurezza» ma manda l'elenco dei servizi con la region | la persona spunta la voce di ripiego arrivata: la pratica si chiude come «parziale, utile», niente riesame inutile |
| lo stesso diniego senza elenco dei servizi | la piattaforma propone il riesame con gli argomenti già scritti (le voci mancanti) |

## 2. Oggetto e versioni

- **CAT-R01.** Una categoria ha un `codice` stabile (`[a-z0-9-]`, 3-60 caratteri) e una o più **versioni** numerate da 1. Tabelle `categoria_richiesta` e `categoria_richiesta_versione` (01 § 5.4bis).
- **CAT-R02.** Ogni versione conserva il documento completo (`dati`, formato § 3) e lo sha256 del suo JSON canonico (chiavi ordinate, UTF-8, senza spazi). Lo sha256 identifica il contenuto ovunque: export, eventi, variabili delle pratiche.
- **CAT-R03.** Una versione non si modifica mai (trigger `trg_categoria_versione_immutabile`): ogni cambiamento crea la versione successiva. Campagne e pratiche restano legate alla versione che hanno usato.
- **CAT-R04.** Importare un contenuto uguale all'ultima versione non crea nulla (`nuova_versione: false`): l'importazione è idempotente e si può ripetere a ogni avvio.
- **CAT-R05.** Le categorie sono leggibili da tutti (sono modelli, senza dati personali). Aggiunge versioni solo chi ha creato la categoria o un `amministratore` (decisione E: due ruoli); la CLI locale agisce come la persona davanti al computer (09).
- **CAT-R06.** Si importa ed esporta in **YAML** o **JSON** con lo stesso schema; un file può contenere una categoria, un elenco, un oggetto `{categorie: [...]}` o più documenti YAML separati da `---`. L'importazione è tutto o niente: un errore in una categoria non registra le altre. L'export mette in testa `formato`, `codice`, `versione` e `sha256`; all'import `versione` e `sha256` si leggono e si ignorano (la versione la assegna la piattaforma).
- **CAT-R07.** Ogni versione creata scrive l'evento `categoria.versione_creata` (codice, versione, sha256).

## 3. Formato `aco.categoria-richiesta/1`

Validato con pydantic (`aco.campagne.categorie.Categoria`, campi sconosciuti rifiutati); YAML letto e scritto con PyYAML (11, DEP-R59).

| campo | obbligatorio | contenuto | esempio |
|---|---|---|---|
| `formato` | no | `aco.categoria-richiesta/1` | |
| `codice` | sì | identificativo stabile | `ict-c-psn-progetti` |
| `nome` | sì | nome leggibile (3-200) | C. Progetti del Polo Strategico Nazionale |
| `descrizione` | no | a che cosa serve la categoria | |
| `tipo_accesso` | no | `generalizzato` (predefinito) o `semplice` | |
| `base_giuridica` | no | predefinita «art. 5, comma 2, d.lgs. 33/2013» | |
| `destinatari` | sì | a chi si scrive, in parole | enti aderenti al PSN |
| `categorie_ipa` | no | categorie IndicePA suggerite per i filtri | `[L6]` |
| `riferimento` | sì | che cosa identifica ogni richiesta | CIG del contratto di utenza con anno |
| `periodo` | no | periodo predefinito | 2022-2026 |
| `documenti_richiesti` | sì | 1-5 **tipi** di documento (04 CAM-R04), chiesti per ciascun CIG della richiesta (fino a 10, CAM-R04b); segnaposto `{nome}` riempiti dalle variabili della riga | Contratto di utenza con gli allegati economici |
| `variabili_obbligatorie` | no | variabili che ogni pratica deve avere (CAT-R14) | `[cig]` |
| `documenti_esclusi` | no | ciò che non si chiede | indirizzi IP e schemi di rete |
| `ripiego` | no | elenco di voci per motivo ostativo (sotto) | |
| `finalita` | no | finalità dichiarata, facoltativa per legge | |
| `fonte` | no | `{url, nota}` da cui viene la categoria | |

Voce di `ripiego`: `motivo` (uno per voce) fra `sicurezza`, `interessi_economici`, `dati_personali`, `onerosita`, `non_detenuto`, `qualsiasi`; `base` (facoltativa, altrimenti quella della clausola di ripiego del modello); `serve` (almeno una voce: che cosa ci serve comunque); `rinuncia` (che cosa non chiediamo più).

```yaml
formato: aco.categoria-richiesta/1
codice: contratti-cloud
nome: Contratti cloud
destinatari: comuni
riferimento: CIG con anno
documenti_richiesti: ["Contratto relativo ai CIG {cig}"]
documenti_esclusi: ["offerta tecnica"]
ripiego:
  - motivo: sicurezza
    serve: ["fornitore e paese dei dati"]
    rinuncia: ["indirizzi IP"]
```

- **CAT-R08.** I segnaposto sono nomi semplici (`{cig}`, `{riferimento}`); un segnaposto posizionale o malformato rende la categoria non valida.

## 4. Campagne che usano una categoria

- **CAT-R10.** Una campagna può referenziare una versione di categoria (`campagna.categoria_versione_id`, facoltativa): alla creazione o con la modifica in bozza (07 § 4.2 PATCH), indicando `codice` (ultima versione) o `codice@n`. Il tipo di accesso della campagna e della categoria coincide; senza tipo esplicito vale quello della categoria. Cambiare categoria riporta la campagna in `bozza` e cambia l'impronta della prova a secco (CAM-R12).
- **CAT-R11.** Variabili di ogni pratica, dalla meno alla più forte: categoria → variabili comuni del caricamento → colonne della riga. Una riga può sovrascrivere `documenti`, `documenti_esclusi`, `ripiego`, `finalita`, `periodo`, `riferimento`, `ufficio`. Senza `documenti` propri, la riga usa i documenti della categoria con i segnaposto riempiti **dopo** l'accorpamento delle righe dello stesso ente (i CIG di tutte le righe, separati da virgola); con CIG e senza `riferimento` vale «CIG a, b». Un segnaposto senza valore scarta la riga (`variabili_non_valide`, con il motivo).
- **CAT-R12.** Normalizzazione delle voci di riga: `documenti_esclusi` come elenco o testo separato da «;»; `ripiego` come elenco strutturato (§ 3) o testo libero, che vale per qualsiasi motivo. La chiave `ripiego_motivi_ostativi` (testo, come la passa analisi-spesa-ict) è letta come `ripiego`. Un ripiego non valido scarta la riga.
- **CAT-R13.** Ogni pratica porta in `variabili.categoria` codice, versione, sha256 e nome della categoria usata: il testo inviato resta ricostruibile.
- **CAT-R14.** Una categoria può dichiarare `variabili_obbligatorie` (per esempio `[cig]`): una pratica senza quella variabile dopo l'accorpamento è scartata (`variabili_non_valide: manca la variabile cig`). Serve alle categorie che chiedono gli stessi tipi di documento **per ciascun CIG** (04 CAM-R04b) senza ripetere i CIG nel testo di ogni documento: con il modello v3 i contratti si elencano una volta sola (CAT-R23). Le quattro categorie di esempio B, C e D sono passate a questa forma (nuova versione all'importazione, CAT-R04); un segnaposto `{cig}` nei documenti resta ammesso e si riempie come prima («a, b»).

## 5. Modello di richiesta v2 e v3

- **CAT-R20.** `richiesta_generalizzato-v2.j2` segue il modello di richiesta 0.2: oggetto con il riferimento, documenti numerati con riferimento e periodo, **«Non si chiedono»** con i documenti esclusi e i dati personali, modalità (link se già pubblicato, nessuna elaborazione), **accesso parziale** (art. 5-bis c. 4) con il ripiego per motivo (base, voci che servono, rinunce) e la richiesta di motivare limite per limite, **dialogo** (Circolare FOIA 2/2017), finalità facoltativa con l'avviso di pubblicazione, termini e riesame.
- **CAT-R21.** La v2 è stata la versione corrente per le pratiche nuove (dalla 0.2 di questa spec lo è la v3, CAT-R23), con o senza categoria (senza ripiego il paragrafo dell'accesso parziale si chiude sull'oscuramento). La **v1 resta** per le pratiche e le campagne create prima: il PDF si rigenera sempre con la versione del modello legata alla pratica (`pratica.template_versione`), mai con quella corrente (TPL-R01). Un test controlla lo sha256 del file v1.
- **CAT-R23.** `richiesta_generalizzato-v3.j2` è la v2 più l'**elenco dei contratti** (04 CAM-R04b): con la variabile `contratti` la frase del CHIEDE diventa «per il contratto indicato sotto» o «per ciascuno degli N contratti indicati sotto», segue il blocco «Contratti (CIG)» con una riga per CIG (`- CIG X (anno) — oggetto`) e, con più di un contratto, «Se per un contratto un documento non esiste o non è detenuto, è sufficiente indicarlo per quel contratto» [proposta per Fabio e per la revisione legale: frase nuova rispetto al modello 0.2]. Senza contratti il testo è identico alla v2. La v3 è la versione corrente per le pratiche nuove; la v2, come la v1, resta per le pratiche e le campagne create prima (TPL-R01, sha256 della v2 controllato da un test). Nell'oggetto resta il `riferimento` («CIG a, b, …»).
- **CAT-R24.** `richiesta_generalizzato-v6.j2` (decisione di Fabio del 14/12/2026, [analisi legale](../legale/analisi.md) 0.6 § 2.1, Cons. Stato Ad. Plen. 10/2020, sez. IV 9470/2024, sez. III 7973/2025) è la v5 più il paragrafo **«Richiesta determinata e non onerosa»** dopo «Modalità»:
  - **oggetto determinato**: il numero massimo di documenti, cioè i tipi di documento per i contratti, o per 1 senza contratti;
  - **nessuna elaborazione**: non si chiede di estrarre, aggregare, contare o creare documenti, solo l'eventuale oscuramento;
  - **reperimento semplice** dal fascicolo del contratto e dal protocollo;
  - **documenti spesso già pubblici**: per i contratti con l'art. 37 d.lgs. 33/2013 e la BDNCP, e basta il link;
  - **nessuna richiesta plurima ravvicinata**: almeno `giorni_fra_richieste` giorni fra due richieste all'ente tramite la piattaforma, cioè il limite dell'istanza (04 LIM-01), con il link alla politica di invio.

  Con i contratti si aggiunge il richiamo all'Ad. Plen. 10/2020 (accesso generalizzato anche agli atti di affidamento ed esecuzione). La frase «nessuna elaborazione» lascia la «Modalità», che resta con il link. La v6 resta per le pratiche già create (TPL-R01); la versione corrente è la v7 (CAT-R25).
- **CAT-R25.** Le tre causali di rigetto (richiesta di Fabio del 15/12/2026, #33: «evidenziare in via esplicita perché non è massiva, perché non è onerosa, perché non richiede elaborazione»).
  - **Nella richiesta.** `richiesta_generalizzato-v7.j2` è la v6 con il paragrafo riscritto come «Perché la richiesta non è massiva, non è onerosa e non richiede elaborazione»: tre voci numerate, una per causale, con i numeri della richiesta.
    1. **Non è massiva**: tipi di documento elencati uno per uno, contratti, periodo, numero massimo di documenti; nessuna richiesta plurima ravvicinata, con l'intervallo per ente.
    2. **Non è onerosa**: reperimento dal fascicolo del contratto o dal protocollo; art. 37 e BDNCP con i contratti; basta il link; prima di ogni decisione si chiede di contattare il richiedente per ridefinire l'oggetto, anche in più invii. Il paragrafo «Dialogo» della v6 entra qui.
    3. **Non richiede elaborazione**: documenti già formati, nel formato in cui sono detenuti, solo l'eventuale oscuramento. Se un documento nomina un elenco, un prospetto o un riepilogo (variabile `elenchi`), si aggiunge che si intende il documento già esistente e che, se non esiste, basta dichiararlo.
  - **Nella compilazione e nella revisione.** Il modulo `aco.pratiche.ragionevolezza` valuta le stesse tre causali sulle variabili, con regole deterministiche e senza LLM. Per ogni causale dà i **motivi**, cioè quello che la richiesta scrive all'ente, e gli **avvisi** sulle formulazioni che un ente può usare per rigettare:
    - espressioni generiche come «tutti gli atti», «ogni documento», «ecc.»;
    - dati da costruire: elenco, prospetto, numero di, totale, estrazione, formato Excel o CSV;
    - né periodo né contratto né riferimento;
    - un periodo di oltre 5 anni senza contratti;
    - più di 25 documenti.

    Gli avvisi non bloccano. Più di 5 tipi di documento resta un errore (CAM-R04), anche nel modulo web della nuova richiesta.
  - **Dove si vedono:**
    - consigli nel modulo della nuova richiesta e della nuova campagna;
    - le tre verifiche nella pratica in bozza, prima dell'anteprima e dell'approvazione;
    - nella pagina della categoria;
    - nel rapporto della prova a secco (`verifiche`, avvisi uguali riassunti con il numero di righe), mostrato prima dell'approvazione della campagna;
    - nella risposta di `POST /api/v1/pratiche` e dello strumento MCP `crea_bozza_pratica`.

  Il testo della v7 è da rivedere con la revisione legale (§ 7, domanda 12). Test: `tests/test_ragionevolezza.py`, `tests/test_cig_per_richiesta.py`.
- **CAT-R22.** Scostamento dalla v1 [proposta per Fabio]: la v2, come il modello 0.2, non contiene più l'invito a pubblicare i documenti sul sito dell'ente (10 § 5 lo dava «dentro la richiesta»); resta il seguito INV-R01 dopo l'accoglimento.

## 6. Confronto con il ripiego

Regole deterministiche, nessun LLM. Modulo `aco.risposte.ripiego`.

- **CAT-R30.** Il confronto si apre quando la pratica è in `riesame_da_decidere` dopo una risposta classificata come diniego, diniego parziale (accoglimento parziale) o differimento (`esito_parziale` diverso da `silenzio`) e la pratica ha un ripiego.
- **CAT-R31.** Voci pertinenti: i motivi di diniego della classificazione (05) si traducono nei motivi del ripiego (`5bis_c1_a/b/c` → sicurezza, `5bis_c2_a` → dati personali, `5bis_c2_c` → interessi economici, `richiesta_massiva`/`richiesta_generica`/`rielaborazione_necessaria` → onerosità, `dato_non_detenuto` → non detenuto); valgono le voci di quei motivi più quelle `qualsiasi`; se nessun motivo è riconosciuto, o nessuna voce corrisponde, valgono tutte. Dopo la conferma di un diniego parziale la web porta subito alla pratica con il confronto.
- **CAT-R32.** Per ogni voce la piattaforma mostra un **indizio** (almeno il 60 % delle parole lunghe della voce compare nel testo oscurato della risposta): aiuta a leggere, non decide.
- **CAT-R33.** La persona segna le voci arrivate. Regola: tutte le voci pertinenti arrivate → proposta **«parziale, utile»**; altrimenti proposta **riesame**. La decisione resta umana: si può scegliere diversamente, ma chiudere come «parziale, utile» con voci mancanti richiede una nota. Senza ripiego nella pratica non c'è proposta e la persona sceglie.
- **CAT-R34.** «Parziale, utile» chiude la pratica (03 T29, `riesame_da_decidere → chiusa`) con esito `parziale` e dettagli `{"utile": true}` nell'evento della transizione; l'esito di dettaglio `parziale_utile` si legge dall'ultima valutazione (API `pratica.ripiego.esito_dettaglio`, pagina della pratica). Nessun nuovo valore nell'elenco degli esiti di 03.
- **CAT-R35.** «Riesame» lascia la pratica in `riesame_da_decidere` e registra gli argomenti (le voci mancanti, con la richiesta di considerare almeno quel sottoinsieme); il PDF del riesame li usa se la persona non ne scrive altri. L'invio del riesame resta l'azione umana di 03 (WF-R05).
- **CAT-R36.** Ogni confronto è una riga di `valutazione_ripiego` (motivi, voci con `ricevuta`, proposta delle regole, decisione, argomenti, nota, autore) e un evento `ripiego.valutato`, pubblico solo nelle campagne pubbliche.
- **CAT-R37.** [Facoltativo, non attuato] Un LLM, se attivo (05, `llm_attivo`), potrà proporre le voci arrivate come una classificazione: sempre proposta, con citazione obbligatoria (LLM-R20), mai decisione.

## 7. Interfacce

| azione | web | API (07) | CLI | MCP (13) |
|---|---|---|---|---|
| elenco | `/io/categorie/` | `GET /api/v1/categorie`, `GET /api/v1/pub/categorie` | `aco categoria elenco` | `elenca_categorie` |
| dettaglio | `/io/categorie/<codice>/?versione=n` | `GET /api/v1/categorie/{codice}?versione=n`, anche `/pub/` | — | `categoria_richiesta` |
| esporta | `/io/categorie/<codice>/esporta.yaml` o `.json` | `GET /api/v1/categorie/{codice}?formato=yaml` | `aco categoria esporta <codice[@n]> [--formato json] [--out file]` | — |
| importa | modulo in `/io/categorie/` (testo o file) | `POST /api/v1/categorie` (JSON o `application/yaml`) | `aco categoria importa <file>...` | no (sola lettura) |
| campagna con categoria | scelta in «Nuova campagna» | `categoria_richiesta` in `POST`/`PATCH /campagne` | `aco campagna crea ... --categoria-richiesta <codice[@n]>` | — |
| confronto con il ripiego | pagina della pratica | `GET`/`POST /api/v1/pratiche/{codice}/ripiego` | `aco risposte ripiego <pratica> [--ricevuta voce]... [--decisione] [--conferma]` | no |

- **CAT-R40.** Via MCP le categorie si leggono soltanto (13 § 5): importare e valutare il ripiego, che chiude pratiche, restano a web, API e CLI.

## 8. Esempi

`esempi/categorie/` contiene le quattro categorie delle campagne ICT dell'osservatorio analisi-spesa-ict (A convenzioni e accordi quadro, documenti mancanti; B acquisti con le convenzioni; C progetti del PSN; D altri contratti ICT e cloud), riprese dal blocco `modello_richiesta` della versione 0.1 del 2/12/2026, **senza dati di campagna** (enti, CIG, calendario). Il ripiego, che nell'origine è un testo libero, è diviso per motivo secondo la clausola del modello; la finalità non c'è perché le campagne dell'osservatorio non la mettono nell'istanza (`scopo_nell_istanza: false`). Sono proposte: testo da approvare, nessun invio.

## 9. Criteri di accettazione

1. Le quattro categorie di esempio si importano, rispettano lo schema e i 5 tipi di documento; reimportarle non crea versioni (CAT-R04).
2. Un `UPDATE` su una versione fallisce con `CATEGORIA_VERSIONE_IMMUTABILE`; export YAML e JSON reimportati danno lo stesso sha256.
3. Un utente diverso dal creatore non aggiunge versioni (403 via API), l'amministratore sì.
4. Campagna con categoria B e due righe dello stesso ente: una pratica con i documenti della categoria e i due CIG; una riga con `ripiego_motivi_ostativi` e `documenti_esclusi` testuali li sovrascrive; una riga senza CIG è scartata con il motivo.
5. Una pratica creata con la v1 si rigenera con la v1 dopo l'arrivo della v2; una nuova usa la v2 con «Non si chiedono», accesso parziale e ripiego.
6. Diniego parziale per interessi economici: compaiono solo le voci di quel motivo; tutte arrivate → pratica chiusa, esito `parziale`, dettaglio `parziale_utile`; una mancante → riesame proposto con gli argomenti, che entrano nel PDF del riesame.

7. Campagna con la categoria D e 10 righe dello stesso ente: una pratica con 3 tipi di documento e 10 CIG, testo v3 con «per ciascuno dei 10 contratti» e una riga per CIG (anche nel PDF); 11 CIG → riga scartata; una riga senza CIG è scartata per `variabili_obbligatorie` (CAT-R14).

Test: `tests/test_categorie.py`, `tests/test_cig_per_richiesta.py`, `tests/test_ragionevolezza.py`.

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.1 | 2026-12-02 | prima stesura e attuazione: oggetto versionato, formato YAML/JSON, campagne con override per riga, modello v2, confronto con il ripiego, interfacce web/API/CLI/MCP, quattro esempi ICT |
| 0.2 | 2026-12-02 | decisione di Fabio: fino a 10 CIG dello stesso ente per richiesta, gli stessi tipi di documento per ciascuno (04 CAM-R04/R04b); `documenti_richiesti` sono **tipi**; nuovo campo `variabili_obbligatorie` (CAT-R14); modello v3 con l'elenco dei contratti (CAT-R23); esempi B, C, D senza `{cig}` nei documenti; criterio 7 |
| 0.3 | 2026-12-14 | decisione di Fabio: modello v6 con il paragrafo «Richiesta determinata e non onerosa» (CAT-R24), dopo il contributo sulla giurisprudenza (analisi legale 0.6) |
| 0.4 | 2026-12-15 | richiesta di Fabio (#33): modello v7 con una voce esplicita per ciascuna causale di rigetto (non massiva, non onerosa, non richiede elaborazione) e le tre verifiche con gli avvisi nella compilazione e nella revisione: pratica in bozza, prova a secco, categoria, API e MCP (CAT-R25) |
