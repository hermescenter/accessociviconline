---
title: "Specifica tecnica 14: firma autografa in immagine"
description: "Fotografia della firma autografa nel profilo del richiedente: caricamento, elaborazione con Pillow, anteprima, conservazione come file privato, apposizione nei PDF di richiesta, sollecito, riesame e segnalazione, rapporto con documento d'identità e firma PAdES, base legale, versioni pubbliche senza firma, revoca."
---

# 14. Firma autografa in immagine

**Versione 0.6 (1/12/2026), bozza rivista (vedi § 8 «Revisione»); attuata in M3 tranne web e PAdES (§ 9, 0.6).** Attua la decisione di Fabio del 1/12/2026 (n. 5): nel profilo del richiedente si carica la fotografia della firma autografa, che va apposta nei PDF di richiesta, sollecito, riesame e segnalazione e non è **mai** pubblica. Le tabelle seguono le convenzioni di [01 § 1](01-dominio-dati.md#1-convenzioni). Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio]**.

Collegamenti: profilo e PDF unico in [10](10-profilo-documenti-estensioni.md) (PDF-R03), via valida dell'invio in [02](02-pec.md) (PEC-R08, da allineare a FIR-R17), file privati protetti dai permessi (SEC-R06, niente cifratura: decisione J) e cancellazione (PRIV-R09) in [07](07-api-sicurezza.md), MCP in [07](07-api-sicurezza.md), log pubblico in [08](08-trasparenza-notifiche-ui.md) (LOG-R01).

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

### 3.4 Conservazione

- **FIR-R09** La firma confermata (caricata o generata, § 3.9) si salva **nell'archivio** `<cartella-dati>/archivio/blobs/sha256/…`, come ogni file privato (12 LOC-R20, 01 RICH-R21): non esiste una cartella `privato/`. Il file **non è cifrato** (decisione J di Fabio del 1/12/2026, principio «easy life»): la riga di `blob` ha `privato = 1`, il file ha permessi `0600` in cartelle `0700` e non si serve mai (FIR-R11, 07 SEC-R07). Nessuna chiave master, nessuna dipendenza crittografica. Limite dichiarato: chi accede alla cartella dati (o a un suo backup) può leggere la firma; l'informativa di FIR-R25 lo dice.
- **FIR-R10** Tabella (schema di 01):

| campo | tipo | note |
|---|---|---|
| `id` | intero | chiave |
| `richiedente_id` | FK | proprietario |
| `blob_sha256` | testo | sha256 del PNG (blob privato dell'archivio, FIR-R09); nullo dopo la revoca |
| `sha256_png` | testo | sha256 del PNG; resta dopo la revoca per gli eventi passati |
| `colore`, `soglia` | testo, intero | parametri usati |
| `origine` | testo | `foto`, `generata` o `disegnata` (§ 3.9) |
| `font`, `seme` | testo, intero | solo per `generata`: font e seme casuale usati, per rigenerare la stessa immagine |
| `creata_il`, `confermata_il`, `revocata_il` | data-ora | `revocata_il` nullo = attiva |

  Al massimo **una firma attiva** per richiedente (indice unico parziale su `revocata_il IS NULL`).
- **FIR-R11** La firma **non** è mai: servita da URL, API o strumento MCP; copiata in cartelle o backup accessibili ad altri (i backup ereditano le regole di accesso di 09 BAK e 07 SEC-R08); inviata a un LLM (il modulo LLM, 05, rifiuta qualunque contenuto con `tipo = firma`); scritta nei log o in Sentry (filtro `before_send`).
- **FIR-R12** Ogni uso (generazione di un PDF firmato) produce un evento append-only `firma_apposta` (01) con `richiesta_id`, `firma_id`, `sha256_png`, `sha256_pdf`. Così si sa sempre quali PDF contengono la firma. `firma_apposta` è un **evento privato**: non entra mai in `log_pubblico` (08 LOG-R01).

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

- **FIR-R18** La copia del documento d'identità segue le stesse regole di conservazione e di non pubblicità della firma (FIR-R09, FIR-R11); se ne registra la scadenza, con avviso 30 giorni prima; documento scaduto = come assente in FIR-R17.
- **FIR-R19** Firma PAdES opzionale (fase 7, 10 PDF-R03): con **pyHanko** si firma il PDF **dopo** aver apposto l'immagine, così la firma digitale copre anche l'immagine. Con PAdES l'immagine resta facoltativa (aspetto grafico) e il documento d'identità non serve. Il certificato e il PIN non si salvano mai in chiaro (07). [da verificare] il supporto pyHanko a CNS/smart card su Windows tramite l'extra `pkcs11`.

### 3.7 Versioni pubbliche

- **FIR-R20** La versione pubblica di ogni PDF firmato **si rigenera dal template** con `riquadro_firma` in forma pubblica («firmato da [oscurato]») e senza dati personali, invece di oscurare il PDF inviato. Niente rettangoli neri sopra un'immagine che resta nel file.
- **FIR-R21** L'originale inviato (con firma) resta solo nell'archivio sha256 privato. La pagina pubblica dichiara: «il documento inviato differisce da questa versione solo per firma e dati personali; impronta dell'originale: sha256 …».
- **FIR-R22** I PDF ricevuti dagli enti che riproducono la nostra istanza (es. protocollata e rinviata) passano dalla coda di oscuramento (08) con l'avviso «può contenere la firma del richiedente»: la pubblicazione richiede approvazione manuale e, per le pagine con immagini, rasterizzazione con oscuramento, senza ImageMagick: pypdfium2 rasterizza la pagina, Pillow (`ImageDraw`) copre l'area, la pagina si ricompone in PDF con img2pdf o fpdf2. La pagina rasterizzata **perde il testo**: o si passa da OCR [da verificare quale, opzionale] o la pagina si dichiara «immagine, testo non ricercabile».

### 3.8 Revoca e sostituzione

- **FIR-R23** Sostituzione: una nuova firma confermata imposta `revocata_il` sulla precedente, **cancella il file** del blob (01 ARC-R03, 07 PRIV-R09) e azzera `blob_sha256`. Le copie rimaste in Litestream e nei backup (09 BAK) spariscono alla loro scadenza (massimo 30 giorni [proposta]); `sha256_png` resta per gli eventi passati.
- **FIR-R24** Revoca senza sostituzione: stessa cancellazione del file di FIR-R23; i nuovi invii seguono FIR-R17 come «firma assente». **Limite dichiarato all'utente:** i PDF già inviati contengono la firma e restano nell'archivio sha256 privato append-only (e nei suoi backup) per tutto il periodo di conservazione del trattamento GDPR (07 § 8), come prova dell'istanza; la revoca non li tocca. Un ripristino da backup **precedente** alla revoca riporterebbe il file: dopo ogni ripristino si riapplicano le revoche registrate nel registro eventi (FIR-CA11).
- **FIR-R25** Informativa nel profilo, prima del caricamento: che cos'è una firma semplice, dove viene usata, che può essere riusata in caso di furto della cartella dati, come revocarla.

### 3.9 Generatore di firma «a penna» (decisione di Fabio del 1/12/2026)

Chi non vuole o non può fotografare la firma la può **generare** dal proprio nome, oppure **disegnare** con mouse o dito. La foto (§ 3.1) resta la prima scelta proposta.

- **FIR-R26** Tre modi, nella stessa pagina del profilo e nel passo «firma» di `aco init`: 1) **foto** (§ 3.1-3.3); 2) **genera** dal nome e cognome con un font calligrafico; 3) **disegna** a mano libera. Tutti e tre producono lo stesso PNG trasparente e passano dalla stessa anteprima, conferma, salvataggio privato (file `0600`, nessuna cifratura, decisione J) e revoca (FIR-R07..R12, R23, R24). `origine` registra `foto`, `generata` o `disegnata`.
- **FIR-R27 Avvertenza legale, sempre visibile prima della conferma** di una firma generata: *«Questa firma è prodotta dal computer: non è una firma autografa in senso stretto. La tua istanza resta valida se la invii dal tuo domicilio digitale iscritto negli elenchi pubblici (INAD o INI-PEC; una PEC qualsiasi non basta) o se alleghi la copia del tuo documento d'identità (art. 65 CAD).»* La regola di invio FIR-R17 **non cambia**: una firma generata o disegnata vale come «firma in immagine», mai come sostituto del documento o del domicilio digitale iscritto (`e_domicilio_digitale = 1`, 02 PEC-R08); la «PEC personale» della decisione B si intende così [da verificare con revisione legale: se la firma generata vada indicata nel PDF, es. «firma riprodotta»; se una firma disegnata col dito sia equiparabile alla foto].
- **FIR-R28 Font.** Solo font con licenza **SIL Open Font License 1.1** (OFL) o Apache-2.0, inclusi nel pacchetto (cartella `aco/firme/font/`) con il file di licenza accanto a ciascuno e la voce in `NOTICE`. Niente download a runtime (LOC-R90). Elenco iniziale, licenza verificata sul repository `google/fonts` il 1/12/2026 (la cartella `ofl/` o `apache/` dichiara la licenza; il file `METADATA.pb` riporta `license: "OFL"`):

