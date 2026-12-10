# Handoff GPT: generalizzare la ricerca video

## Obiettivo

Proporre la modifica minima per riutilizzare la pipeline su dashcam, raffreddatori, caricabatterie o una categoria nuova. Il caso fototerapia serve come prova di regressione. Una nuova categoria deve poter partire da una cartella vuota con un profilo ed esempi verificati, senza dipendere da file di una ricerca precedente.

## Cosa esiste

- video_census.py: query ripetibili, UTF-8/NFC, checkpoint, deduplica ID, cache, catalogo. Oggi legge due percorsi storici della fototerapia da Path.home(); query e segnali predefiniti sono di categoria.
- youtube_data.py: client riusabile con cache, budget giornaliero e lettura credenziale Windows o ambiente.
- video_channel_discovery.py: esplorazione playlist con cursori; oggi prefiltra titoli con termini della fototerapia.
- video_provenance.py: collega ID a query, pagina e canale/web.
- video_triage.py: filtri titolo/descrizione, revisioni, segnali commerciali, route e formati. Oggi tassonomia e file di revisione appartengono alla fototerapia.
- video_group_titles.py: raggruppa titoli ambigui. I gruppi sono una coda di lavoro e richiedono convalida prima della propagazione delle etichette.
- video_comment_triage.py: commenti pubblici su un insieme limitato; i segnali sono indizi.
- video_ingest_batch.py e video_compare_labels.py: import di opinioni e confronto con riferimenti. Il formato delle etichette oggi e specifico.

## Risultati e lezioni

- Fototerapia: 2869 ID. Ricerca per query, espansione web e playlist. 5 candidati nuovi da 134 titoli di tre canali; 300 titoli aggiuntivi non hanno prodotto altri candidati con lo stesso filtro.
- Sul campione stratificato da 24, 20 temi risolti da titolo e 4 da descrizione. Su un altro campione di 20 classificazioni bianche provvisorie, 3 erano temi diversi.
- Raggruppamento per frasi: 420 titoli candidati su 1650 dubbi, poi 70 classificati fuori tema dopo lettura di tutti i titoli nei gruppi omogenei.
- 50 lotti GPT: 1589 opinioni, nessun ID mancante, estraneo o duplicato. Coda integrata: 1474 temi proposti sui casi ancora ambigui, 106 irrisolti. Opinioni GPT restano separate dal riferimento umano. Audit su 20 scarti GPT: nessun evidente test di lampada da scrivania nel campione.
- La presenza di modello, strumento, distanza, condizioni e valore distingue una prova da una specifica. Affiliazione o campione fornito sono metadati di provenienza. Video, Shorts, traduzioni e articoli derivati dalla stessa misura condividono un gruppo di fonte. I lumen totali e i lux alla distanza d'uso sono metriche diverse.
- Capitoli, fotogrammi e sottotitoli esistenti possono risolvere un dubbio senza ASR. Commenti come indizi. ASR breve e circoscritto solo se il dubbio puo cambiare la scelta.

## Cosa chiedere a GPT

1. Individua contratti riusabili e dipendenze specifiche del caso. Proponi un profilo dati leggero: intento, query per lingua, modelli, tassonomia, evidenze richieste e revisione.
2. Mantieni distinti tema, pertinenza per acquisto, tipo di prova e affidabilita della fonte. Prevedi astensione e rinvio al segmento decisivo.
3. Proponi un avvio unico su cartella vuota, ripresa idempotente, import di lotti e confronto per gruppi di fonte. Mantieni compatibili i file esistenti.
4. Verifica prima su un campione annotato di una categoria diversa e, separatamente, sul caso fototerapia. Proponi metriche di classificazione, tasso di astensione e minuti/chiamate per evidenza utile. Distingui etichette umane, inferenze e opinioni esterne.
5. Dai una patch minima e un test di accettazione: avvio senza cartelle storiche, zero duplicati alla ripresa, fonti derivate separate dalle repliche indipendenti, test indipendente dai dati usati per affinare il filtro.

Nessun dato sensibile o credenziale serve in questo passaggio. Per valutare video senza vedere le risposte usa il pacchetto cieco separato.
