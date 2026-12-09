---
title: "Specifica tecnica 16: batteria di test"
description: "Strategia di test di tutta la piattaforma con pytest: livelli (unità, integrazione con SMTP/IMAP finti locali, end-to-end), corpus PEC, termini con festività, limiti per ente e per casella, oscuramento, MCP e API, modalità locale su Linux/macOS/Windows in CI, copertura minima, regola «ogni bug un test». Requisiti TST-Rnn."
---

# 16. Batteria di test

**Versione 0.7 (9/12/2026), bozza; batteria attuata in `tests/` (413 test raccolti al 2/12/2026), CI su Linux, macOS e Windows.** Attua la decisione L di Fabio (1/12/2026): una batteria di test per tutta la piattaforma, in particolare oscuramento, PEC, termini e limiti. Sostituisce e numera di nuovo il § 9 della [09](09-architettura-operativita.md): la tabella del § 12 dice dove è finito ogni vecchio TST. Ciò che non è verificato è marcato **[da verificare]**.

Vale il principio «easy life» (decisioni G, H, I, J del 1/12/2026): niente test che verifichino 2FA o cifratura, ma un test di assenza (TST-R94). I disallineamenti elencati nella versione 0.2 (2FA in 10 ACC-R02 e 07; cifratura in 14, 12, 11, 05, 10; quota esaurita fra 09/01 LIM-R03 e 02 PEC-R18c; approvazione ANAC fra 07 API-R15, 12 LOC-R43 e 02 PEC-R15b; password PEC fra 01/02 e 07 SEC-R01) sono **corretti** nelle rispettive spec alla revisione G+J del 1/12/2026. Nessun disallineamento noto aperto.

## 1. Strumenti

