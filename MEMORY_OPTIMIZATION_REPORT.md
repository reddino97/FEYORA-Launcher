# Feyora — Report intervento memoria e caching

## Esito e limiti delle misure

Ho eseguito una seconda rilevazione sull’istanza FEYORA avviata dall’utente. Il contenuto statico servito dall’istanza include gli aggiornamenti descritti in questo report. La baseline e la rilevazione attuale hanno entrambi 8 processi e sono state raccolte sullo stesso PC, ma sono fotografie di sessioni diverse e non un test controllato A/B; i delta quindi non dimostrano che le modifiche abbiano causato una variazione.

Baseline raccolta dall’albero processi dell’app installata:

| Misura | Baseline osservata |
| --- | ---: |
| Processi Feyora + WebView2 | 8 |
| Working set totale | 829,2 MiB |
| Memoria privata totale | 791,8 MiB |
| Processo figlio più pesante | WebView2 GPU, circa 366 MiB privati e 185,5 MiB di working set |
| FEYORA.exe | circa 106,8 MiB privati e 157 MiB di working set |

Rilevazione della sessione attuale, con FEYORA apparentemente inattivo:

| Misura | Valore attuale |
| --- | ---: |
| Processi Feyora + WebView2 | 8 |
| Working set totale | 816,7 MiB, oscillazione 816,5–817,5 MiB in 25 secondi |
| Memoria privata impegnata totale | 1.145,1 MiB, oscillazione 1.143,7–1.152,3 MiB |
| CPU dei processi nell’intervallo | media 4,76% del totale dei processori logici, in 25 secondi |
| WebView2 GPU (PID 2180) | 749,4 MiB privati impegnati e circa 201 MiB di working set |
| Cache persistente Feyora | 6,2 MiB, 132 file indicizzati: Covers 3,16 MiB, Backgrounds 2,14 MiB, Store 0,73 MiB |

Rispetto alla fotografia iniziale, il working set è circa 12,5 MiB più basso, mentre la memoria privata impegnata è circa 353 MiB più alta. Il working set è rimasto stabile durante i 25 secondi osservati; la CPU media non è abbastanza bassa da descrivere la sessione come completamente idle. Il processo GPU e il dato di memoria privata richiedono un profilo più lungo e un controllo della versione/attività WebView prima di attribuire la differenza.

La fotografia non conferma gli 1,3 GB indicati come consumo inattivo: il dato osservato in quella sessione era inferiore. È una singola rilevazione, non un profilo nel tempo e non una misura della nuova build.

## Analisi del codice

- Il client WebView2 era il contributore principale osservato nella baseline; il processo GPU era il più grande.
- La home costruiva una card per ogni gioco anche quando quasi tutte erano fuori schermo. Le immagini avevano caricamento lazy, ma venivano comunque creati tutti i nodi.
- Store, libreria Epic/Steam e artwork SteamGridDB avevano cache separate. L’anteprima Spotify conservava byte immagine in una cache globale.
- I widget effettuavano polling frequente anche quando non visibili; il controllo Epic interrogava lo stato fuori dal relativo flusso. Il gamepad interrogava a 60 Hz anche con la finestra non attiva.
- Le copertine personali risiedono nei dati dell’utente. Sono originali scelti dall’utente e non devono essere cancellati come cache.
- Non è emerso un timer illimitato per la sessione QR Steam: è un timer circoscritto alla configurazione. Il timer dell’orologio dell’interfaccia resta intenzionalmente attivo a bassa frequenza.

## Modifiche

