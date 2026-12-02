---
title: Limiti di invio dei gestori PEC
description: "Quanti messaggi al giorno, all'ora e al minuto si possono davvero inviare da una casella PEC italiana: gestori accreditati AgID, offerte ordinarie e «massive», clausole contro l'uso automatizzato, da dove veniva il default di 100 al giorno e quale casella usare per la prima campagna."
---

# Limiti di invio dei gestori PEC

**Versione 0.1 (2/12/2026).** Analisi per l'issue [#6](https://github.com/hermescenter/accessociviconline/issues/6). Fonti consultate il 2/12/2026, solo pagine pubbliche: nessun contatto con gestori o enti. Livelli: **[V]** letto su fonte primaria del gestore (pagina prodotto, manuale operativo, condizioni di contratto) con URL; **[R] riferita** (rivenditore, forum, snippet di ricerca); **[da verificare]** non trovato su fonte primaria. Ciò che segue come raccomandazione è una **proposta per Fabio**.

## In breve

- **Il «100 al giorno» non aveva fonte.** Nella specifica 0.3 (1/12/2026) si scriveva «Poste circa 200/giorno, Aruba "illimitato"» da un forum [R], con «default prudente 100», cioè la metà; da lì è passato in 02 PEC-R05b, 04 LIM-10, nello schema (`DEFAULT 100`) e nella programmazione dell'osservatorio. Mai verificato (#6).
- **Solo due gestori pubblicano un tetto giornaliero per le caselle ordinarie:** Poste/Postel (200, 500 o 1.000 invii al giorno secondo il piano) e, come esempio di «invio massivo», Register (500 al giorno). Aruba e Legalmail ordinarie non hanno un tetto giornaliero pubblicato.
- **Il vincolo che conta non è il numero ma l'uso da programma.** Le condizioni di Poste/Postel vietano l'uso «di software automatici»; quelle di Legalmail ordinaria limitano a **6 messaggi al minuto** con divieto di «programmi software automatizzati»; Aruba ammette applicazioni software solo dopo **approvazione del gestore** e con OAuth 2.0. Accesso Civico Online invia da programma (SMTP, 02 PEC-R17): una casella ordinaria usata per una campagna rischia la sospensione per contratto, qualunque sia il ritmo.
- **Esistono caselle fatte per gli invii automatizzati** con limiti contrattuali pubblici: **Legalmail Massiva/Maxi** di InfoCert, da 60 messaggi al minuto e 10.000 al giorno (Essential, 450 € + IVA l'anno), ricevute escluse dal conteggio. TI Trust Technologies ha una «casella applicativa» a tagli giornalieri non pubblicati.
- **Proposta per la prima campagna:** **una** casella Legalmail Massiva/Maxi Essential, intestata al richiedente (Associazione Hermes), configurata con margine a 30 al minuto, 1.000 all'ora, 5.000 al giorno. Più caselle ordinarie non servono e Aruba vieta espressamente di aggirare i limiti con più account.
- **Nuovi default di Accesso Civico Online per una casella di gestore sconosciuto:** 5 al minuto, 60 all'ora, **150 al giorno** (sotto i 6 al minuto di Legalmail e i 200 al giorno di Poste Base, i limiti pubblicati più stretti), al posto di 5 / 60 / 100. Preset per gestore facoltativi come **dati** in `config/preset-pec.yaml`, mai logica nel codice (02 PEC-R05c).

## 1. Chi è gestore (elenco AgID)

L'[elenco pubblico dei gestori PEC di AgID](https://www.agid.gov.it/it/piattaforme/posta-elettronica-certificata/elenco-gestori-pec) (art. 14 DPR 68/2005; pagina modificata il 29/10/2026 secondo l'intestazione `Last-Modified`; risponde 403 ai programmi senza User-Agent da browser) conta **14 gestori attivi**: Aruba PEC, Cedacri, Consiglio Nazionale del Notariato, IN.TE.S.A., InfoCert, Intesi Group, Namirial, Notartel, Poste Italiane, Postel, ReeVo, Register S.p.A., Telecom Italia Trust Technologies, Università Federico II [V].