- **pytest** come unico esecutore; `pytest-django` per i modelli, `pytest-cov` per la copertura, `hypothesis` per i test a proprietà, `time-machine` per il tempo simulato (come 02 PEC-R18h), `mutmut` per i test di mutazione.
- **aiosmtpd** come server SMTP finto locale (Apache-2.0 [da verificare]; <https://github.com/aio-libs/aiosmtpd>).
- **IMAP di prova**: un server IMAP minimo in Python dentro i test (`tests/pec_finti.py`, scelto in M2 il 1/12/2026: gira su Linux, macOS e Windows senza Docker); GreenMail resta un'alternativa non usata.
- **Playwright** (Python) per gli end-to-end del browser; **axe-core** per l'accessibilità.
- Marcatori: `unita`, `integrazione`, `e2e`, `lento`, `pec_reale`, `llm_reale`. In CI girano tutti tranne `pec_reale` e `llm_reale`, che si lanciano a mano.

Struttura: `tests/unita/`, `tests/integrazione/`, `tests/e2e/`, dati in `tests/dati/` (corpus PEC, casi dei termini, casi di oscuramento).

## 2. Requisiti generali

**TST-R01. Un solo comando.** `uv run pytest` da un clone pulito esegue tutta la batteria senza rete, senza account e senza servizi esterni (SMTP/IMAP/LLM finti locali).

**TST-R02. CI a ogni push.** GitHub Actions su ogni push e pull request; una PR con test rossi non si unisce.

**TST-R03. Copertura minima.** ≥ 80 % complessiva; ≥ 90 % sui pacchetti `pec`, `scadenze`, `campagne` (limiti e scheduler) e `oscuramento`. La copertura non misura la correttezza: su `scadenze`, slot e `oscuramento` girano anche i test di mutazione (`mutmut`, settimanale), con ≥ 80 % di mutanti uccisi [S, soglia da confermare dopo la prima misura].

**TST-R04. Ogni bug corretto aggiunge un test.** La correzione di un bug entra solo con un test che fallisce prima e passa dopo, con il numero della issue nel nome o nella docstring (`test_issue_123_...`). Vale anche per i bug segnalati da utenti e per gli scostamenti trovati nei corpus.

**TST-R05. Test deterministici.** Niente orologio reale, niente rete, niente ordine casuale non fissato: tempo con `time-machine`, seme fisso per `hypothesis` in CI. Un test instabile si mette in quarantena con una issue entro 24 ore, non si ignora.

## 3. Test di unità

**TST-R10.** Ogni modulo ha test di unità su funzioni pure: composizione del messaggio (`EmailMessage`, 02 PEC-R10), parsing delle ricevute, calcolo dei termini, scelta dello slot, regole di oscuramento, validazione dei profili, generazione del PDF della richiesta.

**TST-R11. Test a proprietà** (`hypothesis`) dove c'è un invariante: la data di scadenza non precede mai quella di invio; lo scheduler non assegna mai due richieste allo stesso ente entro N giorni; il testo oscurato non contiene mai un valore del profilo.

## 4. Integrazione PEC con server finti

**TST-R20. SMTP finto.** Un fixture avvia aiosmtpd su `127.0.0.1` e porta casuale, con e senza TLS (certificato autofirmato generato nel test) e con AUTH. Si verifica: login con utente e password; messaggio ricevuto byte per byte uguale a quello registrato; errori 4xx (temporanei: ripresa) e 5xx (definitivi: pratica in revisione); disconnessione a metà.

**TST-R21. IMAP finto.** Il server di prova contiene le ricevute del corpus (§ 5). Si verifica: lettura, UID e `UIDVALIDITY` cambiato, messaggi duplicati scartati, ricevuta prima dell'accettazione, cartella con migliaia di messaggi, connessione persa e ripresa senza perdite.

**TST-R22. Configurazione della casella.** `aco pec prova-casella` (02 PEC-R07) contro i server finti: esito positivo; host sbagliato, porta sbagliata, TLS sbagliato, password sbagliata danno un messaggio chiaro in italiano e nessun invio. Nessun test dipende da un gestore PEC preciso (decisione H); gli eventuali preset dei gestori, se arriveranno, si provano solo come valori iniziali del modulo.

**TST-R23. Trasporto finto end-to-end.** `TrasportoFinto` genera ricevute con ritardi, perdite, duplicati e ordine invertito. Campagna di 1000 enti con tempo simulato: ogni pratica ha uno stato coerente, nessun ente riceve più di 1 richiesta ogni N giorni.

**TST-R24. Guasti.** Kill del worker fra l'invio SMTP e il commit (09 ARC-R06): nessun doppio invio, pratica in revisione. Kill del lettore IMAP a metà: nessun messaggio perso, duplicati scartati.

**TST-R25. PEC reale (a mano).** `pytest -m pec_reale` con una casella di prova configurata da chi lancia il test: un invio a sé stessi, ricezione di accettazione e consegna. Mai in CI.

## 5. Corpus PEC

**TST-R30.** Cartella `tests/dati/pec/` con un file `.eml` e un `.json` del risultato atteso per ogni busta.

**TST-R31. Ricevute reali anonimizzate.** Almeno una per tipo: accettazione, presa in carico, non accettazione, consegna completa/breve/sintetica, mancata consegna, preavviso di mancata consegna (12 h [da verificare sul DM 2/11/2005]), anomalia, rilevazione virus; da almeno 3 fornitori diversi, solo per varietà di formato del corpus (il codice resta indipendente dal fornitore, decisione H) [raccolta da fare con la casella di prova]. Si anonimizzano testo e indirizzi; alterare la busta firmata non cambia l'atteso, perché la firma non si verifica (D-32 del 9/12/2026, 02 § 8).

**TST-R32. Ricevute sintetiche.** Generate da uno script nel repository (`tests/dati/pec/genera.py`) secondo il DPR 68/2005 e le regole tecniche (DM 2/11/2005): servono a coprire i casi rari o malformati (XML `daticert.xml` mancante o non valido, codifiche strane, allegati annidati, `smime.p7s` assente).

**TST-R33.** Ogni ricevuta reale che il parser sbaglia in produzione entra nel corpus anonimizzata, con il suo test (TST-R04).

## 6. Termini

**TST-R40. Tabelle di date.** `tests/scadenze/casi.yaml`: per ogni caso tipo di pratica, data e ora di consegna, eventi intermedi (sospensioni, controinteressati, proroghe), data attesa. Verificati a mano dal revisore legale: la data attesa non si inventa, la fissa lui.

**TST-R41. Festività.** Casi a cavallo di: festività nazionali fisse e mobili (Pasqua e Pasquetta di più anni), 25 aprile, 1° maggio e 2 giugno di sabato o domenica, patrono locale se rilevante [da verificare con il revisore legale se il patrono conta], consegna dopo le 24 o in giorno festivo, fine mese, anno bisestile, cambio dell'ora legale. Regole di calcolo da 03.

**TST-R42.** Per ogni evento della tabella legale (E1–E12 della ricerca legale nella 09, ancora «da validare» [da verificare con il revisore legale]) esiste almeno un caso.

## 7. Limiti

**TST-R50. N giorni per ente.** Con `giorni_fra_richieste_per_ente` = 7: invio venerdì 4/12, tentativo martedì 8/12 e giovedì 10/12 → rifiutati; venerdì 11/12 (giorno N, 01 LIM-R02) → accettato. 20 thread che riservano lo stesso ente lo stesso giorno o in giorni diversi entro N (trigger `trg_slot_n_giorni`, 01 § 6): esattamente 1 riesce. Solleciti e riesami non consumano lo slot; uno slot `non_partito` resta consumato (D-07); la quota della casella invece non libera né consuma slot nuovi (TST-R51).

**TST-R51. Rate limit per casella** (decisione I). Esegue i casi di 02 PEC-R18h (fonte unica; qui si riassumono): limiti per minuto, ora e giorno mai superati; al superamento il messaggio resta in coda e riparte alla prima finestra libera; conteggio su `smtp_iniziato_il` nel giorno Europe/Rome; i 4xx contano, i mai partiti no (02 PEC-R05); niente logica per fornitore nel codice (02 PEC-R05b: si abbassa `max_per_giorno`). Un errore di superamento del fornitore (codici e parole chiave di 02 PEC-R18b) mette la casella in pausa con le attese di 02 PEC-R18c (5 min, 15 min, 45 min, 2 h 15 min, poi «domani»), slot mantenuto, niente `errore_invio`; dopo 5 pause la casella passa `sospesa` (02 § 4.2). Nessun messaggio perso o duplicato. Vale 02; 09 riga 361 e 01 LIM-R03 vanno allineate [da fare].

**TST-R52. Somma dei limiti.** Una campagna con più enti e una casella con limite basso: valgono insieme il limite per ente, per casella e per campagna (02 PEC-R06), e quello per dominio destinatario se acceso (04 LIM-05, nessun limite di default, decisione di Fabio del 2/12/2026): con il default 10 enti diversi sullo stesso dominio `pec.it` partono lo stesso giorno; con l'istanza a 3 partono in 4 giorni; acceso o stretto dalla campagna, il dominio fa da vincolo nel calendario e nel giro (04 LIM-R07, `tests/test_m4.py`); 04 LIM-10 va aggiornato ai limiti per minuto/ora/giorno [da fare]; il piano stimato dallo scheduler coincide con gli invii simulati.

## 8. Oscuramento

**TST-R60.** La batteria dell'oscuramento è definita in [15](15-anonimizzazione.md) (requisiti ANO e casi di test): testo, intestazioni, HTML, PDF con verifica a due vie (PyMuPDF e pypdf), p7m, regole con regex e timeout, accenti e apostrofi, indice di ricerca e API pubblica. I casi tradotti dai test di Alaveteli e froide tengono la fonte e la licenza in testa al file. Non-regressione sul codice riusato, con casi espliciti: froide `replace_custom` deve sostituire **tutte** le corrispondenze, non solo la prima; la regex email deve riconoscere `x@y.technology` e altri TLD lunghi (difetti descritti in 15).

**TST-R61. Scansioni e foto.** Esegue 15 § 9.3bis con l'extra `[ocr]` (job separato in CI, Tesseract `ita` installato): 0 valori del dizionario del profilo rimasti dopo il controllo indipendente di 15 § 4ter, compreso il caso «foto ruotata con rumore» che nella prova del 1/12/2026 lasciava CF, PEC e indirizzo.

**TST-R62. Firma e documento.** Le versioni pubbliche di richieste e risposte non contengono firma autografa né documento d'identità (14 FIR-R20, FIR-CA05); un test intercetta le chiamate LLM (05) e fallisce se nel contenuto inviato compaiono firma o documento.

**TST-R61. Controllo sulle uscite pubbliche.** Un test end-to-end pubblica una campagna di prova con un profilo noto e scandisce tutte le pagine pubbliche, l'API pubblica, il profilo MCP pubblico e gli export: nessun valore del profilo compare.

## 9. API e MCP

**TST-R70. API.** Lo schema OpenAPI è salvato in `docs/openapi.json`; un test fallisce se cambia senza cambiare la versione. Autorizzazione: un token vede solo le sue campagne private; senza token solo i dati pubblici. Webhook: firma, replay rifiutato, ripetizione dopo errore. `docs/openapi.json` non esiste ancora: si crea con la prima versione dell'API.

**TST-R71. MCP.** Con il client MCP della libreria (13): elenco di strumenti e risorse per profilo; il profilo pubblico non espone dati privati; gli strumenti vietati (13 § 5) non esistono; trasporto stdio e HTTP; audit registrato (13 § 7).

**TST-R72. ANAC.** Le segnalazioni ANAC non partono mai da sole (02 PEC-R15b): 1) il vincolo `CHECK (... approvato_da IS NOT NULL)` rifiuta un `messaggio_pec` di tipo `segnalazione` senza approvazione (nessuna 2FA, decisione G); 2) il trasporto lo rifiuta con `invio_abilitato = false` nella sezione ANAC della configurazione (09 riga 197); 3) l'unica via ammessa è `aco pec invia-segnalazione`: API, MCP, task huey e admin sono provati e rifiutati; 4) l'approvazione avviene solo da sessione web o CLI locale, mai con token API/MCP (07 SEC-R18), e scrive una riga di audit con utente, ora e messaggio. Basta **una** approvazione, del proprietario della campagna o titolare della pratica (decisione E; 03 WF-R40, 07 API-R15, 01 ANAC-R01): il test verifica che una sola approvazione sul PDF attuale basti e che un'approvazione su un PDF diverso non valga.

