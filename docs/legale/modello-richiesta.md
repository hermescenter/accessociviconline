---
description: "Modello generico e parametrico della richiesta di accesso civico generalizzato inviata via PEC da Accesso Civico Online: testo base, parametri, blocchi di categoria e clausola di ripiego per i motivi ostativi."
title: Modello di richiesta
---

# Modello di richiesta (generico)

**Versione 0.6 (15/12/2026), in revisione legale.** Il testo modificabile per gli avvocati è nel [documento condiviso del modello](https://claude.ai/artifact/5USNu1gdLnSWpTPNdiGtNe) (fermo alla 0.4: il paragrafo sulle tre causali di rigetto della 0.5 e della 0.6 è solo qui). Le domande per la revisione sono raccolte a parte, nella [richiesta di revisione legale](https://claude.ai/artifact/LC6NW82PoHpPqzB2HTunSe). Questa pagina riporta la versione corrente; nessuna richiesta parte prima della revisione.

Ogni richiesta è fatta di un **testo base**, uguale per tutti, e di un **blocco di categoria** che la campagna definisce: destinatari, documenti richiesti, documenti esclusi, ripiego in caso di motivi ostativi. Il software riempie i parametri tra parentesi graffe. Le categorie delle campagne dell'osservatorio sulla spesa ICT sono descritte nella [pagina delle campagne](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/).

## Parametri

| parametro | cosa contiene | esempio |
|---|---|---|
| `{categoria}` | categoria definita dalla campagna | acquisti tramite convenzioni |
| `{ente}`, `{pec_destinatario}`, `{ufficio}` | destinatario da IndicePA o dall'ufficio indicato in Amministrazione trasparente | Comune di Esempio, URP |
| `{riferimento}` | l'atto o il contratto a cui si riferiscono i documenti | CIG 1234567890 |
| `{periodo}` | arco temporale, sempre limitato | 2022-2025 |
| `{documenti_richiesti}` | elenco chiuso e numerato, dalla categoria, ristretto al caso | 1. Piano dei fabbisogni; 2. contratto |
| `{documenti_esclusi}` | ciò che **non** si chiede, dalla categoria | offerta tecnica integrale, dati personali |
| `{ripiego}` | sottoinsieme utile se ci sono motivi ostativi | elenco dei servizi e paese dei dati |
| `{finalita}` | finalità dichiarata, facoltativa per legge | ricerca e controllo della spesa ICT |
| `{richiedente}`, `{qualita}` | persona fisica, o legale rappresentante / delegato di una persona giuridica | Mario Rossi, presidente di Associazione X |
| `{pec_ricezione}` | domicilio digitale per le risposte: la casella di ricezione della campagna o dell'istanza; se non è impostata, la casella da cui parte la richiesta (come fino alla 0.3) | risposte@pec.esempio.it |
| `{numero_tipi}`, `{numero_contratti}`, `{numero_massimo}` | calcolati dal software: tipi di documento, contratti (CIG) e numero massimo di documenti (tipi × contratti) | 3, 3, 9 |
| `{giorni_fra_richieste}` | intervallo minimo fra due richieste allo stesso ente tramite la piattaforma, il limite per ente dell'istanza ([politica di invio](../limiti-di-invio.md)) | 7 |
| `{codice_pratica}`, `{impronta}` | identificativo univoco e sha256 del testo | ACO-2026-000123 |
| `{ambito_categoria}` | categoria dell'art. 2-bis d.lgs. 33/2013 del destinatario, dal record di ambito soggettivo (spec 18) | società in controllo pubblico (art. 2-bis, comma 2, lettera b), del d.lgs. 33/2013) |
| `{ambito_controllo}` | chi controlla la società e con quale quota | 99,56 % Ministero dell'economia e delle finanze |
| righe dei titoli: `{isin}`, `{data_emissione}`, `{mercato}`, `{scadenza}`, `{data_rimborso}`, `{fonte}` | strumenti finanziari diversi dalle azioni della società, uno per riga | XS1237519571, 28/5/2015, Euronext Dublin MSM (regolamentato), 28/5/2020, 28/5/2020, link alla prova |
| `{ambito_analisi_url}` | indirizzo stabile della scheda della società nell'analisi pubblica | https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/#rai |
| `{ambito_conclusione}` | conclusione dell'analisi sulla qualifica di «società quotata» | dalle fonti indicate gli strumenti emessi entro il 31/12/2015 risultano tutti rimborsati… |

Regole applicate sempre dal software:

1. Un ente, una richiesta, un `{riferimento}`: mai «tutti gli atti».
2. Solo documenti che esistono già e sono individuati per nome; nessuna elaborazione, nessun conteggio o prospetto da preparare (Cons. Stato, sez. III, 7973/2025, [analisi legale](analisi.md) § 2.1).
3. Se un documento è già pubblicato, basta il link.
4. Ogni campagna definisce un blocco di categoria con le stesse voci.

## Testo base

---

**A:** {ente} — {ufficio}
**PEC:** {pec_destinatario}
**Oggetto:** Istanza di accesso civico generalizzato (art. 5 c. 2 d.lgs. 33/2013) — {riferimento} — rif. {codice_pratica}

Il/la sottoscritto/a {richiedente}, {qualita}, **domicilio digitale per ogni comunicazione relativa alla presente istanza: {pec_ricezione}**, chiede ai sensi dell'art. 5 c. 2 del d.lgs. 33/2013 l'accesso ai seguenti documenti, già detenuti da codesta amministrazione e relativi a {riferimento}, periodo {periodo}:

{documenti_richiesti}

**Non si chiedono:** {documenti_esclusi}. Non si chiedono dati personali: dove presenti, si accetta l'oscuramento.

**Modalità.** Copia in formato elettronico via PEC al domicilio digitale sopra indicato, nel formato in cui i documenti sono già detenuti. Se un documento è già pubblicato, è sufficiente indicarne il link.

**Perché la richiesta non è massiva, non è onerosa e non richiede elaborazione** (Circolare FOIA n. 2/2017, § 7; Linee guida ANAC n. 1309/2016, § 4.2). Si offrono a codesta amministrazione gli elementi per valutarla:

1. **Non è massiva.** L'oggetto è determinato: si chiedono {numero_tipi} tipi di documento, elencati uno per uno, per i {numero_contratti} contratti individuati dal CIG, periodo {periodo}, cioè **al massimo {numero_massimo} documenti** in tutto. Non si chiede «tutta la documentazione» né un numero indeterminato o eterogeneo di atti. Non si tratta di richieste plurime ravvicinate: tra questa e ogni altra richiesta inviata a codesta amministrazione tramite la piattaforma Accesso Civico Online intercorrono almeno {giorni_fra_richieste} giorni, secondo una politica di invio pubblica ({url_politica_di_invio}).
2. **Non è onerosa.** I documenti sono riconducibili al fascicolo di ciascun contratto, individuato dal CIG, e al protocollo di codesta amministrazione: il loro reperimento non richiede ricerche estese. Molti documenti dei contratti pubblici sono soggetti a obblighi di pubblicazione (art. 37 del d.lgs. 33/2013) o già pubblicati nella Banca dati nazionale dei contratti pubblici: per ogni documento già pubblicato è sufficiente indicare il link. Se la richiesta apparisse comunque onerosa, si chiede di contattare il/la sottoscritto/a prima di ogni decisione: è disponibile a ridefinirne l'oggetto (Circolare FOIA n. 2/2017, § 7), anche ricevendo i documenti in più invii.
3. **Non richiede elaborazione.** Si chiedono documenti già formati e detenuti, nel formato in cui sono conservati. Non si chiede di estrarre, aggregare, contare, riordinare o sistematizzare dati, né di creare documenti nuovi{: dove la richiesta nomina un elenco, un prospetto o un riepilogo, si intende il documento già esistente che lo contiene e, se non esiste, è sufficiente dichiararlo}. L'unica operazione eventuale è l'oscuramento dei dati personali.

L'accesso civico generalizzato si applica anche agli atti delle procedure di affidamento e di esecuzione dei contratti pubblici (Consiglio di Stato, Adunanza plenaria, sentenza n. 10 del 2 aprile 2020).

*Senza contratti (richiesta non legata a CIG) spariscono il fascicolo del contratto, il richiamo all'art. 37 e alla BDNCP e la frase sulla Plenaria; il numero massimo di documenti è il numero dei tipi. La frase tra graffe sugli elenchi compare solo se un documento richiesto nomina un elenco, un prospetto o un riepilogo.*

**Accesso parziale.** Se per uno o più documenti ricorrono i limiti dell'art. 5-bis, si chiede l'accesso parziale (art. 5-bis c. 4) con oscuramento delle sole parti escluse e, in subordine, quanto indicato qui: {ripiego}. Si chiede che l'eventuale diniego indichi, per ciascun documento, il limite applicato e la motivazione.

**Finalità (facoltativa).** {finalita}. I documenti ricevuti potranno essere pubblicati, previo oscuramento dei dati personali.

*Blocco facoltativo «Ambito di applicazione»: il software lo inserisce da solo quando il destinatario ha un record di ambito soggettivo con titoli e conclusione (spec 18 AMB-R10); altrimenti non compare.*

**Ambito di applicazione.** Codesta società è {ambito_categoria}, sotto il controllo di: {ambito_controllo}. Strumenti finanziari diversi dalle azioni risultanti dalle fonti pubbliche:
- ISIN {isin}, emesso il {data_emissione}, mercato: {mercato}, scadenza {scadenza}, rimborso: {data_rimborso} (fonte: {fonte})
- … una riga per titolo

{ambito_conclusione} Analisi completa, con le fonti: {ambito_analisi_url}.

Qualora codesta società ritenga di non rientrare nell'ambito, si chiede di indicarne nel provvedimento la ragione puntuale, con riferimento agli strumenti finanziari sopra elencati.

*Fine del blocco facoltativo.*

Si ricorda il termine di 30 giorni (art. 5 c. 6) e, in caso di diniego o mancata risposta, la facoltà di riesame presso il RPCT (art. 5 c. 7).

Si allega copia del documento d'identità del richiedente (art. 65 c. 1 lett. c CAD), salvo invio dal suo domicilio digitale.

{luogo_data} — {firma}

Identificativo della richiesta: {codice_pratica} · impronta {impronta}

---

## Clausola di ripiego per i motivi ostativi

La clausola anticipa i dinieghi più probabili e indica un sottoinsieme che serve comunque alla finalità, così l'ente può rispondere in parte invece di negare tutto (art. 5-bis c. 4).

| motivo ostativo probabile | base | cosa ci serve comunque | cosa rinunciamo a chiedere |
|---|---|---|---|
| sicurezza pubblica o nazionale, sicurezza informatica | art. 5-bis c. 1 lett. a, b | tipo di servizio, prodotto, fornitore tecnologico, paese o region dei dati | architetture, indirizzi, configurazioni, vulnerabilità, nomi dei sistemi |
| interessi economici e commerciali, segreti tecnici | art. 5-bis c. 2 lett. c | prezzi unitari aggiudicati, quantità, elenco prodotti con marchio | relazione tecnica, know-how, prezzi di altri clienti del fornitore |
| protezione dei dati personali | art. 5-bis c. 2 lett. a | il documento con i dati personali oscurati | nominativi, recapiti, dati di utenti e dipendenti |
| richiesta onerosa o «massiva» | Circ. FOIA 2/2017, Linee guida ANAC 1309/2016 § 4.2 | il primo documento dell'elenco, poi gli altri in invii successivi | nessuna rinuncia: si concorda il calendario |
| documento non detenuto | art. 5 c. 2 | l'indicazione dell'ufficio o dell'ente che lo detiene | — |

Nel software il blocco di categoria è un oggetto riusabile e versionato (spec 17, [categorie di richiesta](../spec/17-categorie-richiesta.md)) e il testo base è il modello `richiesta_generalizzato` v7 (la v6 con il paragrafo riscritto voce per voce sulle tre causali di rigetto, spec 17 CAT-R25; la v6 è la v5 più il paragrafo «Richiesta determinata e non onerosa», spec 17 CAT-R24; la v5 è la v4 con il domicilio digitale per le risposte; la v4 è la v3 più il blocco facoltativo «Ambito di applicazione», spec 18; la v3 è la v2 più l'elenco dei contratti: una richiesta può riferirsi a fino a 10 CIG dello stesso ente, con gli stessi tipi di documento per ciascuno, decisione di Fabio del 2/12/2026; spec 04 CAM-R04b, 17 CAT-R23; la frase «se per un contratto un documento non esiste, è sufficiente indicarlo» è una proposta da sottoporre alla revisione legale); esempi in `esempi/categorie/` del repository. Regola del software: ogni categoria dichiara il suo `{ripiego}`. Quando arriva un diniego parziale, la piattaforma confronta ciò che è arrivato con il ripiego: se il ripiego è soddisfatto la pratica si chiude come «parziale, utile», altrimenti propone il riesame al RPCT, che resta una decisione umana.

## Varianti previste

- **Sollecito** (giorno 25): richiama pratica, data e termine.
- **Riesame al RPCT** (art. 5 c. 7): richiama la richiesta, la mancata risposta o il diniego con i suoi motivi, chiede decisione entro 20 giorni.
- **Segnalazione ad ANAC**, con RPCT in copia: fatti, cronologia con ricevute PEC, inadempienze di sistema riscontrate. Mai automatica.
- **Modulo dell'ente**: se l'ente pubblica un proprio modulo, la piattaforma può compilarlo o allegarlo compilato.

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.6 | 2026-12-15 | richiesta di Fabio (#33): il paragrafo diventa **«Perché la richiesta non è massiva, non è onerosa e non richiede elaborazione»**, con una voce numerata per ciascuna causale di rigetto e i numeri della richiesta. «Dialogo» entra in «Non è onerosa» come richiesta di essere contattati prima di ogni decisione. Il reperimento «non richiede ricerche estese». Frase sugli elenchi: si intende il documento già esistente. La piattaforma mostra le stesse tre verifiche, con gli avvisi, a chi compila e a chi approva (spec 17 CAT-R25). Modello `richiesta_generalizzato` v7. Domande per la revisione: [analisi legale](analisi.md) § 7, domanda 12 |
| 0.5 | 2026-12-14 | paragrafo **«Richiesta determinata e non onerosa»** dopo «Modalità» (decisione di Fabio del 14/12/2026, dopo il contributo sulla giurisprudenza, [analisi legale](analisi.md) 0.6 § 2.1). Il paragrafo dice esplicitamente: oggetto determinato con il numero massimo di documenti; nessuna elaborazione; reperimento semplice dal fascicolo del contratto e dal protocollo, senza onerosità; documenti spesso già pubblici (art. 37 d.lgs. 33/2013, BDNCP), per i quali basta il link; nessuna richiesta plurima ravvicinata, con l'intervallo minimo per ente e la politica di invio pubblica. Per i contratti aggiunge il richiamo all'Ad. Plen. 10/2020. Modello `richiesta_generalizzato` v6. Domande per la revisione: § 7 dell'analisi legale, domande 9-12 |
| 0.4 | 2026-12-02 | parametro `{pec_ricezione}`: «Domicilio digitale per ogni comunicazione relativa alla presente istanza: {pec_ricezione}», casella di ricezione separata dalla casella di invio (decisione di Fabio D-27; modelli `richiesta_generalizzato` v5 e `richiesta_semplice` v2; il messaggio PEC ha `Reply-To` uguale a quella casella); «Modalità» rimanda al domicilio indicato. Domanda per la revisione: validità e opponibilità di un domicilio diverso dalla PEC mittente ([analisi legale](analisi.md) § 7, domanda 8) |
| 0.3 | 2026-12-02 | blocco facoltativo «Ambito di applicazione» per le società che hanno emesso obbligazioni quotate: categoria dell'art. 2-bis, controllo, titoli (ISIN, emissione, mercato, scadenza, rimborso, fonte), URL dell'analisi, conclusione, richiesta di motivare l'eventuale esclusione titolo per titolo; inserito in automatico dal modello `richiesta_generalizzato` v4 (spec 18). Da sottoporre alla revisione legale |
| 0.2 | 2026-12-02 | modello generico e parametrico: blocchi di categoria definiti dalla campagna, clausola di ripiego per i motivi ostativi, accesso parziale; revisione legale separata |
| 0.1 | 2026-12-01 | prima bozza basata sul modulo tipo degli enti |
