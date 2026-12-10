# Politica operativa delle risorse (vale per ogni AI e ogni sessione)

Regola madre: prima di eseguire un'attivita' scegli la risorsa piu' adatta per **costo, velocita' e sicurezza**. Il PC locale NON e' la scelta predefinita per il calcolo.

| Attivita' | Dove | Perche' |
|---|---|---|
| Calcolo pesante: embedding, modelli, clustering su migliaia di elementi, render, trascrizione, benchmark ripetuti | **Kaggle** (CPU/GPU gratuita, notebook privati) | il PC ha poca RAM e il disco C: quasi pieno: lavori lunghi lo hanno gia' mandato in crash |
| Dati voluminosi, archivi, cache, modelli | **Google Drive** (via `rclone`) | spazio ampio; mai file grandi su C: |
| Codice, test, documentazione, versioni | **GitHub**, repository privato; pubblico solo codice generico e test sintetici | niente dati personali, credenziali, profili browser, nomi |
| Piccole operazioni: leggere file, test unitari rapidi, modifiche al codice, lancio e controllo di job remoti | PC locale | costo trascurabile |
| Ricerca di informazioni | prima i dati locali gia' raccolti, poi API gia' autorizzate | non rifare cio' che esiste |

## Regole
1. **Inventario prima di lavorare:** controlla cosa esiste gia' (database, cache, embedding, script, dataset) e riusalo. Non rielaborare cio' che e' gia' calcolato.
2. **Soglia locale:** niente calcolo sul PC oltre pochi secondi o oltre ~500 MB di RAM. Oltre → Kaggle.
3. **Spazio:** controlla lo spazio libero su C: prima di scaricare o generare file. Sotto 5 GB liberi: nessun download di modelli o dati locali.
4. **Trasferimenti:** dopo ogni upload verifica integrita' (elenco file e dimensioni, o hash) **prima** di cancellare copie locali. Mai cancellare senza verifica.
5. **Spese:** nessuna API a pagamento senza autorizzazione esplicita. Inventario e lettura sono sempre gratuiti. Nuovi dati solo se i dati esistenti non bastano.
6. **Job lunghi:** prima proteggi standby, batteria e connessione; salva risultati intermedi su disco (checkpoint) in modo che un'interruzione non butti via il lavoro.
7. **Ragione scritta:** quando scegli una risorsa diversa dalla tabella, scrivi in una riga perche'.
8. **Segreti:** mai in chiaro nel repository ne' nei documenti. Usa variabili d'ambiente o il gestore credenziali.

## Kaggle in pratica
- CLI: Python 3.12 (`py -3.12 -m kaggle ...`), token fuori dal repository. Leggi le regole del progetto prima di toccare kernel o dataset.
- `datasets create/version -r skip`; **gli zip caricati vengono estratti da Kaggle** (leggi le cartelle, non lo zip).
- Imposta sempre un tempo massimo (`-t`), prova prima in piccolo. Un file elencato dal dataset non basta: controlla che il kernel lo legga.
- I dataset restano privati; non pubblicare titoli o annotazioni di lavoro.
