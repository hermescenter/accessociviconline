---
title: "Specifica tecnica 15: oscuramento dei dati personali per la pubblicazione"
description: "Oscuramento dei dati del richiedente e di terzi prima di pubblicare richieste e risposte nelle campagne pubbliche: strada ibrida (pochi pezzi riusati da Alaveteli e froide, resto scritto da noi), testo, intestazioni, PDF con rimozione vera del testo, p7m, revisione umana, requisiti ANO-Rnn, batteria di test e criteri di accettazione."
---

# 15. Oscuramento dei dati personali per la pubblicazione

**Versione 0.3 (9/12/2026), bozza; prima attuazione minima nel § 12 (#21).** La 0.2 imposta tutto sui **dati noti del mittente** (§ 1bis) ed estende l'oscuramento a PDF scansionati e fotografie (§ 4bis). Versione 0.1 come base. Attua la decisione di Fabio del 1/12/2026 (K, L): prima di pubblicare richieste e risposte di una campagna pubblica si oscurano i dati del richiedente e di terzi. Si valuta il riuso di froide (Open Knowledge Foundation Germania) e Alaveteli (mySociety). Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio]**.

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

## 1bis. Principio: si cercano valori noti, non «dati personali qualsiasi»

Il software **conosce già** i dati del mittente, perché sono nel profilo ([10](10-profilo-documenti-estensioni.md)): nome, cognome, codice fiscale, indirizzo, PEC, email, telefono, numero del documento, ente rappresentato, immagine della firma ([14](14-firma-autografa.md)). Il problema quindi non è riconoscere entità (NER), ma **trovare con altissima affidabilità valori noti e le loro varianti** in testo, PDF, scansioni e foto. Ne seguono tre scelte:

1. **Dizionario di varianti** generato dal profilo (§ 3.2), unico per tutti i tipi di documento.
2. **Corrispondenza esatta e approssimata** (RapidFuzz) su testo normalizzato e concatenato, con mappa carattere → riquadro: deterministica e testabile.
3. **Controllo finale indipendente** (§ 4ter) che blocca la pubblicazione: l'affidabilità viene da questa regola, non da un modello. I modelli (§ 4quater) sono solo una seconda rete facoltativa, per ciò che non è testo (firma, volto) e per i dati di terzi.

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
| PDF scansionato, fotografia (JPG, PNG, HEIC, TIFF) | OCR con coordinate, corrispondenza approssimata, riquadri, **appiattimento in immagine** (§ 4bis); sempre in revisione umana; con extra `[ocr]` non installato: oscuramento a mano o `non_pubblicabile` |
| Email (testo, HTML, intestazioni, PEC) | si pubblica solo il corpo testo ricostruito e una whitelist di intestazioni (data, oggetto oscurato); `daticert.xml` e `smime.p7s` mai; immagini inline alla pipeline immagini (§ 4bis) |
| Nomi dei file | rinominati con progressivo o sha256; il nome originale passa per lo stesso dizionario |
| `.p7m` (anche annidati) | estrazione ricorsiva con limite di profondità (asn1crypto); il contenuto segue il suo formato; il `.p7m` originale **non si pubblica mai** (il certificato contiene nome e codice fiscale). PAdES: campi firma (`/Sig`, widget, certificato in `/Contents`) rimossi |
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
- maiuscole ignorate;
- **codice fiscale**: intero, con spazi o trattini, a metà (i 9 e i 7 caratteri, come li spezza l'OCR), con la mappa delle confusioni OCR (0/O, 1/I/L, 5/S, 8/B, 2/Z) **solo** nelle posizioni numeriche e le lettere di omocodia (LMNPQRSTUV); dal CF si derivano data e comune di nascita, cercati vicino al nome;
- **email e PEC**: intera, parte locale e dominio separati, `[at]`/`[dot]`, con spazi attorno a `@`, spezzata su due righe (confronto sulla stringa concatenata), entità HTML (`&#64;`) e quoted-printable decodificati prima;
- **telefono**: confronto sulle sole cifre (ultime 8-10), con +39 / 0039 / 39 e separatori `. - /`;
- **indirizzo**: diviso in parti (toponimo, civico, CAP, comune, provincia) con abbreviazioni (via/v., n./civico); una parte si oscura se è a meno di N parole da un'altra [proposta N = 8]; il CAP del mittente sempre;
- **numero del documento** e **ente rappresentato**: letterali, più versione senza spazi; MRZ con check digit;
- **slug** per i nomi dei file (`rossi_mario`, `RossiM`).

Il dizionario è un oggetto unico (`varianti_profilo`) usato da tutte le pipeline e dal controllo finale; si rigenera quando cambia il profilo.

**Nome e cognome da soli nelle scansioni e nelle foto**: nella prova pratica (§ 9.5) un «Mario» isolato è sfuggito. Nelle pagine OCR si oscurano **sempre** anche nome e cognome da soli, accettando gli oscuramenti in eccesso; nel testo nativo resta la regola sotto [proposta per Fabio].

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

Dettagli 0.2 per i PDF con testo (tutto PyMuPDF, nessun pezzo nuovo):

- ricerca su `get_text("rawdict")`: stringa normalizzata della pagina (ligature espanse, sillabazione a fine riga ricomposta, spazi compressi) con mappa carattere → riquadro; le varianti (§ 3.2) si cercano sulla stringa e i quad tornano ai caratteri (gestisce testo ruotato e su più righe);
- prima della redazione `doc.bake()` appiattisce annotazioni e widget (FreeText, Stamp, valori `/V` dei moduli), poi `add_redact_annot` + `apply_redactions(images=PDF_REDACT_IMAGE_PIXELS)`; si estrae su tutto il MediaBox, non solo il CropBox;
- pulizia: `doc.scrub()` con tutte le opzioni (metadati, XMP, file incorporati, JavaScript, link, miniature, livelli OCG), `set_toc([])`, `save(garbage=4, deflate=True, clean=True, incremental=False)`;
- **pagina sospetta** (font senza ToUnicode, Type3: quota alta di caratteri fuori alfabeto, o OCR della pagina renderizzata che non coincide col testo estratto) → la pagina passa alla pipeline del § 4bis e si appiattisce;
- **modalità paranoica** [proposta di default per le campagne pubbliche, decisione di Fabio]: dopo la redazione ogni pagina si rasterizza (`get_pixmap`, 150-200 dpi) e si ricompone un PDF di sole immagini, come fa Dangerzone ma senza container; garantisce che non resti testo nascosto (bianco su bianco, fuori pagina, sotto immagini, JBIG2/SMask).

## 4bis. PDF scansionati e fotografie (extra `[ocr]`)

1. **Normalizzazione**: TIFF multipagina pagina per pagina; HEIC con `pillow-heif`; rotazione EXIF applicata e poi EXIF scartato (si salva sempre un'immagine **nuova** con Pillow, mai l'originale con le sue miniature).
2. **Raddrizzamento** delle foto con OpenCV (`opencv-python-headless`): contorno del foglio, `getPerspectiveTransform`, deskew, binarizzazione adattiva. Per i PDF scansionati OCRmyPDF `-l ita --deskew --rotate-pages`.
3. **OCR con coordinate, due motori**: Tesseract `ita` (via OCRmyPDF per i PDF, `pytesseract.image_to_data` per le immagini) **e** RapidOCR (ONNX, senza PyTorch). Si **uniscono** i riquadri: oscurare in più costa poco, mancare un dato costa molto.
4. **Corrispondenza**: stringa concatenata senza separatori con mappa carattere → parola (così `RSSMRA80A` | `01H501U` su due parole si trova), RapidFuzz `partial_ratio`/Levenshtein con soglie per tipo [proposta: CF e numero documento distanza ≤ 2 dopo la mappa delle confusioni; nomi ≥ 85; valori lunghi in verifica ≥ 75], frammenti del § 3.2.
5. **Elementi non testuali**: immagine della firma configurata cercata con `cv2.matchTemplate` multiscala e ORB + omografia; zona attorno a «firma», «In fede», «Il dichiarante» sempre oscurata; volto (se l'extra `[visione]` è installato, § 4quater). **Documento d'identità** riconosciuto (MRZ, «CARTA D'IDENTITÀ», volto + tessera): si oscura **tutta** l'immagine del documento.
6. **Riquadri** neri pieni sui pixel e **appiattimento**: l'output è sempre un'immagine (o PDF di sole immagini) senza strato di testo; lo strato OCR in ingresso (anche quello «sandwich» ricevuto dall'ente, testo invisibile render mode 3) si butta.
7. **Pagina non verificabile**: confidenza media Tesseract sotto soglia [proposta 60], motori discordi, inchiostro non classificato → la pagina va in revisione umana o si oscura per intero. «0 fughe» su una pagina illeggibile vale «non verificabile», non «pulita».

## 4ter. Controllo finale indipendente (blocca la pubblicazione)

Il controllo **non** deve usare gli stessi strumenti del cercatore: nella prova pratica (§ 9.5) una verifica a stringa esatta con lo stesso OCR dava «0 fughe» mentre CF, PEC e indirizzo erano ancora leggibili.

1. Riapertura del file **salvato**; testo estratto con PyMuPDF e pypdf (PDF con testo) e grep sui byte decompressi (`pikepdf`/`qpdf --qdf --object-streams=disable` nei test).
2. Su ogni pagina e immagine (anche le immagini estratte con `extract_image`): nuovo OCR col **motore diverso** da quello che ha guidato la redazione (RapidOCR se ha guidato Tesseract e viceversa).
3. Ricerca approssimata di **tutto** il dizionario sul testo concatenato, con soglia più bassa del cercatore, frammenti compresi.
4. Metadati, nome del file, campi firma, allegati incorporati: ricerca del dizionario.
5. Esito: `pulito` solo se nessuna variante compare e ogni pagina è verificabile; altrimenti `fallito` (il file non si pubblica) e la pagina va in revisione.

## 4quater. Piccoli modelli facoltativi (seconda rete)

Non sostituiscono la corrispondenza dei valori noti e non bastano da soli; servono per ciò che non è testo e per i dati di terzi. Tutti in extra, nessuno con licenza incompatibile.

| Uso | Strumento | Licenza | Extra |
|---|---|---|---|
| Volto su documenti fotografati | [YuNet, opencv_zoo](https://github.com/opencv/opencv_zoo) (~300 KB, solo `opencv-python-headless`) | Apache-2.0 | `[visione]` |
| Firma a penna (non quella configurata) | [tech4humans/yolov8s-signature-detector](https://huggingface.co/tech4humans/yolov8s-signature-detector) esportato in ONNX ed eseguito con onnxruntime, senza ultralytics [da verificare l'export] | AGPL-3.0 (scheda HF) [da verificare] | `[visione]` |
| Dati di terzi nel testo | [GLiNER](https://github.com/urchade/GLiNER) con `urchade/gliner_multi_pii-v1` (porta PyTorch, ~0,5-1 GB [da verificare]); solo **segnalazioni** per la revisione (ANO-R20) | Apache-2.0 | `[ner]` |
| Secondo controllo sulle pagine-immagine («compare ancora il nome X? c'è una firma?») | [Florence-2](https://huggingface.co/microsoft/Florence-2-base) (MIT, `trust_remote_code` con revisione fissata) o [moondream 2](https://github.com/m87-labs/moondream) (Apache-2.0, anche via Ollama) | MIT / Apache-2.0 | `[vlm]` |

**Esclusi**: Surya (pesi con licenza commerciale con limiti), Qwen2.5-VL-3B (licenza Qwen Research) [da verificare], EasyOCR e doctr come base (PyTorch), PaddleOCR diretto (dipendenza paddle: si usa via RapidOCR), Presidio come dipendenza (si riusa l'idea del riconoscitore a lista di valori, `deny_list`), Dangerzone e Stirling-PDF (container o server Java: si riusa l'idea dell'appiattimento), pdf-redact-tools (archiviato), pdf-redactor (fragile con font reali). **[decisione di Fabio]**: se gli extra con PyTorch (`[ner]`, `[vlm]`) entrano nella distribuzione standard o restano facoltativi.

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

**Librerie** (registrate in [11](11-componenti-riusati.md); stelle e ultimo push da `gh api` del 1/12/2026):

| Libreria | Licenza | Ruolo | Dove |
|---|---|---|---|
| `regex` | Apache-2.0 | timeout e Unicode | base |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (11.229 stelle, push 1/12/2026; versione ≥ 1.24 per `bake()` [da fissare]) | AGPL-3.0 | ricerca con riquadri, redazione vera, `scrub`, rasterizzazione | base |
| [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) (4.228 stelle, push 1/12/2026) | MIT | corrispondenza approssimata | base |
| pypdf (già presente) | BSD-3 | seconda estrazione nel controllo | base |
| `python-stdnum` | LGPL-2.1+ | CF e IBAN, facoltativo | base [proposta] |
| [OCRmyPDF](https://github.com/ocrmypdf/OCRmyPDF) 17.14.2 + Tesseract `ita` di sistema | MPL-2.0 / Apache-2.0 | strato OCR, deskew, rotazione | `[ocr]` |
| [pytesseract](https://github.com/madmaze/pytesseract) | Apache-2.0 | OCR parole con coordinate e confidenza | `[ocr]` |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) + onnxruntime | Apache-2.0 / MIT | secondo motore OCR (modelli PaddleOCR in ONNX) | `[ocr]` |
| `opencv-python-headless` | Apache-2.0 | raddrizzamento, template matching firma, YuNet | `[ocr]` |
| `pillow-heif` | BSD-3 | foto HEIC | `[ocr]` |
| asn1crypto (già presente) | MIT | p7m annidati | base |

**Escluse** dalla base: Presidio e spaCy, ImageMagick, PyTorch (vedi § 4quater).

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
- **ANO-R23** Tutte le pipeline usano un unico dizionario di varianti generato dal profilo (§ 1bis, § 3.2); il controllo finale usa lo stesso dizionario.
- **ANO-R24** PDF scansionati e foto: OCR con due motori e riquadri uniti, corrispondenza su testo concatenato con mappa carattere → parola, output appiattito in immagine senza strato di testo né EXIF (§ 4bis).
- **ANO-R25** Il controllo finale (§ 4ter) rilegge il file salvato con strumenti diversi da quelli del cercatore e con soglia più bassa; una pagina non verificabile non è pulita.
- **ANO-R26** Documento d'identità riconosciuto in un'immagine: si oscura l'intera immagine del documento.
- **ANO-R27** I modelli del § 4quater sono facoltativi; senza di loro il programma funziona e le pagine con firma o volto vanno in revisione umana.
- **ANO-R28** Nomi dei file pubblicati rinominati; email PEC pubblicate senza `daticert.xml`, `smime.p7s` e intestazioni fuori whitelist.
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

### 9.3bis Scansioni e foto (`test_ocr.py`, extra `[ocr]`)

Documento sintetico con «Mario Rossi», «MARIO ROSSI», «Rossi Mario», nome spezzato su due righe, CF intero e con spazi, PEC, «via Roma 1»; reso come: PDF con testo; scansione a 200 e 150 dpi; foto ruotata (3°, 10°) con rumore e sfocatura; prospettiva; documento d'identità finto con MRZ; firma configurata incollata e firma a penna; PDF sandwich con strato OCR invisibile; font senza ToUnicode; testo bianco su bianco, fuori CropBox, sotto immagine; JBIG2; modulo compilato; annotazione FreeText; PAdES firmato; nome del file con CF. Per ognuno: 0 valori del dizionario rimasti nel controllo del § 4ter **e** in una rilettura con il motore OCR non usato.

### 9.4 Corpus e non-regressione

- `tests/anonimizzazione/corpus/`: almeno 100 documenti sintetici [proposta] (richieste, risposte, dinieghi, PDF), ognuno con un `.json` che elenca i valori che devono sparire.
- **Metrica**: fughe del nome e dei dati del richiedente sul corpus = **0**. Si misurano anche gli oscuramenti in più (falsi positivi) e si riportano, senza soglia bloccante [proposta].
- Ogni errore trovato in produzione diventa un caso del corpus prima della correzione.
- Test di integrazione: API pubblica, indice di ricerca e MCP non restituiscono mai un valore del corpus.

### 9.5 Prova pratica del 1/12/2026

Script fuori dal repository (`accessociviconline-prove/prova.py`, `c2.py`), Tesseract 5 `ita`, PyMuPDF, RapidFuzz, RapidOCR; ricerca su finestre di 1-4 parole con `ratio ≥ 85`, verifica a stringa esatta.

| Caso | Varianti trovate prima | Tempo | Fughe con verifica esatta | Fughe reali |
|---|---|---|---|---|
| A: PDF con testo | 5 su 5 | 0,02 s | 0 (testo e byte) | 0 |
| B: scansione 200 dpi | 5 su 5 | 0,9 s | 0 | 0 |
| C: foto ruotata 3°, rumore, sfocatura | 2 su 5 | 1,5 s | 0 | **CF, PEC, indirizzo, «Mario»** |

Nel caso C Tesseract spezza `RSSMRA80A` | `01H501U` e `mario.rossi@pec.` | `example.it`; RapidOCR (2,9 s) sulla stessa immagine già oscurata legge CF e PEC interi. Da qui le scelte 0.2: concatenazione con mappa, frammenti, nome e cognome da soli, raddrizzamento, due motori, controllo con motore diverso e soglia approssimata. Il caso C va ripetuto con la pipeline 0.2 [da fare]. Spazio: venv di prova ~650 MB, di cui base (PyMuPDF 116 MB, RapidFuzz 12 MB, Pillow, pytesseract) ~135 MB; RapidOCR porta onnxruntime (78 MB) e opencv completo (~290 MB, da sostituire con `-headless`).

## 10. Criteri di accettazione

| ID | Criterio |
|---|---|
| ANO-CA1 | Zero fughe sul corpus (§ 9.4) e sui test a proprietà con almeno 1000 esempi. |
| ANO-CA2 | Tutti i casi del § 9.1 e § 9.3 passano. |
| ANO-CA3 | Copertura delle righe del modulo di oscuramento ≥ 95 % [proposta]. |
| ANO-CA4 | Un documento `fallito`, `da_fare`, `proposto` o `non_pubblicabile` non è raggiungibile da API pubblica, sito, MCP o indice (test di integrazione). |
| ANO-CA5 | `NOTICE` e intestazioni presenti per ogni pezzo del § 7. |
| ANO-CA6 | Nessuna dipendenza da Presidio, spaCy, ImageMagick o Django; nessun PyTorch in base e in `[ocr]`. |
| ANO-CA7 | Casi del § 9.3bis: 0 fughe, compreso il caso C della prova pratica. |

## 11. Aperto

- Nome da solo e cognome da solo: quanto oscurare in automatico nel testo nativo (§ 3.2) [decisione di Fabio]; nelle pagine OCR si propone sempre.
- Modalità paranoica (appiattimento di tutti i PDF) come default per le campagne pubbliche [decisione di Fabio].
- Extra con PyTorch (`[ner]`, `[vlm]`) nella distribuzione standard o no [decisione di Fabio].
- Comportamento di `apply_redactions` con Type3 e XObject Form annidati; export ONNX del rilevatore di firme [da verificare con la batteria].
- Conferma della licenza di PyMuPDF nella versione scelta e dei file di prova di froide [da verificare].
- SHA dei commit di origine da fissare al momento della copia [da verificare].
- Allineamenti in 01 (nuovi stati, tabelle `regola_oscuramento` e `oscuramento_applicato`), 08 (schermata di revisione), 11 (librerie), 13 (MCP solo testo oscurato).

## 12. Attuazione minima (9/12/2026, #21)

La demo ha mostrato che nessun codice creava `documento_ricevuto` né applicava l'oscuramento: le pagine pubbliche mostravano pratiche ed eventi, non documenti. Il minimo attuato, in `src/aco/risposte/pubblica.py`, riusa ciò che c'era (registro dei file di 20 ANR-R01, forme fisse di `aco/risposte/oscura.py`, tabella `documento_ricevuto` di 01 § 5.9):

- **quando**: dopo l'interpretazione di una risposta in una **campagna pubblica** (`interpreta.interpreta`), o con `aco pubblicazione prepara`; una riga `documento_ricevuto` per file della risposta (corpo compreso), idempotente;
- **dizionario** dei valori noti (§ 1bis, ANO-R05 in parte, ANO-R23): denominazione del richiedente e delle persone collegate dalla rappresentanza (con ordine inverso e iniziale + cognome; maiuscole, accenti, spazi e apostrofi ignorati), codici fiscali, valori testuali del profilo (residenza, sede, luogo e data di nascita), caselle PEC; più le forme fisse (email, codice fiscale, IBAN, telefono) e le parole aggiunte da chi rivede (§ 6). Il `nome_pubblico`, se coincide con la denominazione, non si oscura;
- **testo** (corpo, file di testo): sostituzione con etichette (`[richiedente]`, `[codice fiscale]`, `[email]`, `[telefono]`, `[oscurato]`);
- **PDF con testo**: PyMuPDF, `search_for` dei frammenti trovati nel testo della pagina (parola per parola se il valore va a capo), `add_redact_annot` + `apply_redactions`, `scrub`, `tobytes(garbage=4, deflate=True, clean=True)` (ANO-R13);
- **controllo finale** (ANO-R11, R14): il risultato si rilegge con PyMuPDF **e** pypdf e si cercano tutti i valori del dizionario senza spazi, accenti e maiuscole; uno solo trovato = `fallito`;
- **non pubblicabili** (ANO-R15, R17): PDF senza testo (scansioni: serve l'oscuramento a mano o la pipeline del § 4bis), cifrati, non apribili, office, zip, email allegate, immagini;
- **stati** di 15 § 5 nel database (`proposto`, `fallito` aggiunti al CHECK, migrazione `aco_pratiche 0013`), registro delle occorrenze per categoria senza il testo oscurato (`documento_ricevuto.oscuramenti`, ANO-R19), revisore e data (`revisionato_da`, `revisionato_il`);
- **revisione umana obbligatoria** (ANO-R01, § 6): coda web `/io/pubblicazione/` con originale e copia affiancati e scaricamento della copia; «pubblica» (con conferma) porta a `fatto` e `pubblico = 1` (evento pubblico `documento.pubblicato`); «ripeti» con parole in più; «non pubblicare» porta a `non_pubblicabile`. Anche da CLI (`aco pubblicazione decidi`); via token API solo l'elenco. **Nessuna pubblicazione automatica**;
- **pagina pubblica** della pratica: elenco dei documenti pubblicati e scaricamento della sola copia oscurata con nome rinominato (`documento-N.pdf`, ANO-R02, R28), senza esecuzione nell'origine dell'applicazione.

Non ancora (resta in questa specifica): tabelle `regola_oscuramento` e `oscuramento_applicato`, pacchetto `regex` con tempo limite (ANO-R09), firma e saluti dell'ente (ANO-R12), PDF rigenerati della richiesta (ANO-R18), pipeline delle scansioni e foto (§ 4bis) e controllo con OCR diverso (§ 4ter), modalità paranoica, segnalazione dei nomi di terzi (ANO-R20: oggi lo ricorda il testo della schermata), riquadri disegnati a mano, ritiro di un documento pubblicato, RapidFuzz.

## 13. Registro delle revisioni

| Versione | Data | Modifica |
|---|---|---|
| 0.1 | 1/12/2026 | Prima stesura: strada ibrida, requisiti ANO-R01..R22, batteria di test, criteri di accettazione. |
| 0.3 | 9/12/2026 | § 12 «Attuazione minima» (#21): dizionario dei valori noti, testo e PDF con PyMuPDF, controllo finale con due librerie, stati `proposto` e `fallito`, revisione umana obbligatoria dalla coda web, pagina pubblica con le sole copie oscurate. |
| 0.2 | 1/12/2026 | Impianto sui dati noti del mittente (§ 1bis, dizionario di varianti § 3.2); PDF con testo con mappa carattere → riquadro, `bake`, `scrub`, modalità paranoica; nuova pipeline per scansioni e foto (§ 4bis); controllo finale indipendente (§ 4ter); modelli piccoli facoltativi (§ 4quater); tabella librerie; ANO-R23..R28, ANO-CA7; prova pratica (§ 9.5). |