| font | licenza | stile | adatto a una firma |
|---|---|---|---|
| Mrs Saint Delafield | OFL | corsivo inclinato e veloce | sì, il più «firma» (predefinito) |
| Herr Von Muellerhoff | OFL | corsivo sottile, molto inclinato | sì |
| Allura | OFL | corsivo elegante e leggibile | sì |
| Great Vibes | OFL | corsivo calligrafico ornato | sì, con nomi brevi |
| Alex Brush | OFL | pennello corsivo | sì |
| Sacramento | OFL | monolinea corsivo | sì |
| Dancing Script | OFL | corsivo informale, molto leggibile | sì, se si vuole leggibilità |
| Homemade Apple | **Apache-2.0** (cartella `apache/`, non OFL) | scrittura a mano in stampatello-corsivo | sì; compatibile con AGPL-3.0, voce in `NOTICE` |
| Caveat | OFL | scrittura a mano veloce, poco calligrafica | meglio per note che per firme |

  L'utente sceglie fra 4-6 anteprime già pronte del proprio nome; la scelta e il seme si salvano (`font`, `seme`). [da verificare: copertura dei caratteri accentati italiani e di apostrofi, es. «D'Àlessandro», per ogni font, con un test che rende tutte le lettere di `àèéìòóùÀÈÉÌÒÙ'`; i font senza copertura completa si escludono].