Molti nomi noti **non sono gestori** o hanno cessato; vale il limite di chi eroga la casella:

| nome | stato | chi eroga la casella |
|---|---|---|
| Actalis | cessato il 20/5/2024 [V] | Aruba PEC |
| Fastweb | cessato il 27/2/2019 [V] | InfoCert (MX `mx.cert.legalmail.it`) |
| InfoCamere | cessato il 15/1/2008 [V] | InfoCert |
| Sogei | cessato l'11/3/2024 [V] | InfoCert |
| Irideos, KPNQwest (Kolst) | cessati 2018-2024 [V] | Intesi Group |
| ITnet | cessato il 31/12/2024 [V] | ReeVo |
| Libero Mail PEC (Italiaonline) | rivenditore | ReeVo ([condizioni](https://info.libero.it/contratti/libero-mail-pec/)) [V]; **non** Legalmail |
| TIM PEC | marchio | TI Trust Technologies (MX `mail.telecompost.it`) |
| Postecertifica | marchio | Postel ([pagina](https://www.poste.it/prodotti/pec-postecertifica.html)) |
| Ifin, Unimatica | non gestori | MX verso Actalis/Aruba [da verificare: inferenza dai record MX] |
| Lextel | non gestore | rivende Legalmail ([pagina](https://www.lextel.it/posta-elettronica-certificata/acquisto-pec/)) [R] |
| Sielte, Uno PEC, Inforgest, Cloud PEC | non gestori; nessun documento sui limiti | `cloudpec.it` → MX Namirial [da verificare] |

**Norma.** Il DM 2/11/2005, art. 12 ([testo](https://www.agid.gov.it/sites/default/files/repository_files/leggi_decreti_direttive/dm_2-nov-2005.pdf)), lascia al gestore il numero massimo di destinatari e la dimensione del messaggio, con un minimo garantito di 50 destinatari e 30 MB (prodotto destinatari × dimensione). **Nessuna norma fissa un limite di invii al giorno**: lo decide il contratto. Il limite di 100 MB è una scelta dei gestori. Le regole tecniche (§ 6.3.1) rifiutano i messaggi con destinatari in Ccn.

## 2. Tabella per gestore e piano

Prezzi annui come pubblicati (IVA indicata). «—» = non pubblicato.

| gestore e piano | prezzo annuo | invii al giorno | al minuto | destinatari per messaggio | dimensione | uso da programma | fonte | livello |
|---|---|---|---|---|---|---|---|---|
| Poste/Postel Postecertifica Base | 7 € IVA incl. | **200** | — | 250 (tabella) o 100 (testo) | 100 MB | **vietato** salvo accordi (CGS art. 11.3 d) | [prodotto](https://www.poste.it/prodotti/pec-postecertifica.html), [CGS privati](https://www.media.poste.it/9339f6ff-d199-40e2-8322-abcc7d2b9788/file/pec_postecertifica_cgc_privati), [manuale 1.2](https://www.media.poste.it/b22c9cf8-0d42-47ce-808a-205c84215064/file/pec_postecertifica_manuale_operativo) | V |
| Postecertifica PLUS | 25 € IVA incl. | **500** | — | come sopra | 100 MB | vietato salvo accordi | come sopra | V |
| Postecertifica TOP | 40 € IVA incl. | **1.000** | — | come sopra | 100 MB | vietato salvo accordi | come sopra | V |
| Poste Postemail Certificata business | — | 200 salvo accordi (art. 4.1) | — | 100 | 100 MB | vietato salvo accordi; volumi superiori con «limiti di invii concordati» (MO § 6.2.3) | [CGS business](https://business.poste.it/business/files/1476535586962/proposta-contrattuale-cgs-pec.pdf), [MO 3.4](https://postecert.poste.it/pec/download/MOP_PEC.pdf) | V |
| Aruba PEC Standard / Pro / Premium | 9,90 € (5 € il 1° anno) / 25 € / 40 € + IVA | — («traffico illimitato») | — | 500 (policy § 5) | 100 MB destinatari × dimensione | solo applicazioni **approvate** dal gestore, con OAuth 2.0 (MO § 7.3.4); vietato aggirare i limiti con più account (policy § 5); oltre 8.000 destinatari al giorno «trasmissioni di massa» con soglie crescenti (policy § 6, non chiaro se valga per la PEC) | [comparazione](https://www.pec.it/comparazione-pec.aspx), [manuale 3.9](https://www.pec.it/documents/tc-files/it/3_manualeoperativo.pdf), [policy 2.2](https://www.pec.it/documents/tc-files/it/2_arubapolicyutilizzo.pdf) | V |
| Aruba PEC Massiva / Enterprise | — | — | — | — | — | per invii elevati | pagine in 404 il 2/12/2026 | da verificare |
| Register PEC Agile / Unica | 54,15 € / da 68,60 € + IVA | 500 come esempio di «invio massivo» che giustifica interventi (MO § 8) | — | 300 | 100 MB (webmail 30 MB) | casella che invia spam bloccata cambiando la password (§ 8.2.2); «maggiori volumi» con accordo (§ 5.2) | [prodotto](https://www.register.it/pec/), [MO 6.3](https://www.register.it/pec/Manuale_Operativo_PEC_Register_it.pdf), [ordine di servizio](https://www.register.it/wp-content/uploads/OdS_PecAgile_online.pdf) | V (tetto ambiguo) |
| InfoCert Legalmail Personal / Professional | 7,90 € / 15,90 € + IVA | 5 / 12 invii **compresi** per anno, poi a pacchetti | **6** | 1.000 | 100 MB (allegati garantiti 70 MB) | **vietato** («programmi software automatizzati», Allegato tecnico § 3.1) | [prodotto](https://tinextainfocert.infocert.it/pec), [Allegato tecnico v7](https://qtsp.infocert.it/pdf/Allegato_Tecnico_LegalMail.pdf), [MO 2.24](https://qtsp.infocert.it/pdf/ICERT_PEC_MO.pdf) | V |
| Legalmail Bronze / Silver / Gold | 18,90 € / 32,90 € / 64,90 € + IVA | illimitati | **6** | 1.000 | 100 MB | vietato (come sopra) | come sopra | V |
| **Legalmail Massiva/Maxi Essential** | **450 € + IVA** | **10.000** (200.000 l'anno) | **60** | 1.000 | 100 MB | **previsto**: «usualmente effettuato mediante l'impiego di sistemi automatizzati»; ricevute escluse dal conteggio; valori ampliabili a richiesta | [Legalmail Maxi](https://www.infocert.it/pec/legalmail-maxi), [Allegato tecnico § 2](https://qtsp.infocert.it/pdf/Allegato_Tecnico_LegalMail.pdf) | V |
| Legalmail Maxi Pro | 650 € + IVA | 25.000 (400.000 l'anno) | 120 | 1.000 | 100 MB | previsto | [Legalmail Maxi](https://www.infocert.it/pec/legalmail-maxi) | V |
| Legalmail Maxi Business | 2.000 € + IVA | 75.000 (800.000 l'anno) | 240 | 1.000 | 100 MB | previsto | come sopra | V |
| Legalmail Massiva 4 | — | 200.000 | 480 | — | — | previsto | [scheda del rivenditore Visura](https://www.visura.it/wp-content/uploads/2026/07/Posta-Elettronica-Certificata-Legalmail-Invio-Massivo.pdf) | R |
| Namirial PEC Professional / Business / Enterprise | 24 € / 36 € / 64 € + IVA (2,99 € il 1° anno) | — («messaggi illimitati») | — | 500 | 100 MB | antispam: casella in sola consultazione (condizioni art. 11-12) | [prodotto](https://www.namirial.it/pec/), [condizioni](https://static.namirial.com/docs/it/termini-e-condizioni-generali-di-contratto-pec.pdf) | V (limiti giornalieri da verificare) |
| TIM PEC (TI Trust Technologies) | 9,99 € IVA incl. (6,99 € il 1° anno) | — | — | 1.000 | 100 MB destinatari × dimensione | — | [prodotto](https://www.tim.it/tim-pec), [MO TI Trust](https://www.trusttechnologies.it/media/wysiwyg/Documents/pec/CERTPECE.TT_.SOMO14000.07-Manuale-Operativo-PEC-signed.pdf) § 5.5 | V |
| TI Trust Technologies casella applicativa | — | «tagli» per invii giornalieri, non pubblicati | — | 1.000 | 100 MB | previsto (MO § 5.3.2.3.2) | [MO TI Trust](https://www.trusttechnologies.it/media/wysiwyg/Documents/pec/CERTPECE.TT_.SOMO14000.07-Manuale-Operativo-PEC-signed.pdf) | V (valori da verificare) |
| Intesi Group | — | — | — | contenuto analogo a più di 100 destinatari vietato (art. 9) | — | — | [condizioni 1.3](https://www.intesigroup.com/it/wp-content/uploads/sites/3/2025/05/PEC-Termini_CondizioniV.1.3_ITA.pdf) | V |

**Riferimento per la PA.** Nella gara Consip PELPEC1 la casella PEC standard doveva inviare «almeno 500» messaggi al giorno, ricevuti senza limite ([risposte ai chiarimenti](https://www.consip.it/sites/default/files/bandi/documentazione_non_firmata/ID%201804%20-%20PELPEC1%20-%20Risposte%20ai%20Chiarimenti_def.pdf), risposta 3) [V].

**Servizi di invio massivo via API** (non SMTP: richiederebbero codice nuovo in Accesso Civico Online, quindi fuori dalla prima campagna): [Openapi «PEC Massiva»](https://openapi.com/products/massive-rem-delivery-api) (99 € l'anno più 0,05 € a messaggio, 3.500 al giorno di default, gestore sottostante non dichiarato) [V]; [Namirial PECMailer](https://focus.namirial.com/it/pec-multiple/), che invia un messaggio per destinatario «bypassando di fatto i limiti del gestore» [V]; [Legalmail API REST](https://developers.infocert.digital/legalmail/), limiti e prezzi non pubblicati [da verificare].

**Comportamento oltre soglia.** Nessun gestore pubblica codici o testi SMTP né la durata dei blocchi [da verificare]. Documentati: blocco con cambio di password per spam (Legalmail oltre 10 messaggi di spam in un'ora, MO InfoCert § 4.8.3; Register § 8.2.2); sospensione «immediatamente e senza alcun preavviso» (Poste business art. 4.5); sospensione della trasmissione (Aruba MO § 4.2.5); casella in sola consultazione (Namirial art. 12). Per questo PEC-R18b resta una lista di parole chiave **[proposta]** da completare con i testi reali (`tests/pec/limiti/`), e il collaudo delle caselle reali (#9) deve registrarli.

**Testimonianze [R].** Un thread di forum.fibra.click riporterebbe Aruba «illimitata» e Poste a 200 al giorno: è la fonte della spec 0.3; la pagina risponde 403 e la leggiamo solo dallo snippet di ricerca. Nessuna issue GitHub o domanda su Stack Overflow con errori SMTP di superamento delle caselle PEC trovata.

## 3. Copie dei documenti (sha256)

| documento | sha256 |
|---|---|
| Allegato tecnico Legalmail v7 (11/5/2026) | `eaf6b8e008f00f1dd327dd83789199d65200e35630478746c2a39a78ba66c812` |
| Manuale operativo InfoCert ICERT-PEC-MO 2.24 | `893b3502e2cb1166720a0ada780ffcf56bea0083a1e13983da9df68d2ebd4bdb` |
| Manuale operativo Aruba PEC 3.9 | `5995a8bd42abb9dcbf7264ddfb434e8c4bb86757331e55604eb6fa5d100c9380` |
| Policy d'uso Aruba 2.2 | `d3592ae79fa37b39431f78a0e617c7375f7501b0986e0a8707323b66d4ac7899` |
| Manuale operativo Register 6.3 | `b49f21f61e7a68273297c09fe3720f2f19ea9b6aa1d8af6bc876f439cb616779` |
| Ordine di servizio PEC Agile Register | `1b81b9249675e2542588af03cdc08d330e479f7ee0df13793e2b8c0008ac3a01` |
| Manuale operativo Postecert 3.4 | `59105f137a2bc80bc8959c24d225c7ea130edd6fbaabebef82fc95870488a48b` |
| DM 2/11/2005 | `bd61c1e22c4836fb921737fec87228fed0764809db11bf920f71baf7d3e00154` |
| Consip PELPEC1, risposte ai chiarimenti | `fff02613c55a21a17fa0d9b163e2325040dbe3cb975c3e3a3378bbad939e5026` |

Gli sha256 si rifanno scaricando gli URL della tabella sopra (`sha256sum`); se il gestore pubblica una versione nuova, l'impronta cambia e la riga va aggiornata.

## 4. Raccomandazione per la prima campagna (proposta per Fabio)

**Il fabbisogno.** La programmazione dell'osservatorio (8.066 enti, 20.978 richieste in tutto, prima richiesta singola e poi una al mese per ente; [campagne ICT](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/)) chiede al massimo circa 2.200 PEC al mese con una casella da 100 al giorno; per far partire **tutte le 8.066 prime richieste nel mese 1** servono circa 370 invii al giorno nei 22 giorni di invio, più seguiti (solleciti, riesami) e risposte. In un anno restano molto sotto le 200.000 della Legalmail Massiva Essential. Il limite vero è la **politica di invio** (rampa 50 → 200 → 500 al giorno per campagna, 1 richiesta ogni N giorni per ente), non la casella.

**Quale casella.**

1. **Una** casella **Legalmail Massiva/Maxi Essential** (450 € + IVA l'anno): l'unica offerta trovata con limiti contrattuali pubblici **e** uso automatizzato previsto dal contratto. Va intestata al richiedente (Associazione Hermes, persona giuridica con il legale rappresentante), così l'istanza è valida ai sensi dell'art. 65 CAD (02 PEC-R08). [da verificare prima dell'acquisto: accesso SMTP/IMAP con utente e password (non solo API), testo del contratto Maxi, e se la quota «ricezioni» conta anche le risposte degli enti].
2. Alternative valutate e scartate per una campagna: Postecertifica TOP (1.000 al giorno, 40 €) e Legalmail ordinaria vietano l'uso da software; Aruba ordinaria richiede l'approvazione del gestore per le applicazioni e non pubblica limiti; Register ha un tetto solo come esempio; i servizi via API (Openapi, PECMailer) costano di più per messaggio e richiedono codice nuovo; più caselle ordinarie violano la policy Aruba («aggirare questa limitazione mediante la creazione di più account») e restano soggette ai divieti di software.
3. Per una **persona** che invia poche richieste dalla propria casella ordinaria (uso locale, 12) non cambia nulla: l'invio è un gesto suo, a pochi enti, e i default bassi restano sotto ogni limite pubblicato.

**Valori per la casella consigliata (con margine).**

| parametro | valore | perché |
|---|---|---|
| `max_per_minuto` | 30 | metà dei 60 contrattuali |
| `max_per_ora` | 1.000 | il gestore non pubblica un limite orario; nostra scelta, sotto 60 × 60 |
| `max_per_giorno` | 5.000 | metà dei 10.000 contrattuali |
| capacità nella finestra 9-12 (04 SCH-R42) | min(5.000, 1.000 × 3, 30 × 180) = **3.000** al giorno | molto sopra la rampa di campagna (≤ 500) |

**Nuovi default dell'istanza** (casella di gestore sconosciuto, 02 PEC-R05b): **5 al minuto, 60 all'ora, 150 al giorno** (capacità 150 nella finestra 9-12). Sono sotto i limiti pubblicati più stretti per caselle ordinarie (6 al minuto Legalmail, 200 al giorno Postecertifica Base, con un margine del 25 %); restano un valore di riserva, non un'autorizzazione all'uso automatizzato di una casella ordinaria.

**Una casella o più?** Una. Programmazione dell'osservatorio ricalcolata il 2/12/2026 (`programmazione_mensile_aco.py` 0.2, primo invio ipotetico 11/1/2027; dettaglio nella pagina [campagne ICT](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/#programmazione-prima-richiesta-singola-poi-una-al-mese)):

| scenario | invii al giorno (finestra 9-12) | PEC nel mese 1 | tutte le 8.066 prime richieste partite | fine |
|---|---|---|---|---|
| precedente: 1 casella da 100 al giorno | 100 | 2.200 | mese 6 (8/7/2027) | 27/6/2031 |
| 1 casella ordinaria con i nuovi default (5 / 60 / 150) | 150 | 3.300 | mese 4 (4/5/2027) | 27/6/2031 |
| 3 caselle ordinarie (5 / 60 / 150) | 450 | 8.066 | mese 1 (8/2/2027) | 27/6/2031 |
| **1 casella Legalmail Massiva/Maxi Essential (30 / 1.000 / 5.000)** | 3.000 | 8.066 | **mese 1 (1/2/2027)** | 27/6/2031 |

Con la casella consigliata a frenare è la rampa per campagna, non la casella: il giorno più carico ha 1.000 PEC (due campagne di richieste singole a 500), un terzo del tetto configurato e un decimo di quello contrattuale. La fine non dipende dalla casella: la decide la coda degli enti con molte richieste (una al mese). Una seconda casella Massiva servirebbe solo come riserva in caso di sospensione, e va decisa per costo.

## 5. Rischi

- **Clausole contrattuali.** Il rischio maggiore non è il numero ma il divieto di uso automatizzato nelle caselle ordinarie (Poste, Legalmail) e l'approvazione richiesta da Aruba. Una sospensione «senza preavviso» a campagna avviata blocca anche la ricezione delle risposte, con termini di legge che corrono.
- **Blocchi antispam.** Le richieste hanno testo simile verso molti enti: Intesi vieta contenuti analoghi a più di 100 destinatari, Aruba ne fissa 500 per contenuti analoghi. Accesso Civico Online invia **un messaggio per ente**, personalizzato (CIG, ente, documenti), mai destinatari multipli; resta da verificare con il gestore scelto che una campagna non sia letta come «trasmissione di massa» [da verificare].
- **Reputazione e ricezione.** Ogni invio produce due ricevute (accettazione, consegna) e poi la risposta dell'ente: con 20.000 invii sono oltre 40.000 messaggi in arrivo. La Massiva tiene 20.000 messaggi in inbox senza degrado e 50 GB: Accesso Civico Online archivia i messaggi nell'archivio content-addressed; la minimizzazione della casella (02 PEC-R23b) va valutata.
- **Errori non documentati.** Senza testi SMTP pubblici, il riconoscimento dei superamenti (PEC-R18b) è euristico: la pausa con attesa crescente (PEC-R18c-R18e) evita di insistere.
- **Prezzi e condizioni cambiano.** Gli sha256 sopra fissano le versioni lette; prima di acquistare si rilegge il contratto.

## 6. Cosa cambia in Accesso Civico Online

- 02 PEC-R05b: default 5 / 60 / **150** con le fonti; la «conta delle ricevute» non è più ipotetica per Legalmail Massiva (escluse dal conteggio); PEC-R05c: preset dei gestori come dati in `config/preset-pec.yaml` (limiti, fonte, data), solo per precompilare; nessuna logica per gestore nel codice.
- 01 `casella_pec`: default di `max_per_minuto` 5, `max_per_ora` 60, `max_per_giorno` 150.
- 04 LIM-10 e SCH-R42: esempio con i nuovi default.
- [Politica di invio](../limiti-di-invio.md): i limiti della casella e il rimando a questa pagina.

---

*Registro delle revisioni.* 0.1 (2/12/2026): prima versione: elenco AgID, 17 righe per gestore e piano con fonti, origine del default 100, proposta di una casella Legalmail Massiva/Maxi Essential (30 / 1.000 / 5.000) e nuovi default dell'istanza 5 / 60 / 150 (#6).
