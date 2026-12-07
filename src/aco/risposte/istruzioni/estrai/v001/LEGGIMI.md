# estrai v001

Pacchetto di compito (05 LLM-R35, 20 ANR-R20): estrae da **un documento** i campi dichiarati da uno schema di
estrazione (`aco.schema-estrazione/1`, spec 20), con citazione letterale e confidenza per ogni valore
(output `aco.estrazione/1`). Le istruzioni sono generiche: domande e campi arrivano dallo schema della campagna.

- Controlli del software dopo la chiamata (20 ANR-R22): campo dichiarato nello schema; tipo, valori ammessi,
  unità e regole di validazione; citazione presente alla lettera nel testo del documento (obbligatoria se lo
  schema lo dice); CIG fra quelli della pratica. Un valore che non passa ha confidenza 0 e non si esporta come
  valido.
- Esempi sintetici (`"sintetico": true`).
- Misura: da fare con i primi documenti reali (precisione per campo sull'insieme di riferimento).