- **FIR-R29 Resa realistica, solo Pillow, codice nostro ≤ 120 righe [S].** Partendo dal testo reso a 4× la risoluzione finale (poi ridotto con `Image.LANCZOS`, così i bordi sono morbidi come inchiostro):
  1. **inclinazione** dell'intera firma fra −4° e +2° (`Image.rotate(expand=True, resample=BICUBIC)`);
  2. **lettere non allineate**: ogni carattere disegnato con `ImageDraw.text` alla posizione di `font.getlength` cumulata, con scarto verticale casuale ±2 % dell'altezza e rotazione ±3°, per spezzare la regolarità tipografica (le legature si perdono: per i font molto legati si disegna la parola intera e si applica solo il passo 3);
  3. **tremolio del tratto**: deformazione con `Image.transform(..., Image.MESH)` su una griglia 8×4 con spostamenti ±1 px (alla risoluzione finale), per rendere le curve meno perfette;
  4. **spessore variabile**: maschera dell'inchiostro dilatata con `ImageFilter.MaxFilter(3)` solo in una banda casuale (pressione maggiore), e leggero `GaussianBlur(0.6)` per l'assorbimento della carta;
  5. **colore**: blu inchiostro (`#1a2b8c`) o nero (`#111111`), con opacità che varia del ±8 % lungo l'asse orizzontale (gradiente), come una penna che scarica;
  6. **seme** casuale salvato (`random.Random(seme)`): la stessa firma si rigenera identica; «rigenera» ne crea una nuova.
  Esito: PNG trasparente 600×200 px circa, poi lo stesso controllo di FIR-R06. [S: parametri da tarare a occhio su 20 nomi di prova, esito in `tests/firma/`].