- Aggiunto [cache_manager.py](./cache_manager.py): cache L1 LRU pesata in byte, priorità, scadenze e API pin/unpin; cache L2 con SQLite e file separati, hash delle chiavi, deduplicazione per contenuto, checksum, riparazione dell’indice corrotto, scrittura atomica, limiti configurabili e pulizia di scaduti/orfani.
- Percorso predefinito L2: `%LOCALAPPDATA%\\FEYORA\\Cache`. Limiti iniziali: RAM 48 MiB, disco 768 MiB; modificabili con `FEYORA_RAM_CACHE_MB`, `FEYORA_DISK_CACHE_MB` e `FEYORA_CACHE_DIR`.
- Richieste simultanee per la stessa risorsa condividono il caricamento; massimo sei caricamenti cache concorrenti. Le immagini hanno un limite separato di due decodifiche simultanee.
- Centralizzate le cache dei risultati Store, libreria posseduta Steam/Epic e metadati artwork SteamGridDB. I vecchi metadati artwork vengono migrati e rimossi dal JSON delle impostazioni; le credenziali, i salvataggi e gli originali personalizzati non entrano nella cache ricostruibile.
- Aggiunte rotte immagine che caricano in modo asincrono, ridimensionano e codificano WebP per cover, sfondi, miniature e Store. Le immagini personali sono trasformate in cache partendo dagli originali conservati nei dati utente. Dopo la segnalazione di scatti nella home, la rotaia conserva tutti i contenitori delle card e carica le immagini tramite IntersectionObserver, con una schermata di margine per lato. Le immagini lontane vengono rilasciate dopo 30 secondi, salvo nuova visibilità o selezione. La navigazione non ricostruisce più la rotaia e usa un solo scroll animato; il passaggio del mouse non sposta la lista. Questa correzione ha superato i controlli sintattici e la diagnostica editor; la fluidità deve essere verificata nella nuova build.
- Polling di media e telemetria sospeso o rallentato quando widget e schermate sono inattivi; polling Epic solo durante la schermata di collegamento. I processi gamepad passano a un controllo più lento quando la finestra è in background. All’avvio di un gioco il budget L1 si riduce; al ritorno in primo piano viene ripristinato.
- Aggiunta pressione memoria con soglie 85%/75% e controllo ogni 30 secondi, e modalità gioco. La pagina impostazioni ora può mostrare processi, RAM privata, working set, memoria impegnata, cache, hit/miss, I/O, CPU e processi figli. La diagnostica dettagliata può essere disabilitata con `FEYORA_DIAGNOSTICS=0`.

## Verifiche svolte

- `unittest tests.test_cache_manager tests.test_core`: **61 test superati** in 0,743 secondi. Coprono LRU pesata, TTL, persistenza, deduplicazione concorrente, errori condivisi, recupero indice/file corrotti, ridimensionamento WebP, blocco di host immagine privati e test già esistenti del progetto.
- `py_compile` dei moduli Python modificati: superato.
- `node --check` per `static/app.js`, `static/gamepad.js` e `static/i18n.js`: superato.
- Generazione traduzioni: 318 chiavi in 12 lingue.
- La suite non misura il consumo RAM della WebView né prova sessioni prolungate, avvii di giochi o tutte le navigazioni con controller.
- La pagina aperta tramite browser esterno ha caricato gli asset aggiornati, ma le API locali hanno risposto `401` perché il browser non possiede il cookie della finestra nativa. Non ho aggirato questa protezione; di conseguenza non ho letto da quella pagina i contatori L1/L2 della diagnostica integrata.

## Criticità residue e prossimi passi

- Serve una prova controllata con la stessa versione, dati, schermate e stato WebView per spiegare l’aumento della memoria privata impegnata e misurare avvio freddo/caldo, navigazione rapida, Store, cambi schermata e ciclo avvio/chiusura gioco. La stabilità del working set è stata osservata solo per 25 secondi, non in una sessione prolungata.
- La L1 conserva oggetti Python ricostruibili, non bitmap WebView: la memoria grafica della WebView è gestita dal browser. La home virtualizza il contenuto grafico, mantenendo i contenitori DOM per conservare la geometria dello scroll. Il numero di contenitori cresce quindi con la libreria; altre liste e griglie non sono state tutte sostituite da un virtual scroller.
- L’API pin/unpin è disponibile ma non è ancora collegata a tutte le schermate; immagini visibili sono invece protette dal fatto che il browser ne gestisce l’uso e le card fuori finestra vengono smontate. Va valutata l’integrazione pin/unpin per le cache di metadati usate da una schermata attiva.
- Il tetto SSD considera i file e i payload indicizzati; overhead SQLite/WAL e filesystem non è conteggiato nel budget. Le scritture SQLite sono immediate, non raggruppate in batch.
- La diagnostica include snapshot e contatori cache, ma non una serie storica di CPU idle o tempi individuali di ogni immagine. L’endpoint enumera i processi figli solo quando richiesto.
- Nessuna dichiarazione di miglioramento percentuale è supportata dalle misure attualmente raccolte.
