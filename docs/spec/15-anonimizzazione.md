---
title: "Specifica tecnica 15: oscuramento dei dati personali per la pubblicazione"
description: "Oscuramento dei dati del richiedente e di terzi prima di pubblicare richieste e risposte nelle campagne pubbliche: strada ibrida (pochi pezzi riusati da Alaveteli e froide, resto scritto da noi), testo, intestazioni, PDF con rimozione vera del testo, p7m, revisione umana, requisiti ANO-Rnn, batteria di test e criteri di accettazione."
---

# 15. Oscuramento dei dati personali per la pubblicazione

**Versione 0.1 (1/12/2026), bozza.** Attua la decisione di Fabio del 1/12/2026 (K, L): prima di pubblicare richieste e risposte di una campagna pubblica si oscurano i dati del richiedente e di terzi. Si valuta il riuso di froide (Open Knowledge Foundation Germania) e Alaveteli (mySociety). Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio]**.

Vale il principio «easy life» del 1/12/2026: nessuna cifratura di base dati o file (decisione J), nessuna 2FA (decisione G). L'oscuramento serve solo a ciò che si **pubblica**; gli originali restano privati, protetti dai permessi dei file.

Collegamenti: tabella `documento_ricevuto` e DOC-R01 in [01 § 5.9](01-dominio-dati.md#59-documenti-ricevuti), GDPR-R03 in [01](01-dominio-dati.md), coda di revisione `pubblicazione` in [08](08-trasparenza-notifiche-ui.md), API pubblica in [07](07-api-sicurezza.md), MCP in [13](13-mcp.md) (MCP-R16), librerie in [11](11-componenti-riusati.md), firma mai pubblica in [14](14-firma-autografa.md).

## 1. Decisione: strada ibrida

Abbiamo valutato tre strade (ricerche del 1/12/2026 su froide ramo `main` e Alaveteli ramo `develop`).

| Strada | Voto | Perché |
|---|---|---|
| 1. Solo riuso del codice | 5/10 | Copiamo anche i difetti (`replace_custom` di froide guarda solo la prima corrispondenza; regex email di Alaveteli che non prende `x@y.technology`), le dipendenze pesanti (ImageMagick, reportlab, django-filingcabinet) e PDF che diventano immagini enormi (froide #316). Nessuno dei due oscura in automatico il nome del richiedente con le sue varianti, né ha codice fiscale, PEC, IBAN, p7m. |
| 2. Tutto scritto da noi | 7/10 | Controllo pieno e regole italiane, ma rifacciamo cose già risolte (tabella degli accenti, semantica delle regole) e perdiamo i casi di test già pronti. |
| **3. Ibrido (scelta)** | **8/10** | Riusiamo pochi pezzi piccoli e autocontenuti, citando fonte e licenza; scriviamo noi la parte italiana e quella più rischiosa; traduciamo i test esistenti. |

Motivo di fondo: un errore costa in modo asimmetrico. Pubblicare un nome per sbaglio è un problema serio di dati personali; oscurare troppo è un fastidio. Quindi la regola centrale è **«se fallisce, non si pubblica»**, e prima di pubblicare c'è sempre una persona che guarda.

## 2. Cosa si oscura e dove

### 2.1 Dati

| Dato | Da dove si prende | Come si trova |
|---|---|---|
| Nome e cognome del richiedente | profilo ([10](10-profilo-documenti-estensioni.md)) | regole generate, con varianti (§ 3.2) |
| Email e PEC del richiedente, caselle della piattaforma | profilo, caselle configurate ([02](02-pec.md)) | testo letterale, più regex email generica |
| Codice fiscale | profilo e regex | regex più controllo del carattere di controllo; omocodie [da verificare] |
| IBAN | regex | regex più controllo mod 97 |
| Telefoni | profilo e regex | regex italiane, con e senza +39 |
| Indirizzo postale | profilo | righe del profilo, spazi e abbreviazioni normalizzati (via/v., n./civico) |
| Numero del documento d'identità | profilo | testo letterale |
| Token e URL segreti della piattaforma | configurazione | testo letterale |
| Firme e saluti nelle risposte dell'ente | testo | regex italiane per chiusure («Distinti/Cordiali saluti») |
| Nomi di terzi (funzionari, altri cittadini) | non noti | **solo segnalati** per la revisione umana, mai pretesi completi |

### 2.2 Oggetti

| Oggetto | Trattamento |
|---|---|
| Testo dei messaggi (richiesta inviata, risposte) | oscuramento del testo (§ 3) |
| Intestazioni pubblicate (oggetto, mittente, destinatario) | oscuramento del testo; il mittente PEC del richiedente diventa «[richiedente]» |
| HTML | conversione in testo, poi oscuramento; non si pubblica l'HTML originale |
| PDF con testo | rimozione vera del testo con PyMuPDF (§ 4) |
| PDF scansionato o immagine | nessuna pubblicazione automatica: oscuramento a mano con riquadri o `non_pubblicabile` |
| `.p7m` | si estrae il contenuto e lo si tratta come gli altri file; il `.p7m` originale **non si pubblica mai** (il certificato contiene nome e codice fiscale) |
| Zip, office, altri formati | `non_pubblicabile` finché non c'è un trattamento testato [proposta: conversione in PDF in una versione successiva] |
| PDF generati da noi (richiesta, sollecito) | la versione pubblica si **rigenera** senza dati personali e senza firma ([14](14-firma-autografa.md)), non si oscura il PDF firmato |
| Indice di ricerca e API pubblica | contengono solo il testo oscurato (Alaveteli issue #9583: l'indice teneva il testo originale) |

## 3. Algoritmo per il testo

### 3.1 Passi

1. **Normalizzazione per la ricerca**: NFKC, apostrofi tipografici → `'`, spazi non separabili e a capo → spazio. Si tiene la mappa delle posizioni sul testo originale, così si sostituisce l'originale e non la copia normalizzata.
2. **Regole**, in quest'ordine (dal più certo al più generico, ispirato a `redact_plaintext` di froide e a `applicable_censor_rules` di Alaveteli):
   1. maschere di sistema: caselle della piattaforma, token, URL segreti;
   2. dati del richiedente generati dal profilo (§ 3.2);
   3. regex generiche: email, PEC, codice fiscale, IBAN, telefoni;
   4. regole della pratica, della campagna, dell'ente, globali (§ 3.3);
   5. solo nelle risposte dell'ente: saluto iniziale e firma dopo la formula di chiusura (come froide `redact_closing=is_response`).
3. Ogni regola usa il pacchetto `regex` con `timeout=` (il modulo `re` non ha tempo limite). Un timeout porta il documento in `oscuramento_fallito`.
4. Sostituzione con etichette leggibili: «[nome del richiedente]», «[email]», «[codice fiscale]», «[IBAN]», «[telefono]», «[indirizzo]», «[firma]», «[oscurato]».
5. **Controllo finale**: sul testo oscurato si ricercano di nuovo tutti i valori del profilo (normalizzati, senza accenti). Se ne resta uno, stato `oscuramento_fallito`.
6. Si salva la copia oscurata accanto all'originale e si registra ogni oscuramento applicato (§ 5).

### 3.2 Varianti del nome del richiedente

Generate dal profilo (in froide la stessa idea è `get_user_redactions`, ~20 righe; in Alaveteli manca, issue #8808):

- nome completo in ordine diretto e inverso, con 0 o più spazi/a capo fra le parti;
- iniziale + cognome («M. Rossi», «M.Rossi»), cognome + iniziale;
- nomi e cognomi composti, ciascuna parte e l'insieme;
- apostrofi dritti e tipografici («D'Angelo», «D’Angelo», «D Angelo»);
- accenti ignorati con la tabella degli accenti («Nicolò» = «Nicolo»);
- maiuscole ignorate.

Regola sui nomi comuni («Rosa», «Marino»): il **nome completo** si oscura sempre; il **cognome da solo** si oscura solo vicino a nome, iniziale o titolo (Sig., Sig.ra, Dott., Avv.) oppure se non è in un elenco di parole comuni [proposta]; il **nome da solo** si segnala per la revisione, non si oscura in automatico. Proposta più prudente, se Fabio preferisce: oscurare anche il cognome da solo ovunque, accettando i falsi positivi [decisione di Fabio].

### 3.3 Regole aggiuntive

Semantica presa da Alaveteli (`censor_rule.rb`, `censor_rule/regexp.rb`), reimplementata:

- campi: ambito (pratica, campagna, ente, globale), testo, `regex` sì/no, maiuscole sì/no, accenti ignorati sì/no, sostituzione, scadenza, autore, motivo;
- testo letterale con escape; regex non valida o con timeout sul testo di prova **rifiutata al salvataggio**;
- nota: Ruby `m` corrisponde a Python `DOTALL`, non a `MULTILINE`.

## 4. Algoritmo per i PDF

1. Si apre con **PyMuPDF**. Se il PDF è protetto da password o non si apre: `non_pubblicabile`.
2. Si estrae il testo per pagina. Una pagina senza testo estraibile (scansione) manda il documento in revisione a mano: si possono disegnare riquadri o scegliere `non_pubblicabile`. Nessuna pubblicazione automatica.
3. Si applicano le regole del § 3 al testo estratto; per ogni occorrenza si cercano i riquadri sulla pagina (`search_for` e posizioni delle parole) e si aggiunge `add_redact_annot`.
4. `apply_redactions()` toglie davvero testo e immagini sotto i riquadri, senza trasformare la pagina in immagine (evita froide #316). Si rimuovono metadati, allegati incorporati, annotazioni, campi modulo, JavaScript e livelli nascosti.
5. **Ripiego**: se `apply_redactions` fallisce su una pagina, solo quella pagina diventa immagine a 200-300 dpi con riquadri neri (metodo di froide `redaction.py`, rifatto con PyMuPDF, senza ImageMagick).
6. **Verifica**: si estrae il testo dal PDF risultante (con PyMuPDF **e** con pypdf, due vie indipendenti) e si cercano tutti i valori oscurati. Se ne compare uno: `oscuramento_fallito`, il file non si pubblica.
7. Scartato il metodo di Alaveteli (modifica dei byte con pdftk): fallisce senza segnalarlo con font a sottoinsiemi e testo per glifi (issue #277, #5966).

## 5. Dati e stati

Si estende `documento_ricevuto` ([01 § 5.9](01-dominio-dati.md#59-documenti-ricevuti)) e si aggiunge lo stesso trattamento ai messaggi inviati e ricevuti pubblicati [da allineare in 01].

- Stati di `oscuramento`: `da_fare`, `proposto` (automatico fatto, attende revisione), `fatto` (approvato), `non_serve`, `fallito`, `non_pubblicabile`. Si aggiungono `proposto` e `fallito` al `CHECK` di 01 [da allineare in 01]. Solo `fatto` e `non_serve` permettono `pubblico=1` (DOC-R01).
- Copia oscurata salvata (`blob_oscurato`, `testo_oscurato`) accanto all'originale e **rigenerabile** (schema di froide `message.py`).
- Tabella `regola_oscuramento` (campi del § 3.3) e tabella `oscuramento_applicato` (regola, oggetto, campo, numero di occorrenze, versione dell'algoritmo, data), come `censor_rule_redactions` di Alaveteli. Il registro **non** contiene il testo oscurato.

## 6. Revisione umana

- Nessun documento o messaggio diventa pubblico senza l'approvazione di una persona con ruolo di proprietario della campagna (coda `pubblicazione` di [08](08-trasparenza-notifiche-ui.md)).
- La schermata mostra affiancati originale e proposta, con le parti oscurate evidenziate, e le **segnalazioni** (nomi propri non riconosciuti, numeri lunghi, parole con maiuscola dopo «Sig.», «Dott.» e simili).
- Chi rivede può: approvare; aggiungere riquadri o parole da oscurare (oscuramento a mano parola per parola, eventualmente con `get_diff_chunks` di froide, § 7); creare una regola; segnare `non_pubblicabile`.
- Il richiedente può sempre chiedere il ritiro di un documento pubblicato (ritiro in [08](08-trasparenza-notifiche-ui.md)).

## 7. Pezzi riusati, licenze e attribuzione

Il nostro codice è AGPL-3.0. Ogni file con codice adattato da altri porta in testa fonte, URL, SHA del commit di origine [da fissare al momento della copia] e avviso di licenza. Il file `NOTICE` alla radice elenca tutti i pezzi riusati.

| Pezzo | Fonte | Licenza | Come |
|---|---|---|---|
| Tabella degli accenti (~60 righe) e i suoi 19 casi di test | Alaveteli [`app/models/censor_rule/diacritics/diacritic_expander.rb`](https://github.com/mysociety/alaveteli/blob/develop/app/models/censor_rule/diacritics/diacritic_expander.rb) | AGPL-3.0 o successiva | tradotta in Python; nota «Copyright (c) UK Citizens Online Democracy» |
| Semantica delle regole | Alaveteli [`app/models/censor_rule.rb`](https://github.com/mysociety/alaveteli/blob/develop/app/models/censor_rule.rb) | AGPL-3.0 o successiva | idea reimplementata, nessuna riga copiata |
| `replace_word` (delimitatori di parola), `remove_closing`, ordine di `redact_plaintext` | froide [`froide/helper/text_utils.py`](https://github.com/okfde/froide/blob/main/froide/helper/text_utils.py) | MIT | adattati, tolto Django; si tiene l'avviso MIT nel file e in `NOTICE` |
| `get_diff_chunks` (facoltativo, per oscuramento a mano) | froide [`froide/helper/text_diff.py`](https://github.com/okfde/froide/blob/main/froide/helper/text_diff.py) | MIT | solo se si fa l'oscuramento parola per parola |
| Casi di test (34 + 79) | Alaveteli `spec/lib/alaveteli_text_masker_spec.rb`, `spec/models/censor_rule_spec.rb` | AGPL-3.0 o successiva | tradotti in pytest, solo quelli validi per il nostro modello |
| PDF di prova (ritagliati, ruotati, con password) | froide `froide/tests/testdata/redaction-test-*.pdf` | MIT [da verificare che i file di prova siano coperti] | copiati in `tests/anonimizzazione/pdf/` |
| Schema «originale + copia rigenerabile», stato «fallito», registro | froide `foirequest/models/message.py`, Alaveteli `foi_attachment/maskable.rb` | — | scelte di progetto, non codice |

**Non si riusano**: `replace_custom` di froide (difetto della prima corrispondenza), `redaction.py` di froide (ImageMagick, reportlab, django-filingcabinet con licenza [da verificare]), il mascheramento binario dei PDF di Alaveteli, l'interfaccia Vue di froide.

**Librerie** (da registrare in [11](11-componenti-riusati.md)): `regex` (Apache-2.0) per timeout e Unicode; PyMuPDF (AGPL-3.0 o commerciale, compatibile con la licenza AGPL [da verificare la versione]); `python-stdnum` (LGPL-2.1+) facoltativo per codice fiscale e IBAN; pypdf (già presente) per la seconda verifica. **Escluse**: Presidio e spaCy (pesanti, e il nome del richiedente lo conosciamo già), ImageMagick.

Esempio di intestazione:

```python
# Adattato da froide, froide/helper/text_utils.py (replace_word, remove_closing)
# https://github.com/okfde/froide/blob/<SHA>/froide/helper/text_utils.py
# Copyright (c) Open Knowledge Foundation Deutschland e contributori. Licenza MIT:
# <testo dell'avviso MIT>. Modifiche: Accesso Civico Online, AGPL-3.0.
```

## 8. Requisiti

- **ANO-R01** Nessun contenuto (testo, intestazione, allegato) di una campagna pubblica diventa pubblico se il suo stato di oscuramento non è `fatto` o `non_serve`, e mai senza approvazione umana (§ 6).
- **ANO-R02** Si pubblica sempre e solo la copia oscurata; l'originale resta privato e intatto.
- **ANO-R03** La copia oscurata è rigenerabile: cambiare una regola ricalcola le copie non ancora pubblicate e segnala quelle già pubblicate per una nuova revisione.
- **ANO-R04** Indice di ricerca, API pubblica, MCP, sito statico e open data ricevono solo testo oscurato.
- **ANO-R05** Le regole del richiedente si generano dal profilo con tutte le varianti del § 3.2.
- **ANO-R06** Regex per email (domini lunghi e internazionalizzati), PEC, codice fiscale, IBAN con mod 97, telefoni italiani.
- **ANO-R07** Le caselle della piattaforma, i token e gli URL segreti si tolgono sempre.
- **ANO-R08** Ordine di applicazione fisso come al § 3.1, documentato e testato.
- **ANO-R09** Ogni regola ha tempo limite (`regex`, `timeout=`, proposta 2 s per documento e regola); un timeout porta a `fallito`.
- **ANO-R10** Le regole aggiunte a mano hanno la semantica del § 3.3; una regex non valida è rifiutata al salvataggio.
- **ANO-R11** Il controllo finale (§ 3.1 p. 5) ricerca tutti i valori del profilo nel risultato; una sola presenza porta a `fallito`.
- **ANO-R12** Firma e saluti dell'ente si tolgono solo nelle risposte dell'ente, non nelle richieste.
- **ANO-R13** I PDF con testo si oscurano con PyMuPDF togliendo davvero il testo; metadati, allegati incorporati, annotazioni, moduli e JavaScript si eliminano.
- **ANO-R14** Dopo l'oscuramento il testo del PDF si estrae con due librerie diverse; se compare un valore oscurato, `fallito`.
- **ANO-R15** PDF senza testo, protetti da password o non apribili non si pubblicano in automatico.
- **ANO-R16** Il `.p7m` originale non si pubblica mai; il contenuto estratto segue le regole del suo formato.
- **ANO-R17** Formati senza trattamento testato sono `non_pubblicabile`.
- **ANO-R18** I PDF generati dalla piattaforma hanno una versione pubblica rigenerata senza dati personali né firma.
- **ANO-R19** Ogni oscuramento applicato è registrato (regola, oggetto, campo, occorrenze, versione dell'algoritmo, data) senza il testo oscurato.
- **ANO-R20** I nomi di terzi non noti si segnalano nella revisione; non si promette di oscurarli in automatico.
- **ANO-R21** Ogni file con codice di terzi ha l'intestazione del § 7 e una riga in `NOTICE`.
- **ANO-R22** Nessuna cifratura dei dati: la protezione degli originali sono i permessi dei file (decisione J).

## 9. Batteria di test

Cartella `tests/anonimizzazione/`, pytest. Corpus **sintetico** (nomi e dati inventati, codici fiscali e IBAN validi ma generati); mai dati reali nel repository.

### 9.1 Casi tabellari (`test_testo.py`, `test_regole.py`)

| Gruppo | Casi |
|---|---|
| Nome | ordine diretto e inverso, «M. Rossi», MAIUSCOLO, a capo nel mezzo, nome e cognome composti, «D'Angelo»/«D’Angelo», «Nicolò»/«Nicolo», nome dentro HTML |
| Falsi positivi | «Rosa» fiore, «Marino» aggettivo, «Via Rossi» (via intitolata): comportamento atteso esplicito e misurato |
| Email | in frase, a fine frase, `x@y.technology`, dominio internazionalizzato, in HTML, in UTF-16 |
| Dati italiani | codice fiscale (anche omocodico [da verificare]), IBAN valido e non valido, telefoni con e senza +39, PEC |
| Testo delle risposte | «Gentile Sig.ra…», «Distinti saluti» + firma tolta solo nelle risposte |
| Sistema | casella della piattaforma, token, URL segreti |
| Regole | regex non valida rifiutata, ordine rispettato, regola scaduta non applicata, timeout → `fallito` |
| Alaveteli | casi tradotti da `alaveteli_text_masker_spec.rb`, `censor_rule_spec.rb`, `diacritic_expander_spec.rb` |

### 9.2 Test a proprietà (`hypothesis`)

Per ogni profilo generato e ogni variante del § 3.2 inserita in un punto qualunque di un testo casuale, il testo oscurato non contiene il nome (normalizzato e senza accenti).

### 9.3 PDF (`test_pdf.py`)

PDF con testo (testo non più estraibile con due librerie), font a sottoinsiemi, pagina ruotata, pagina ritagliata, con password, scansionato (non pubblicato), con metadati e allegati incorporati (tolti), `.p7m` (contenuto estratto e oscurato, originale mai pubblicato), ripiego in immagine.

### 9.4 Corpus e non-regressione

- `tests/anonimizzazione/corpus/`: almeno 100 documenti sintetici [proposta] (richieste, risposte, dinieghi, PDF), ognuno con un `.json` che elenca i valori che devono sparire.
- **Metrica**: fughe del nome e dei dati del richiedente sul corpus = **0**. Si misurano anche gli oscuramenti in più (falsi positivi) e si riportano, senza soglia bloccante [proposta].
- Ogni errore trovato in produzione diventa un caso del corpus prima della correzione.
- Test di integrazione: API pubblica, indice di ricerca e MCP non restituiscono mai un valore del corpus.

## 10. Criteri di accettazione

| ID | Criterio |
|---|---|
| ANO-CA1 | Zero fughe sul corpus (§ 9.4) e sui test a proprietà con almeno 1000 esempi. |
| ANO-CA2 | Tutti i casi del § 9.1 e § 9.3 passano. |
| ANO-CA3 | Copertura delle righe del modulo di oscuramento ≥ 95 % [proposta]. |
| ANO-CA4 | Un documento `fallito`, `da_fare`, `proposto` o `non_pubblicabile` non è raggiungibile da API pubblica, sito, MCP o indice (test di integrazione). |
| ANO-CA5 | `NOTICE` e intestazioni presenti per ogni pezzo del § 7. |
| ANO-CA6 | Nessuna dipendenza da Presidio, spaCy, ImageMagick o Django. |

## 11. Aperto

- Nome da solo e cognome da solo: quanto oscurare in automatico (§ 3.2) [decisione di Fabio].
- Conferma della licenza di PyMuPDF nella versione scelta e dei file di prova di froide [da verificare].
- SHA dei commit di origine da fissare al momento della copia [da verificare].
- Allineamenti in 01 (nuovi stati, tabelle `regola_oscuramento` e `oscuramento_applicato`), 08 (schermata di revisione), 11 (librerie), 13 (MCP solo testo oscurato).

## 12. Registro delle revisioni

| Versione | Data | Modifica |
|---|---|---|
| 0.1 | 1/12/2026 | Prima stesura: strada ibrida, requisiti ANO-R01..R22, batteria di test, criteri di accettazione. |
