# interpreta v003

Pacchetto di compito (05 LLM-R35): classifica la risposta di un ente in un `tipo` chiuso con citazioni letterali
e, per **ogni documento ricevuto**, dice che documento è, a quale voce della richiesta (tipo di documento e CIG)
corrisponde e se soddisfa la richiesta o il ripiego (schema `aco.interpretazione/2`, campo `documenti_ricevuti`).

- Dalla v003 (9/12/2026, #21): tipo `parere_garante` per la comunicazione del RPCT che ha chiesto il parere del
  Garante sul riesame (art. 5 c. 7): confermato da una persona, riporta la pratica a `riesame_inviato` e proroga il
  termine del riesame di 10 giorni (03 T22).
- Uso: motore `llm` (predefinito dal 7/12/2026, decisione di Fabio) o `regole+llm` (05 LLM-R36b), solo con
  `llm_attivo = true`. Con `llm` le regole deterministiche restano un segnale registrato (`segnale_regole`).
- Controlli del software dopo la chiamata (05 LLM-R20..R22, 20 ANR-R07): citazioni presenti alla lettera nel
  testo inviato; documento `Dn` esistente fra quelli del messaggio; CIG fra quelli della pratica; voce richiesta
  e voce di ripiego esistenti. Un errore azzera la confidenza e manda in revisione.
- Esempi: tutti sintetici (`"sintetico": true`), nessuna risposta reale.
- Limiti: misura sull'insieme di riferimento (05 § 6) da fare con le prime risposte reali; fino ad allora tutto ciò
  che non è ricevuta di protocollo o risposta automatica va in revisione umana.
