---
title: "Specifica tecnica 14: firma autografa in immagine"
description: "Fotografia della firma autografa nel profilo del richiedente: caricamento, elaborazione con Pillow, anteprima, conservazione cifrata, apposizione nei PDF di richiesta, sollecito, riesame e segnalazione, rapporto con documento d'identità e firma PAdES, base legale, versioni pubbliche senza firma, revoca."
---

# 14. Firma autografa in immagine

**Versione 0.2 (1/12/2026), bozza rivista (vedi § 8 «Revisione»).** Attua la decisione di Fabio del 1/12/2026 (n. 5): nel profilo del richiedente si carica la fotografia della firma autografa, che va apposta nei PDF di richiesta, sollecito, riesame e segnalazione e non è **mai** pubblica. Le tabelle seguono le convenzioni di [01 § 1](01-dominio-dati.md#1-convenzioni). Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio]**.

Collegamenti: profilo e PDF unico in [10](10-profilo-documenti-estensioni.md) (PDF-R03), via valida dell'invio in [02](02-pec.md) (PEC-R08, da allineare a FIR-R17), cifratura a busta (SEC-R06) e cancellazione crittografica (PRIV-R09) in [07](07-api-sicurezza.md), MCP in [07](07-api-sicurezza.md), log pubblico in [08](08-trasparenza-notifiche-ui.md) (LOG-R01).

**Prerequisiti su altre sezioni** (fuori da questo file): a) 02 PEC-R08 va allineato alla tabella FIR-R17 (oggi chiede «PDF firmato digitalmente **oppure** copia del documento», cioè basta il documento senza firma) e deve includere il tipo `segnalazione`; in alternativa 02 dichiara che FIR-R17 lo sostituisce; b) in 01 esiste un secondo PEC-R08 (ricevute a 24 h) con lo stesso ID: va rinumerato; c) 09 cita ancora WeasyPrint come motore PDF: va allineata a fpdf2 (12 LOC-R02); d) il nome del comando va unificato: qui si usa `aco` come in 09.

## 1. Cosa è e cosa non è

- L'immagine della firma è una **firma elettronica semplice**: rende il PDF simile a un'istanza cartacea firmata, ma **non** garantisce l'integrità del documento e **non** identifica chi firma. Chiunque abbia il file può applicarla.
- Non sostituisce la firma digitale qualificata (PAdES), che ha valore autonomo.
- Serve a due cose: a) sostenere che l'istanza è «sottoscritta» nel senso dell'art. 65 c. 1 lett. c CAD quando si allega il documento d'identità. Che una firma in immagine valga come «sottoscrizione» **non è pacifico** [da verificare]: la prassi degli enti è varia e alcuni chiedono la scansione dell'istanza firmata a mano; a favore si useranno la FAQ FOIA del Dipartimento della Funzione Pubblica e la circolare 2/2017, che chiedono di non pretendere formalità ulteriori [da verificare il testo esatto]; b) ridurre le contestazioni formali degli enti anche quando l'invio parte dal domicilio digitale del richiedente.

## 2. Base legale