**TST-R73. LLM.** Fornitore finto con JSON valido, non valido e timeout: nessun crash, pratica in revisione. Test di contratto dei backend reali solo a mano (`-m llm_reale`).

## 10. End-to-end e modalità locale

**TST-R80. Percorso completo.** Con SMTP/IMAP finti e LLM finto: installazione, primo avvio, configurazione della casella, creazione del profilo, richiesta, invio, ricevute, risposta, classificazione, scadenza, sollecito, pubblicazione oscurata.

**TST-R81. Matrice di sistemi.** In GitHub Actions su `ubuntu-latest`, `macos-latest`, `windows-latest` con Python 3.12 (e la versione minima supportata): installazione con `uv`, `aco serve` ascolta solo su `127.0.0.1` (12 CA-LOC-31), cartella dati corretta per sistema, percorsi con spazi e accenti, arresto pulito, avvio dopo arresto brusco. Gli end-to-end del browser girano almeno su Linux.

**TST-R82. Permessi dei file e password PEC** (decisione J: niente cifratura). La password PEC sta solo in `casella_pec.password` (07 SEC-R01): nessun serializzatore API/MCP la espone e il campo del modulo web resta vuoto (07 SEC-R02); la stringa di prova non compare in log ed eventi (02 criterio 8). Su Linux e macOS `dati.db`, `segreti.env`, `web.env` e la cartella dati (e `/etc/aco` sul server, 12 LOC-R41, 09 CFG-R02) nascono con permessi 0600/0700 e l'avvio rifiuta permessi più larghi; su Windows si verifica che l'ACL non dia accesso ad altri utenti e che sia `uv run pytest` sia il programma funzionino dopo l'`icacls` (12) [da verificare come provarlo in CI].