- **FIR-R30 Anteprima animata nel browser** (solo estetica, il file salvato è quello del server). Con **opentype.js** (MIT) si carica lo stesso font OFL, `font.getPath(testo, x, y, dimensione).toPathData()` produce il tracciato SVG; nel browser `path.getTotalLength()` dà la lunghezza e un'animazione CSS da `stroke-dashoffset: L` a `0` (`stroke-dasharray: L`) disegna il contorno in circa 1,5 s, poi il riempimento appare in dissolvenza. È la tecnica «line drawing» standard in SVG. Limite noto: si anima il **contorno** delle lettere, non il percorso reale della penna (i font non contengono l'ordine dei tratti); per una firma l'effetto è credibile. Con `prefers-reduced-motion` niente animazione. Peso: opentype.js circa 170 kB minificato [da verificare], caricato **solo** nella pagina della firma, servito localmente (niente CDN, LOC-R90).
- **FIR-R31 Firma disegnata a mano libera**: **signature_pad** (MIT, nessuna dipendenza; versione: vedi § 4) su un `<canvas>`, con curve di Bézier e spessore variabile secondo la velocità; funziona con mouse, dito e penna. Esporta PNG (`toDataURL("image/png")`) che il server tratta come una foto già pulita (FIR-R03, poi FIR-R06). Pulsanti «cancella» e «annulla tratto» (`toData()`/`fromData()`).
- **FIR-R32** Niente dipendenze nuove sul server (Pillow c'è già); in JS solo le due librerie MIT di FIR-R30 e R31, versioni fissate e copiate in `static/vendor/` con licenza.

## 4. Librerie (riuso)

| bisogno | libreria | nota |
|---|---|---|
| elaborazione immagine | Pillow | dipendenza di fpdf2 (con defusedxml e fonttools) [da verificare: <https://github.com/py-pdf/fpdf2/blob/master/pyproject.toml>] |
| PDF | fpdf2 (LGPL-3.0) | `image()` con PNG trasparente |
| HEIC | pillow-heif | extra opzionale `aco[heic]` [da verificare licenza] |
| sovrapposizione nei moduli | pypdf | `merge_page` |
| oscuramento raster | pypdfium2, Pillow, img2pdf | solo coda di oscuramento |
| protezione del file | nessuna libreria: permessi `0600`/`0700` | niente cifratura (decisione J) |
| generatore di firma (server) | Pillow `ImageFont`, `ImageDraw` | font OFL inclusi nel pacchetto (§ 3.9) |
| anteprima animata (browser) | opentype.js 2.0.0 (MIT) | solo pagina del profilo; testo → tracciati SVG |
| firma a mano libera (browser) | signature_pad (MIT, versione 5.x fissata in `static/vendor/` solo se uscita da almeno due settimane: la 5.1.8 è del 27/11/2026, quindi per ora la precedente [da verificare numero]) | mouse, dito, penna |
| PAdES | pyHanko (MIT) | opzionale, fase 7 |
| lettura PDF per i test | pypdf | immagini del riquadro per nome |

Codice nostro: soglia di Otsu, pipeline, riquadro nel template, regola FIR-R17. Più generatore (FIR-R29, ≤ 120 righe), integrazione di opentype.js e animazione (≈ 80 righe JS) e di signature_pad (≈ 40 righe JS). Stima totale ≤ 550 righe [S].

## 5. Criteri di accettazione

- **FIR-CA01** Dopo il caricamento, `Image.open(...).getexif()` sul PNG salvato è vuoto.
- **FIR-CA02** Su 10 foto di prova (carta bianca e a quadretti, luce varia) lo sfondo risulta trasparente all'occhio dopo al massimo un aggiustamento del cursore; esito registrato in `tests/firma/`.
- **FIR-CA03** `pipx install aco` (o `uv tool install`) senza extra non installa onnxruntime, rembg né opencv.
- **FIR-CA04** Il file della firma nell'archivio ha permessi `0600`, la riga di `blob` ha `privato = 1` e nessuna rotta o cartella pubblicata lo contiene; senza firma attiva la generazione di un PDF firmato fallisce con messaggio chiaro e nessun invio parte.
- **FIR-CA05** Test di rotte: a) nessuna rotta web, API o strumento MCP restituisce byte il cui sha256 coincide con `sha256_png`; b) le rotte di download dei PDF inviati servono solo la versione rigenerata di FIR-R20 (verifica: nessuna immagine nel riquadro firma, testo «[oscurato]» presente); c) nessuno strumento MCP apre i blob elencati in `firma_autografa.blob_sha256` o nei documenti d'identità (test con accesso al filesystem intercettato).
- **FIR-CA06** Il PDF di richiesta, sollecito, riesame e segnalazione contiene l'immagine della firma, riconosciuta **per nome della risorsa** (fpdf2 la registra con un nome noto) o per posizione nel riquadro, non con la conta di `page.images` (un PNG trasparente diventa immagine più maschera SMask); la versione pubblica non contiene quella risorsa e nessuna occorrenza di nome, codice fiscale o numero del documento.
- **FIR-CA07** Le quattro righe della tabella FIR-R17 sono coperte da test; la quarta restituisce `via_non_valida`.
- **FIR-CA08** Con PAdES attiva, la verifica pyHanko del PDF risulta integra e l'immagine della firma è dentro l'area coperta.
- **FIR-CA09** Dopo la revoca il file non esiste più nell'archivio, `blob_sha256` è nullo e un nuovo invio da casella non domicilio senza PAdES è bloccato.
- **FIR-CA10** Ogni PDF firmato ha il suo evento `firma_apposta`, e nessun evento `firma_apposta` compare in `log_pubblico`.
- **FIR-CA11** Ripristino: da un backup successivo alla revoca il file della firma revocata non c'è; da un backup precedente, la riapplicazione delle revoche lo cancella prima di qualunque invio.