| norma | cosa dice (sintesi) | stato |
|---|---|---|
| Art. 65 c. 1 CAD (d.lgs. 82/2005) | istanze telematiche alla PA valide se: a) firmate con firma dell'art. 20; b) istante identificato con SPID/CIE/CNS; c) «sottoscritte e presentate unitamente alla copia del documento d'identità»; c-bis) trasmesse dal domicilio digitale del richiedente iscritto negli elenchi (artt. 6-bis, 6-ter, 6-quater) | verificato su Normattiva il 1/12/2026: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-03-07;82~art65> |
| Art. 65 c. 2 CAD | queste istanze equivalgono a quelle firmate a mano davanti al dipendente | verificato, stessa fonte |
| Art. 38 c. 3 DPR 445/2000 | istanze sottoscritte e inviate anche per via telematica con copia non autenticata del documento d'identità | [da verificare]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:presidente.repubblica:decreto:2000-12-28;445~art38> |
| Art. 5 c. 3 d.lgs. 33/2013 | l'istanza di accesso civico si può trasmettere per via telematica secondo il CAD | [da verificare il rinvio esatto]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2013-03-14;33~art5> |
| Linee guida ANAC 1309/2016, Circolare FOIA 2/2017, FAQ FOIA del Dipartimento della Funzione Pubblica | l'ente non deve chiedere formalità ulteriori; prassi sulla sottoscrizione | [da verificare]: <https://www.anticorruzione.it/-/delibera-numero-1309-del-28-dicembre-2016>, <https://www.funzionepubblica.gov.it/> (sezione FOIA) |
| Art. 20 c. 1-bis CAD | idoneità del documento informatico a soddisfare la forma scritta e suo valore probatorio (non disciplina la firma digitale in sé) | [da verificare sul testo vigente]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-03-07;82~art20> |

Conseguenze:

- **Casella PEC = domicilio digitale del richiedente** (`e_domicilio_digitale = 1`, 02): vale già la lett. c-bis. Firma in immagine e documento sono **facoltativi** (robustezza), non condizione di validità.
- **Casella non domicilio digitale** (associazione, piattaforma, casella condivisa, 10 CAS-R05): la validità si regge sulla lett. c, quindi servono **firma** e **copia del documento d'identità** insieme, oppure la firma PAdES (lett. a). [da verificare] se gli enti accettano la lett. c quando la casella mittente è di un terzo; il PDF dichiara «trasmessa per conto di …».

## 3. Requisiti

### 3.1 Caricamento

- **FIR-R01** Il richiedente carica la firma dal profilo o dalla procedura guidata (`aco init`, passo «firma»): foto da telefono o scansione, formati JPEG e PNG; HEIC (formato predefinito delle foto iPhone) accettato se è installato l'extra `aco[heic]` con `pillow-heif` [da verificare la licenza: i wheel includono libheif e libde265, LGPL]; senza l'extra la procedura riconosce il file HEIC e dice «esporta la foto in JPEG e riprova», senza errore generico. Dimensione ≤ 10 MB, lato minimo 300 px.
- **FIR-R02** La procedura spiega in 3 righe come fotografare: foglio bianco, penna scura, luce uniforme, firma che occupa almeno metà della foto.
- **FIR-R03** All'ingresso Pillow applica `ImageOps.exif_transpose` (orientamento) e scarta **tutti** i metadati (EXIF, GPS, modello del telefono). Il file originale caricato non si conserva: si conserva solo il risultato elaborato e approvato.

### 3.2 Elaborazione (solo Pillow)