## 11. Altri controlli

**TST-R90. Carico.** Su una macchina come 09 DEP-R01, 30 minuti: 50.000 pratiche [S], 500 invii/giorno simulati [S], web a 20 richieste/s [S] in lettura mentre il worker scrive. Nessun `database is locked` all'utente; p95 pagine pubbliche < 300 ms [proposta]; transazioni di scrittura < 100 ms [proposta]. Lancio settimanale, non a ogni push.

**TST-R91. Backup.** Copia della cartella o `accessocivico esporta`, ripristino, `PRAGMA integrity_check`.

**TST-R92. Licenze.** `pip-licenses` fallisce se compare una licenza incompatibile con AGPL-3.0; si controlla anche che il codice riusato (15, 11) abbia fonte e licenza nel file e nel `NOTICE`; la licenza MIT di froide, ancora [da verificare] in 09 riga 151, va confermata prima di includere il codice.

**TST-R94. Assenza di 2FA e cifratura** (decisioni G, J). Un test fallisce se `django-otp` o simili sono dipendenze dirette, se nei moduli compaiono requisiti 2FA, se il codice usa primitive di cifratura dei dati (`AESGCM`, `Fernet`, `Cipher(`, `hashlib.scrypt` per derivare chiavi), o se compaiono `ACO_CHIAVE_MASTER`, `segreti.env.enc`, `segreto_ref`. `cryptography` resta ammessa: serve a verificare le firme S/MIME delle ricevute PEC (02 § 1, PEC-R71), che non è cifratura.

**TST-R93. Accessibilità.** axe-core o pa11y sulle pagine pubbliche e sui moduli principali (WCAG 2.1 AA).

**TST-R94. Migrazioni.** Da un database della versione precedente si applicano le migrazioni senza perdita di dati.

## 12. Riallineamento con la 09

Nota: la 09 § 9 non contiene più i vecchi numeri (tabella storica, non verificabile sulla 09 attuale); la 09 riga 385 cita ancora «TST-R01/R03/R08/R09» con il significato vecchio e va aggiornata [da fare].