## 6. Decisioni aperte

- [decisione di Fabio] Firma in immagine obbligatoria anche con domicilio digitale, o solo consigliata? Proposta: consigliata.
- [decisione di Fabio] Colore dell'inchiostro predefinito: nero o blu. Proposta: blu (si distingue dal testo stampato).
- [decisione di Fabio] Firma generata: indicarla nel PDF come «firma riprodotta»? Proposta: no nel riquadro (sarebbe brutto), sì nell'evento `firma_apposta` (`origine`), in attesa della revisione legale (FIR-R27).

## 7. Fonti

- CAD art. 65: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-03-07;82~art65>
- DPR 445/2000 art. 38 [da verificare]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:presidente.repubblica:decreto:2000-12-28;445~art38>
- D.lgs. 33/2013 art. 5 [da verificare]: <https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2013-03-14;33~art5>
- Pillow ImageOps: <https://pillow.readthedocs.io/en/stable/reference/ImageOps.html>
- fpdf2: <https://py-pdf.github.io/fpdf2/>
- pypdf merge_page: <https://pypdf.readthedocs.io/en/stable/modules/PageObject.html>
- pillow-heif: <https://github.com/bigcat88/pillow_heif>
- pypdfium2: <https://github.com/pypdfium2-team/pypdfium2>
- fpdf2 pyproject: <https://github.com/py-pdf/fpdf2/blob/master/pyproject.toml>
- pyHanko: <https://github.com/MatthiasValvekens/pyHanko>
- rembg (scartata): <https://github.com/danielgatis/rembg>
- Licenze dei font, repository Google Fonts (cartelle `ofl/` e `apache/`, file `METADATA.pb`, verificati il 1/12/2026): <https://github.com/google/fonts/tree/main/ofl/mrssaintdelafield>, <https://github.com/google/fonts/tree/main/ofl/herrvonmuellerhoff>, <https://github.com/google/fonts/tree/main/ofl/allura>, <https://github.com/google/fonts/tree/main/ofl/greatvibes>, <https://github.com/google/fonts/tree/main/ofl/alexbrush>, <https://github.com/google/fonts/tree/main/ofl/sacramento>, <https://github.com/google/fonts/tree/main/ofl/dancingscript>, <https://github.com/google/fonts/tree/main/ofl/caveat>, <https://github.com/google/fonts/tree/main/apache/homemadeapple>
- SIL Open Font License 1.1: <https://openfontlicense.org/>
- Pillow `ImageFont`, `ImageDraw`, `Image.transform` (MESH): <https://pillow.readthedocs.io/en/stable/reference/ImageFont.html>, <https://pillow.readthedocs.io/en/stable/reference/ImageDraw.html>, <https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.Image.transform>
- opentype.js (MIT, 2.0.0 su npm il 1/12/2026), `Font.getPath` e `Path.toPathData`: <https://github.com/opentypejs/opentype.js>
- Animazione del tratto SVG con `stroke-dasharray`/`stroke-dashoffset` e `getTotalLength()`: <https://developer.mozilla.org/en-US/docs/Web/SVG/Attribute/stroke-dashoffset>, <https://developer.mozilla.org/en-US/docs/Web/API/SVGGeometryElement/getTotalLength>
- signature_pad (MIT; 5.1.8 pubblicata su npm il 27/11/2026, troppo recente: si fissa la precedente [da verificare]): <https://github.com/szimek/signature_pad>

## 8. Revisione

Revisione del 1/12/2026 (v0.2), 14 osservazioni (la revisione della v0.3 è nel registro, voce 0.4):