- **FIR-R04** Pipeline, tutta in Pillow (dipendenza di fpdf2 [da verificare sul pyproject di fpdf2: <https://github.com/py-pdf/fpdf2/blob/master/pyproject.toml>]), senza modelli di rimozione dello sfondo:
  1. conversione in scala di grigi;
  2. soglia automatica con il metodo di Otsu calcolato su `Image.histogram()` (circa 20 righe di codice nostro);
  3. canale alfa = inchiostro (pixel sotto la soglia), sfondo trasparente;
  4. inchiostro uniformato a un colore scuro (nero o blu, scelta dell'utente);
  5. ritaglio con `getbbox()` più margine del 5 %;
  6. ridimensionamento a 600 px di larghezza (circa 300 dpi a 5 cm), PNG RGBA.
- **FIR-R05** Niente rembg né onnxruntime: dipendenza pesante (runtime più modello u2net, circa 170 MB [da verificare]) e non necessaria. Un extra opzionale (`aco[firma-avanzata]` con `opencv-python-headless` per la soglia adattiva su carta a quadretti) si valuta solo se i test di FIR-R07 falliscono.
- **FIR-R06** Controlli automatici sul risultato: inchiostro tra lo 0,5 % e il 40 % dei pixel, proporzioni larghezza/altezza tra 1,5 e 12. Fuori intervallo: avviso «la foto non sembra una firma, riprova», non un blocco.

### 3.3 Anteprima e conferma

- **FIR-R07** L'anteprima mostra la firma elaborata su sfondo bianco e su sfondo a scacchi (per vedere la trasparenza), con un cursore che sposta la soglia ±30 e un pulsante «ruota». Nell'interfaccia web l'anteprima è servita solo alla sessione del proprietario, con `Cache-Control: no-store`; nella CLI si apre un file temporaneo nella cartella dati, cancellato alla conferma.
- **FIR-R08** Il richiedente vede anche un'anteprima del riquadro firma dentro un PDF di prova (stessa funzione di FIR-R13) e conferma esplicitamente. Senza conferma la firma non si salva.

### 3.4 Conservazione cifrata

- **FIR-R09** La firma confermata si salva in `<cartella-dati>/privato/firme/<id-casuale>.enc` (nome da `secrets.token_hex(16)`, mai un'impronta del contenuto), cifrata **a busta come in 07 SEC-R06**: AES-256-GCM (`cryptography`, `AESGCM`) con chiave casuale per file; la chiave del file è cifrata con la chiave master. `cryptography` è **dipendenza diretta** dell'installazione base. La chiave master è quella dei segreti dell'installazione (07): su desktop dal keyring di sistema tramite `keyring`, con fallback a chiave derivata da passphrase (`hashlib.scrypt`); sul server da variabile d'ambiente.
- **FIR-R10** Tabella (schema di 01):

| campo | tipo | note |
|---|---|---|
| `id` | intero | chiave |
| `richiedente_id` | FK | proprietario |
| `hmac_png` | testo | HMAC-SHA256 del PNG con chiave dell'istanza (SEC-R06), mai sha256 del chiaro |
| `file_cifrato` | testo | percorso relativo nella cartella dati (id casuale) |
| `chiave_cifrata` | blob | chiave AES del file cifrata con la chiave master; nulla dopo la revoca |
| `nonce` | blob | nonce AES-GCM |
| `id_chiave_master` | testo | versione della chiave master usata |
| `colore`, `soglia` | testo, intero | parametri usati |
| `creata_il`, `confermata_il`, `revocata_il` | data-ora | `revocata_il` nullo = attiva |

  Al massimo **una firma attiva** per richiedente (indice unico parziale su `revocata_il IS NULL`).
- **FIR-R11** La firma **non** è mai: servita da URL, API o strumento MCP; inclusa in chiaro nei backup (nei backup c'è solo il file cifrato e la riga con `chiave_cifrata`); inviata a un LLM (il modulo LLM, 05, rifiuta qualunque contenuto con `tipo = firma`); scritta nei log o in Sentry (filtro `before_send`).
- **FIR-R12** Ogni uso (generazione di un PDF firmato) produce un evento append-only `firma_apposta` (01) con `richiesta_id`, `firma_id`, `hmac_png`, `sha256_pdf`. Così si sa sempre quali PDF contengono la firma. `firma_apposta` è un **evento privato**: non entra mai in `log_pubblico` (08 LOG-R01).

### 3.5 Apposizione nei PDF

- **FIR-R13** I PDF generati con **fpdf2** (10 PDF-R*) per **richiesta, sollecito, riesame e segnalazione ANAC** hanno in fondo un riquadro firma: luogo e data, «Firma», immagine (larghezza 50 mm, altezza proporzionale, massimo 25 mm), sotto il nome e cognome stampati. L'immagine si inserisce con `FPDF.image()` dal PNG decifrato **in memoria** (`io.BytesIO`), mai su disco in chiaro.
- **FIR-R14** Il riquadro si posiziona dal template Jinja2 del documento (segnaposto `{{ riquadro_firma }}`), non con coordinate fisse; se non c'è spazio va a capo pagina con il riquadro intero, mai spezzato.
- **FIR-R15** Se il profilo non ha una firma attiva, il riquadro riporta «Firmato elettronicamente da Nome Cognome, trasmesso dal domicilio digitale …» (solo se `e_domicilio_digitale = 1`); altrimenti si applica FIR-R17.
- **FIR-R16** Delega e moduli dell'ente (10 MOD-R01, campo `tipo: firma`). fpdf2 non modifica PDF esistenti, quindi: 1) si legge con pypdf il rettangolo (`/Rect`) del campo e la sua pagina; 2) fpdf2 genera una pagina di sovrapposizione della stessa dimensione con l'immagine nel rettangolo; 3) pypdf la unisce con `PageObject.merge_page`. I campi di tipo `/Sig` (firma digitale) non accettano un'immagine come valore: si sovrappone l'immagine al loro rettangolo senza toccare il campo. I moduli «piatti» (senza AcroForm) richiedono la posizione indicata a mano nella configurazione del modulo (pagina e coordinate). [da verificare su moduli reali]

### 3.6 Combinazione con documento d'identità e PAdES

- **FIR-R17** Regola di invio per i tipi **richiesta, sollecito, riesame e segnalazione**, controllata dal trasporto prima di accodare (errore `via_non_valida`). Questa tabella prevale su 02 PEC-R08 finché quello non è allineato:

| casella | firma PAdES | firma immagine | documento d'identità | esito |
|---|---|---|---|---|
| domicilio digitale | — | facoltativa | facoltativo | invio ammesso (lett. c-bis) |
| non domicilio | sì | — | — | invio ammesso (lett. a) |
| non domicilio | no | sì | sì, non scaduto | invio ammesso (lett. c) |
| non domicilio | no | manca uno dei due | | **bloccato** |

- **FIR-R18** La copia del documento d'identità segue le stesse regole di cifratura e di non pubblicità della firma (FIR-R09, FIR-R11); se ne registra la scadenza, con avviso 30 giorni prima; documento scaduto = come assente in FIR-R17.
- **FIR-R19** Firma PAdES opzionale (fase 7, 10 PDF-R03): con **pyHanko** si firma il PDF **dopo** aver apposto l'immagine, così la firma digitale copre anche l'immagine. Con PAdES l'immagine resta facoltativa (aspetto grafico) e il documento d'identità non serve. Il certificato e il PIN non si salvano mai in chiaro (07). [da verificare] il supporto pyHanko a CNS/smart card su Windows tramite l'extra `pkcs11`.

### 3.7 Versioni pubbliche

- **FIR-R20** La versione pubblica di ogni PDF firmato **si rigenera dal template** con `riquadro_firma` in forma pubblica («firmato da [oscurato]») e senza dati personali, invece di oscurare il PDF inviato. Niente rettangoli neri sopra un'immagine che resta nel file.
- **FIR-R21** L'originale inviato (con firma) resta solo nell'archivio sha256 privato. La pagina pubblica dichiara: «il documento inviato differisce da questa versione solo per firma e dati personali; impronta dell'originale: sha256 …».
- **FIR-R22** I PDF ricevuti dagli enti che riproducono la nostra istanza (es. protocollata e rinviata) passano dalla coda di oscuramento (08) con l'avviso «può contenere la firma del richiedente»: la pubblicazione richiede approvazione manuale e, per le pagine con immagini, rasterizzazione con oscuramento, senza ImageMagick: pypdfium2 rasterizza la pagina, Pillow (`ImageDraw`) copre l'area, la pagina si ricompone in PDF con img2pdf o fpdf2. La pagina rasterizzata **perde il testo**: o si passa da OCR [da verificare quale, opzionale] o la pagina si dichiara «immagine, testo non ricercabile».

### 3.8 Revoca e sostituzione

- **FIR-R23** Sostituzione: una nuova firma confermata imposta `revocata_il` sulla precedente e applica la **cancellazione crittografica** di 07 PRIV-R09: si azzera `chiave_cifrata` (la chiave del file è distrutta) e si cancella il file cifrato. Le copie del file cifrato rimaste in Litestream e nei backup (09 BAK) diventano illeggibili perché la chiave non esiste più nel database corrente; `hmac_png` resta per gli eventi passati.
- **FIR-R24** Revoca senza sostituzione: stessa cancellazione crittografica di FIR-R23; i nuovi invii seguono FIR-R17 come «firma assente». **Limite dichiarato all'utente:** i PDF già inviati contengono la firma e restano nell'archivio sha256 privato append-only (e nei suoi backup) per tutto il periodo di conservazione del trattamento GDPR (07 § 8), come prova dell'istanza; la revoca non li tocca. Un ripristino da backup **precedente** alla revoca riporterebbe la chiave: dopo ogni ripristino si riapplicano le revoche registrate nel registro eventi (FIR-CA11).
- **FIR-R25** Informativa nel profilo, prima del caricamento: che cos'è una firma semplice, dove viene usata, che può essere riusata in caso di furto della cartella dati, come revocarla.

## 4. Librerie (riuso)

| bisogno | libreria | nota |
|---|---|---|
| elaborazione immagine | Pillow | dipendenza di fpdf2 (con defusedxml e fonttools) [da verificare: <https://github.com/py-pdf/fpdf2/blob/master/pyproject.toml>] |
| PDF | fpdf2 (LGPL-3.0) | `image()` con PNG trasparente |
| cifratura | cryptography (AESGCM, a busta) | dipendenza diretta; pyHanko è opzionale e non conta |
| HEIC | pillow-heif | extra opzionale `aco[heic]` [da verificare licenza] |
| sovrapposizione nei moduli | pypdf | `merge_page` |
| oscuramento raster | pypdfium2, Pillow, img2pdf | solo coda di oscuramento |
| chiave su desktop | keyring | fallback scrypt della stdlib |
| PAdES | pyHanko (MIT) | opzionale, fase 7 |
| lettura PDF per i test | pypdf | immagini del riquadro per nome |

Codice nostro: soglia di Otsu, pipeline, riquadro nel template, regola FIR-R17. Stima ≤ 300 righe [S].

## 5. Criteri di accettazione

- **FIR-CA01** Dopo il caricamento, `Image.open(...).getexif()` sul PNG decifrato è vuoto.
- **FIR-CA02** Su 10 foto di prova (carta bianca e a quadretti, luce varia) lo sfondo risulta trasparente all'occhio dopo al massimo un aggiustamento del cursore; esito registrato in `tests/firma/`.
- **FIR-CA03** `pipx install aco` (o `uv tool install`) senza extra non installa onnxruntime, rembg né opencv.
- **FIR-CA04** Il file in `privato/firme/` non si apre come immagine; senza chiave la generazione di un PDF firmato fallisce con messaggio chiaro e nessun invio parte.
- **FIR-CA05** Test di rotte: a) nessuna rotta web, API o strumento MCP restituisce byte il cui HMAC coincide con `hmac_png` o uguali al file cifrato; b) le rotte di download dei PDF inviati servono solo la versione rigenerata di FIR-R20 (verifica: nessuna immagine nel riquadro firma, testo «[oscurato]» presente); c) nessuno strumento MCP apre file sotto `privato/` (test con accesso al filesystem intercettato).
- **FIR-CA06** Il PDF di richiesta, sollecito, riesame e segnalazione contiene l'immagine della firma, riconosciuta **per nome della risorsa** (fpdf2 la registra con un nome noto) o per posizione nel riquadro, non con la conta di `page.images` (un PNG trasparente diventa immagine più maschera SMask); la versione pubblica non contiene quella risorsa e nessuna occorrenza di nome, codice fiscale o numero del documento.
- **FIR-CA07** Le quattro righe della tabella FIR-R17 sono coperte da test; la quarta restituisce `via_non_valida`.
- **FIR-CA08** Con PAdES attiva, la verifica pyHanko del PDF risulta integra e l'immagine della firma è dentro l'area coperta.
- **FIR-CA09** Dopo la revoca il file cifrato non esiste più, `chiave_cifrata` è nulla e un nuovo invio da casella non domicilio senza PAdES è bloccato.
- **FIR-CA10** Ogni PDF firmato ha il suo evento `firma_apposta`, e nessun evento `firma_apposta` compare in `log_pubblico`.
- **FIR-CA11** Ripristino: da un backup successivo alla revoca la firma revocata non è decifrabile; da un backup precedente, la riapplicazione delle revoche la rende non decifrabile prima di qualunque invio.

## 6. Decisioni aperte

- [decisione di Fabio] Firma in immagine obbligatoria anche con domicilio digitale, o solo consigliata? Proposta: consigliata.
- [decisione di Fabio] Colore dell'inchiostro predefinito: nero o blu. Proposta: blu (si distingue dal testo stampato).

## 7. Fonti

- CAD art. 65: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-03-07;82~art65>
- DPR 445/2000 art. 38 [da verificare]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:presidente.repubblica:decreto:2000-12-28;445~art38>
- D.lgs. 33/2013 art. 5 [da verificare]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2013-03-14;33~art5>
- Pillow ImageOps: <https://pillow.readthedocs.io/en/stable/reference/ImageOps.html>
- fpdf2: <https://py-pdf.github.io/fpdf2/>
- cryptography AESGCM: <https://cryptography.io/en/latest/hazmat/primitives/aead/>
- pypdf merge_page: <https://pypdf.readthedocs.io/en/stable/modules/PageObject.html>
- pillow-heif: <https://github.com/bigcat88/pillow_heif>
- pypdfium2: <https://github.com/pypdfium2-team/pypdfium2>
- fpdf2 pyproject: <https://github.com/py-pdf/fpdf2/blob/master/pyproject.toml>
- pyHanko: <https://github.com/MatthiasValvekens/pyHanko>
- rembg (scartata): <https://github.com/danielgatis/rembg>

## 8. Revisione

Revisione del 1/12/2026 (v0.2), 14 osservazioni:

- **Accolte:** cifratura AES-256-GCM a busta al posto di Fernet (D-03, SEC-R06); `hmac_png` al posto di `sha256_png`, nome file casuale, `firma_apposta` evento privato; revoca con cancellazione crittografica (PRIV-R09), limite dichiarato sui PDF già inviati e criterio sul ripristino (FIR-CA11); FIR-R17 dichiarata prevalente su 02 PEC-R08 ed estesa alla segnalazione; prerequisiti su 01, 02, 09 annotati nell'introduzione (non modificati qui); comando unificato in `aco`; cryptography dipendenza diretta; prassi sulla «sottoscrizione» in immagine marcata [da verificare]; art. 20 c. 1-bis riformulato; HEIC con extra `pillow-heif` o messaggio «esporta in JPEG»; numero su rembg sostituito con stima marcata; meccanismo overlay fpdf2 + `merge_page`; test per nome risorsa; test su rotte di download e MCP; catena pypdfium2 → Pillow → img2pdf/fpdf2 con perdita del testo.
- **Accolta in parte:** l'osservazione 8 chiedeva di togliere i [da verificare] su art. 5 c. 3 d.lgs. 33/2013 e art. 38 c. 3 DPR 445/2000. La verifica su Normattiva non è stata fatta in questa revisione, quindi i [da verificare] restano: toglierli senza verifica violerebbe la regola sulle affermazioni.
- **Scartate:** nessuna.