| Vecchio (09 § 9) | Nuovo (16) |
|---|---|
| TST-R01 copertura e CI | TST-R02, TST-R03 |
| TST-R02 parser PEC | TST-R30, R31 |
| TST-R03 scadenze | TST-R40–R42 |
| TST-R04 limite per ente | TST-R50 |
| TST-R05 trasporto finto | TST-R23 |
| TST-R06 guasti | TST-R24 |
| TST-R07 LLM | TST-R73 |
| TST-R08 ANAC | TST-R72 (senza 2FA) |
| TST-R09 carico | TST-R90 |
| TST-R10 API | TST-R70 |
| TST-R11 backup | TST-R91 |
| TST-R12 licenze | TST-R92 |
| TST-R13 accessibilità | TST-R93 |

I criteri di accettazione per fase della 09 (§ 10) citano i nuovi numeri.

## 13. Criteri di accettazione

- CA-TST-01: `uv run pytest` verde da clone pulito, senza rete, sui tre sistemi.
- CA-TST-02: copertura ai livelli di TST-R03.
- CA-TST-03: corpus PEC con tutti i tipi di TST-R31 da almeno 3 fornitori (varietà del corpus).
- CA-TST-04: tabella dei termini approvata dal revisore legale.
- CA-TST-05: TST-R61 verde su una campagna pubblica di prova.

## Fonti

- pytest: <https://docs.pytest.org/>
- aiosmtpd: <https://github.com/aio-libs/aiosmtpd>
- GreenMail: <https://github.com/greenmail-mail-test/greenmail>
- hypothesis: <https://hypothesis.readthedocs.io/>
- mutmut: <https://github.com/boxed/mutmut>
- Playwright per Python: <https://playwright.dev/python/>
- axe-core: <https://github.com/dequelabs/axe-core>
- GitHub Actions, matrice di sistemi: <https://docs.github.com/actions/using-jobs/using-a-matrix-for-your-jobs>
- DM 2/11/2005, regole tecniche PEC: <https://www.gazzettaufficiale.it/eli/id/2005/11/15/05A10641/sg> [URL da verificare]
- Licenze [da verificare]: hypothesis MPL-2.0 <https://github.com/HypothesisWorks/hypothesis>; mutmut BSD-3-Clause <https://github.com/boxed/mutmut>; time-machine MIT <https://github.com/adamchainz/time-machine>; Playwright Apache-2.0 <https://github.com/microsoft/playwright-python>
- DPR 68/2005 (PEC): <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.del.presidente.della.repubblica:2005-02-11;68>

## Registro delle revisioni

- **0.1 (1/12/2026).** Prima stesura (decisione L): livelli, corpus PEC, termini, limiti per ente e per casella (decisione I), rimando a 15, API/MCP, matrice Linux/macOS/Windows, copertura, «ogni bug un test». Riassorbe e rinumera il § 9 della 09.
- **0.2 (1/12/2026).** Revisione avversaria: dichiarati i disallineamenti con 05, 07, 09, 10, 11, 12, 14 e test di assenza TST-R94; TST-R72 allineato a 02 PEC-R15b (CLI unica, CHECK, audit, solo sessione web); TST-R51 rimanda a 02 PEC-R18h (pause, `sospesa`, 4xx, Europe/Rome, tolto `conta_ricevute`); confine N giorni corretto; domini condivisi; CLI `aco`; `time-machine` unico; presa in carico; non-regressione sul codice riusato; TST-R62 firma e LLM; soglie marcate [S]/[proposta]; licenze e fonti.
- **0.7 (9/12/2026).** TST-R31: le firme non si verificano (D-32), alterare la busta non cambia l'atteso; test degli scambi della pratica in `tests/test_scambi.py` e axe-core sulla conversazione in `tests/test_browser.py`.
- **0.6 (2/12/2026).** TST-R52: nessun limite per dominio di default (decisione di Fabio); test `test_default_nessun_limite_per_dominio` e `test_limite_dominio_acceso_da_istanza`.
- **0.5 (2/12/2026, superata dalla 0.6).** TST-R52: limite per dominio a 3 di default (04 LIM-R07 0.9, scenario prudente) e scenario «senza limite» con l'istanza a 0; test `test_default_limite_per_dominio` e `test_scenario_senza_limite_per_dominio`.
- **0.4 (2/12/2026, corretta dalla 0.5).** TST-R52: limite per dominio disattivo di default (era una proposta, non una decisione di Fabio).
- **0.3 (1/12/2026).** TST-R61: scansioni e foto per l'oscuramento (15 v0.2).