- **Accolte:** cifratura AES-256-GCM a busta al posto di Fernet (D-03, SEC-R06); `hmac_png` al posto di `sha256_png`, nome file casuale, `firma_apposta` evento privato; revoca con cancellazione crittografica (PRIV-R09), limite dichiarato sui PDF già inviati e criterio sul ripristino (FIR-CA11); FIR-R17 dichiarata prevalente su 02 PEC-R08 ed estesa alla segnalazione; prerequisiti su 01, 02, 09 annotati nell'introduzione (non modificati qui); comando unificato in `aco`; cryptography dipendenza diretta; prassi sulla «sottoscrizione» in immagine marcata [da verificare]; art. 20 c. 1-bis riformulato; HEIC con extra `pillow-heif` o messaggio «esporta in JPEG»; numero su rembg sostituito con stima marcata; meccanismo overlay fpdf2 + `merge_page`; test per nome risorsa; test su rotte di download e MCP; catena pypdfium2 → Pillow → img2pdf/fpdf2 con perdita del testo. [superato dalla decisione J del 1/12/2026: nessuna cifratura]
- **Accolta in parte:** l'osservazione 8 chiedeva di togliere i [da verificare] su art. 5 c. 3 d.lgs. 33/2013 e art. 38 c. 3 DPR 445/2000. La verifica su Normattiva non è stata fatta in questa revisione, quindi i [da verificare] restano: toglierli senza verifica violerebbe la regola sulle affermazioni.
- **Scartate:** nessuna.

## 9. Registro delle revisioni

- **0.4 (1/12/2026).** Intestazione allineata; FIR-R27: domicilio digitale iscritto, non PEC qualsiasi [da verificare con revisione legale]; stima del codice aggiornata; signature_pad: niente 5.1.8 (meno di due settimane); 02 PEC-R08 allineata a FIR-R17 (prerequisito a).
- **0.3 (1/12/2026).** Decisioni di Fabio del 1/12/2026: § 3.9 generatore di firma «a penna» (FIR-R26..R32: font OFL verificati, resa con Pillow, anteprima animata con opentype.js, firma a mano libera con signature_pad, avvertenza legale); FIR-R09 senza `keyring` (decisione C) e con la firma nell'archivio cifrato con nome = sha256 del cifrato, allineata a 12 LOC-R20 e 01 RICH-R21 (decisione F: tolta l'incoerenza con `privato/firme/`); FIR-CA04, CA05 aggiornati; colonne `origine`, `font`, `seme` in FIR-R10 (da riportare in 01 `firma_autografa`).
- **0.6 (1/12/2026).** Attuazione M3 in `aco/firme/` e `aco/pratiche/pdf.py`: foto (EXIF, Otsu su `histogram()`, alfa, ritaglio, 600 px, controlli FIR-R06, HEIC con messaggio), generatore con 4 font OFL inclusi (Mrs Saint Delafield predefinito, Allura, Alex Brush, Sacramento; Great Vibes escluso per il peso, 457 kB) con copertura degli accenti verificata da test, seme riproducibile; conferma con revoca della precedente e cancellazione del file (FIR-R23), revoca (FIR-R24), eventi privati `firma.confermata`, `firma.revocata`, `firma.apposta` (FIR-R12); riquadro in fondo mai spezzato (FIR-R13/R14) o testo FIR-R15; regola FIR-R17 controllata in anteprima e prima dell'accodamento (`via_non_valida`); CLI `aco firma foto|genera|revoca` con anteprima in `<dati>/anteprime/` cancellata alla conferma. Colonne `origine`, `font`, `seme` riportate in 01. Mancano: pagina web, anteprima animata (opentype.js), firma disegnata (signature_pad), cursore della soglia nell'interfaccia (in CLI `--soglia`), FIR-R16 (moduli degli enti), FIR-R19 (PAdES), FIR-R20 (versione pubblica), FIR-CA05 (rotte: non ci sono ancora rotte), parametri del generatore tarati su 20 nomi.
- **0.5 (1/12/2026).** Decisione J di Fabio («easy life»): niente cifratura della firma e dei documenti d'identità. FIR-R09/R10 (blob privato `0600`, colonne `blob_sha256` e `sha256_png` al posto di `hmac_png`, `file_cifrato`, `chiave_cifrata`, `nonce`, `id_chiave_master`), FIR-R11/R12/R18, FIR-R23/R24 (cancellazione del file al posto della cancellazione crittografica), § 4 senza `cryptography` né chiave master, FIR-CA01/04/05/09 riscritti.
