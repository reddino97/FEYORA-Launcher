# Changelog

Le modifiche rilevanti di FEYORA sono raccolte qui.

## [Non rilasciato]

### Aggiunto

- Linux: **configurazione iniziale** al primo avvio, tutta col controller: lingua, dimensione dei testi e volume, tastiera, data e ora, installazione dei negozi e accesso agli account. Una **guida** insegna i comandi facendoli provare su una Home in miniatura. Ogni passo si può saltare, si riprende da dove si era rimasti e si rifà da **Impostazioni → Sistema**.
- Linux: dentro FEYORA e nei giochi la **tastiera** usa la disposizione del sistema, o quella scelta nella configurazione iniziale. Prima era sempre quella americana.
- **Negozio**: **Instant Gaming** fra le offerte. FEYORA apre la ricerca sul suo sito: il prezzo si legge lì.
- **Gestione emulatori**: una copertina illustrata e uno sfondo per ogni console.
- **Libreria** ridisegnata: i giochi posseduti e non installati hanno una schermata intera, con sfondo e dettagli di quello scelto, ricerca (Y), ordinamento (X) e schede per store (LB/RB).
- Linux: i giochi **Steam** si scaricano **in sottofondo**, senza passare dalla finestra di Steam. Il disco si sceglie da solo; se ce n'è più di uno adatto, FEYORA chiede quale usare. Epic Games apre la propria finestra, perché l'installazione va confermata lì.
- Linux: i giochi **Xbox** e Game Pass si scaricano **dentro FEYORA**, con la percentuale sulla copertina. Lavora il motore di Nexus, senza aprirne la finestra; se Nexus è già aperto, o se cambia versione in modo incompatibile, si usa la sua finestra come prima.
- Linux: **Steam, Epic Games e Nexus si installano da FEYORA** se mancano, e FEYORA segnala i loro aggiornamenti, in **Impostazioni → Libreria**. Steam ed Epic arrivano dai pacchetti di Arch e CachyOS, con la password di amministratore; Nexus dalla sua pagina ufficiale, verificato con la sua impronta.
- **Acquista**, nel negozio, apre il gioco nello store ufficiale: accesso e pagamento avvengono sempre lì, e FEYORA non li vede. Finito l'acquisto, il gioco compare nella libreria.
- Linux: le **pagine dei prezzi** si aprono dentro FEYORA invece che nel browser e si usano col controller: la selezione passa da un elemento all'altro, LT/RT scorrono, X compra e B torna indietro. I cookie facoltativi vengono rifiutati.
- Linux: nella Home la **copertina si riempie** man mano che il gioco si scarica, con la percentuale. Da lì si apre il download, si riprende se è in pausa e si riprova se non è riuscito.
- Linux: **aggiornamenti dei giochi**. All'accensione FEYORA fa controllare a Steam, e a Epic Games con l'overlay acceso, se ci sono giochi da aggiornare, mostra quali e segue l'avanzamento sulla copertina. Si disattiva in **Impostazioni → Generale**.
- L'icona degli emulatori è un gamepad rétro.
- Linux: **Minecraft** da Prism Launcher. Le istanze si rilevano da sole e stanno in una scheda sola; se sono più di una FEYORA chiede quale avviare.
- Linux: le notifiche dei programmi compaiono sopra il gioco, con l'overlay acceso.
- Linux con GNOME: **Accendi in FEYORA**, in Impostazioni → Sistema, fa partire il computer direttamente in FEYORA, senza desktop e senza password, come SteamOS. **Torna al desktop** apre GNOME senza un nuovo accesso, **Riavvia in GNOME** vale una volta sola, e se FEYORA non parte si apre GNOME.
- Linux, modalità gioco: tasti multimediali della tastiera e richieste di password gestiti da FEYORA. **Riavvia con EAC** funziona anche da lì.
- Linux: dopo **Riavvia con EAC** FEYORA si riapre da sola all'accesso, in modalità gioco se era aperta così.
- Linux: **FEYORA Legacy**, un pacchetto separato per i computer su cui Gamescope non funziona. FEYORA e i giochi stanno sul desktop, con lo stesso overlay: pannello, contatore e limite FPS, finestre, catture, mouse gamepad e tastiera. L'overlay è disegnato dentro il fotogramma del gioco, come fa Steam, oppure in una finestra sopra al gioco dove non è possibile. Mancano solo le funzioni di Gamescope (VRR, HDR e filtri). Si crea con `build-flatpak.sh --legacy`.
- FEYORA Legacy: sessione **FEYORA** nella schermata di accesso, senza desktop. Mostra da sé richieste di password, notifiche e tasti multimediali, e apre GNOME se non riesce ad avviarsi.
- **Colore d'accento**: FEYORA, azzurro, verde, viola o arancio, con ogni tema, nell'overlay e in FEYORA Helper.
- Tema **FEYORA Beta**: prova una Home più leggera, con sfondo, titolo e **Avvia gioco** in primo piano. Musica, collegamenti e telemetria compaiono scendendo.
- **Opzioni** del gioco: Menu (Start), o il pulsante nella Home, apre un pannello con avvio, versione di Proton, opzioni di avvio, preferito, copertina, dettagli e Nascondi.
- **Copertina e sfondo**: **Cerca** prova un altro nome su Steam e SteamGridDB, e **Google Immagini** aiuta quando non si trova niente. Su Linux si apre dentro FEYORA, si usa col controller e rifiuta da sola i cookie facoltativi; su Windows usa il browser.
- Linux: **Impostazioni → Proton** scarica e aggiorna GE-Proton e Proton-CachyOS per Steam, passa i giochi alla versione più recente e rimuove quelle installate da FEYORA che nessun gioco usa. Ogni download è verificato con la sua impronta SHA-256.
- La libreria si aggiorna da sola quando un gioco viene installato o rimosso, con un avviso per quelli nuovi.
- Linux: **Opzioni di avvio** per i giochi Steam, Epic e Nexus: versione di Proton (Steam) e interruttori per i parametri più usati, tra cui «Non è una Steam Deck», GameMode, HDR e DirectX 11. Si salvano nel client del gioco e lasciano intatti quelli scritti a mano.
- Linux: nell'overlay, in **Prestazioni**, **Refresh variabile** (VRR) e **HDR**.
- Linux: pagina **Catture** con le immagini fatte dall'overlay, da guardare, cestinare o scaricare sul telefono con FEYORA Helper.
- **Giochi per gli emulatori** dal telefono con FEYORA Helper: FEYORA riconosce la console, li mette nella sua cartella e li mostra subito in libreria.
- Linux: **DuckStation e PCSX2 si configurano da soli**: controller, risoluzione adatta allo schermo, cartella dei giochi e procedura iniziale saltata. Le scelte già fatte nell'emulatore restano, e del file originale si conserva una copia. Il BIOS va sempre aggiunto dall'utente.
- **Gestione emulatori**: ogni scheda dice se è pronta o cosa manca (BIOS o cartella dei giochi), col pulsante per aggiungerlo.
- **Backup** con FEYORA Helper: impostazioni, preferiti, giochi nascosti, ore di gioco e chiavi di SteamGridDB e IsThereAnyDeal in un file, da ripristinare allo stesso modo.
- **Nascondi**, nelle opzioni di un gioco, lo toglie dalle schede senza disinstallarlo; si rivede in **Impostazioni → Libreria → Giochi nascosti**.
- Linux: avviso sopra il gioco quando la batteria del controller scende al 20% e al 10%.
- Linux: lo schermo resta acceso mentre un gioco è aperto; si disattiva in **Impostazioni → Generale**.
- **Tastiera virtuale** per il controller: compare quando c'è da scrivere, si chiude con B e si può disattivare. Ha maiuscole, simboli e lettere accentate. Su Linux, con l'overlay, funziona anche negli altri programmi insieme al **Mouse gamepad**.
- Linux: il **telecomando** di FEYORA Helper muove il puntatore, fa clic e scrive dentro FEYORA e nei giochi, con l'overlay acceso.
- Linux: se il firewall blocca il telefono, FEYORA Helper lo dice e, col permesso dell'utente, apre la sua porta alla sola rete di casa.
- **Libreria** senza collegare account: i giochi posseduti di Steam ed Epic si leggono dai client installati, con copertine e ore di gioco. Schede per store con LB/RB.
- Linux: libreria **Xbox** e Game Pass, attraverso Nexus e Xodus; scegliendo un gioco si apre Nexus per installarlo.
- Windows: i giochi installati con l'app Xbox compaiono nella Home.
- Linux: **Aggiungi app** mostra le applicazioni del menu del desktop, con icone e ricerca, invece del gestore dei file.
- Discord: a scelta, il profilo mostra il gioco avviato da FEYORA con titolo, copertina e tempo di gioco. Non serve collegare l'account; finché l'opzione è spenta FEYORA non invia nulla.
- Discord: si può aprire insieme a FEYORA, ridotto a icona.
- Linux: Discord si apre dentro FEYORA, sopra il gioco, con un solo tasto dalla Home, anche se era aperto sul desktop. Si usa col **Mouse gamepad**, che si accende da solo e ha gli stessi tasti di ogni altra finestra; la chiamata continua anche con Discord nascosto.
- Linux: nell'overlay la sezione **Connessione**: dice se sei collegato via cavo o in Wi-Fi, elenca le reti, chiede la password con una tastiera su schermo, accende o spegne il Wi-Fi e cambia il DNS. Se la connessione manca, un avviso compare sopra il gioco. Per il **Bluetooth** accende e spegne l'adattatore, cerca, abbina, collega e rimuove i dispositivi.
- Linux: nella sezione **Scaling** si accendono OptiScaler e NoExcuse-FG, gioco per gioco. Sono bloccati se il gioco ha una parte online o condivisa o contiene un anti-cheat, per non rischiare il ban; i filtri di Gamescope restano sempre disponibili.
- Linux: elenco degli amici online di Discord, in **Impostazioni → Libreria → Discord**. L'account si collega una volta sola; scegliendo un amico si apre il suo profilo in Discord.
- Linux: **modalità gioco**, come in SteamOS: FEYORA da sola sullo schermo, con Gamescope che comanda direttamente il monitor. Si apre dalle impostazioni, dall'overlay o dal menu dell'icona; **Torna al desktop**, nell'overlay, riporta al desktop lasciato aperto, senza password. Solo la prima volta serve la password di amministratore.
- Linux: nell'overlay la sezione **Finestre**, per passare fra tutte le finestre aperte dentro FEYORA (giochi, Steam, Discord, browser, installazioni) senza chiuderle né ridurle. **X** chiude quella scelta, **Y** due volte la chiude con la forza.
- Linux: **Mouse gamepad**, nella sezione Gioco dell'overlay, fa usare il controller come mouse nelle schermate che non lo supportano. Si ricorda programma per programma; **View** lo spegne.
- Linux: nell'overlay la sezione **Arresta** con spegni, riavvia, sospendi e, su CachyOS, il riavvio per i giochi con Easy Anti-Cheat, senza password dopo aver installato la modalità gioco.
- Supporto iniziale per build Linux e integrazione degli store nativi.
- Linux: nuovo overlay come finestra di Gamescope, sopra i giochi e il launcher, senza inserire codice nel gioco.
- Linux: Control Center con volume di sistema nel launcher, con il tasto Guida.
- Linux: l'overlay ha le sezioni Gioco, Audio, Musica, Prestazioni e Scaling: passaggio tra gioco e launcher, chiusura del gioco, cattura, uscita audio, controllo del lettore musicale, contatore e limite FPS, profilo energia e filtri di scaling ricordati per gioco.
- Animazioni in tutto il launcher: linguetta che scorre fra le categorie, testi del gioco, finestre con entrata e uscita, copertina che si allarga all'avvio del gioco. Rispettano **Riduci movimento**.
- Linux: overlay animato, con apertura, cambio di sezione, selezione, indicatori ed equalizzatore musicale.
- Linux: overlay con i colori dell'accento, i font e le icone del launcher, copertina del gioco (Steam) o del brano, tempo di gioco, orologio e batteria del controller quando disponibile.
- Linux: finestrelle per scegliere uscita audio e microfono, regolare il volume di ogni app e cambiare lettore musicale; pulsanti per aprire Spotify e silenziare il microfono.
- Linux: contatore FPS disegnato da FEYORA, essenziale o completo e in quattro posizioni; MangoHud non serve più.
- Linux: la sezione EMU installa, aggiorna e avvia gli emulatori con i pacchetti ufficiali per Linux, e riconosce quelli già presenti nel sistema.
- Linux: RetroArch viene installato con i core delle console più comuni e sceglie quello adatto al gioco.
- Emulatori: pulsante **Apri e configura** per la prima configurazione.
- Linux: se manca il BIOS di PlayStation 1 o 2, FEYORA lo dice prima di avviare il gioco.
- Linux: pacchetto Flatpak, che usa Steam, Gamescope ed emulatori del sistema e lo stesso profilo delle altre versioni.
- Linux: la scelta della cartella dei giochi mostra le cartelle dell'utente e i dischi collegati.
- Linux: i giochi di Xodus Nexus hanno copertina, sfondo, dimensione e ultimo avvio; si possono nascondere dalle impostazioni.
- Linux: il riquadro musicale della Home mostra e comanda il lettore in uso.
- Le tessere senza copertina mostrano il nome del gioco.
- Suoni nuovi, diversi per ogni gesto: spostamento, fine corsa, schede, conferma, interruttori, errori, avvio. Lo stile predefinito è FEYORA, con note basse e morbide e un filo di ambiente; dalle impostazioni si scelgono anche Console, Cinema, Arcade e Zen (quello precedente).
- Linux: l'overlay ha gli stessi suoni del launcher; si possono spegnere a parte.

### Modificato

- **FEYORA Helper** resta collegato: il QR si scansiona una volta sola, poi il telefono rientra da solo, anche se cambia l'indirizzo del PC. Si può aggiungere alla schermata Home, e si scollega dal telefono o da **Impostazioni → Libreria**. La finestra del QR non mostra più l'indirizzo locale.
- **Dettagli** mostra solo le informazioni del gioco: avvio, copertina, opzioni e Nascondi stanno nelle **Opzioni** (tasto Menu).
- **Riquadri della Home**: col controller ci si muove come li si vede. Sinistra e destra passano da un pulsante all'altro e ricominciano da capo, su e giù raggiungono **Apri Spotify**.
- **Gestione emulatori** ridisegnata come il negozio: la console scelta in grande, con quello che si può fare, e sotto le file di quelle da completare, pronte e da installare.
- **12 lingue ovunque**: anche overlay, FEYORA Helper e messaggi d'errore, prima solo in italiano o in inglese. L'overlay segue subito il cambio di lingua.
- Linux: dentro Gamescope le finestre dei programmi si aprono a schermo intero e nitide, invece che piccole e ingrandite.
- Linux: in modalità gioco l'overlay è sempre acceso, così da un programma bloccato si può sempre uscire.
- **Meno temi**: FEYORA, Nero e Bianco, più la Beta. FEYORA Flat, Xbox Mode e PS5 diventano FEYORA con l'accento corrispondente (FEYORA, verde, azzurro), anche ripristinando un backup. Obsidian ora si chiama Nero e Bianco totale è Bianco: conservano il loro azzurro finché non si sceglie un altro accento.
- **Un solo segno per dire dove sei**: un anello netto, uguale in ogni pagina, al posto dell'alone a due colori. Il colore d'accento indica solo ciò che è attivo o scelto.
- **I tasti stanno sempre in basso a destra**, solo quelli utili in quel momento; non sono più ripetuti dentro i pulsanti.
- Testi e pulsanti hanno un contrasto verificato in ogni combinazione di tema e accento.
- **Tasti come sulle console**: Menu apre le opzioni del gioco, View le impostazioni, X i dettagli, Y il preferito ovunque, B torna indietro fino ai giochi, LT/RT scorrono veloci. Nel negozio X cerca. La copertina si cambia dalle opzioni del gioco; L3 non serve più.
- **Negozio** ridisegnato: grande riquadro ad altezza fissa col gioco scelto e i prezzi a confronto, file orizzontali per preferiti, offerte, gratis e ultime uscite, comandi in basso e animazioni come nella Home. La pagina non si muove più quando il titolo è lungo.
- **Copertina e sfondo** ridisegnati a schermo intero: le immagini si provano dal vero scorrendo la fila, LB/RB passa dall'una all'altro, X inquadra e Y rimette la predefinita. Ci sono anche le schermate di Steam, e di ogni immagine si leggono provenienza e misure.
- Le voci dei menu, le offerte del negozio e le tessere dell'overlay compaiono insieme, non più una dopo l'altra.
- Linux: **Spotify** e gli altri lettori si aprono in sottofondo, dalla Home e dall'overlay: non coprono più FEYORA né il gioco. La finestra si raggiunge da **Finestre**, e se il lettore era già aperto, anche sul desktop, la musica non si interrompe.
- I tasti del controller sono icone disegnate, a colori, al posto dei caratteri speciali: nel launcher e nell'overlay, in stile Xbox o PlayStation. Anche LB/RB e L1/R1 seguono lo stile scelto.
- Linux: passando dal gioco a FEYORA e viceversa nessuna finestra viene più chiusa e riaperta: il cambio è immediato. Chiudendo una finestra si torna a quella usata prima.
- **FEYORA Helper** ridisegnato con l'aspetto del launcher: schede Telecomando, Account e File, touchpad con due dita, frecce, avanzamento degli invii. Dice quando non serve accedere agli store.
- Finestra Discord rifatta: dice se Discord è aperto, mostra come ti vedono gli amici ed è tradotta in tutte le lingue. Prima su Linux mostrava solo un errore. L'elenco degli amici compare nelle build che includono il Discord Social SDK.
- Flatpak: una sola icona, che apre FEYORA con l'overlay attuale quando Gamescope è installato.
- Fila dei giochi: scorrimento continuo anche tenendo premuta la direzione, senza più il rimbalzo della tessera scelta. La prima tessera parte allineata al titolo.
- Impostazioni ridisegnate in tutti i temi: voci raccolte in gruppi con un titolo, tema e formato delle tessere scelti da un'anteprima, comandi del controller sempre visibili in fondo.
- Le impostazioni mostrano solo ciò che ha effetto: niente intensità dello sfondo se lo sfondo è spento, niente voci per Windows su Linux.
- Un nuovo profilo parte con il tema FEYORA e le tessere verticali. Le scelte già salvate non cambiano.
- Linux: l'overlay è un vetro nero al 75% che sfoca il gioco in tempo reale, senza più prendere i colori della copertina.
- Migliorati navigazione e selezione dei giochi, ordinamento dei titoli emulati e aggiornamento dell'ultimo avvio.
- Aggiornati HUD e widget Xbox Game Bar, schermata iniziale, rete e flusso di onboarding.
- Migliorati packaging, installer e documentazione; aggiunta la dichiarazione delle tracce audio.
- Reso ripetibile lo sblocco della musica ambientale dopo un rifiuto iniziale del browser.
- **Avvio dei giochi**: l'immagine riempie lo schermo e titolo, stato e barra stanno in basso a destra, con un suono apposito nello stile FEYORA. Si può tornare alla Home in ogni momento e il gioco parte quasi un secondo prima.

### Corretto

- Linux: l'**installazione da Steam** non riusciva se Steam era stato chiuso male e ne restava un processo bloccato. Ora FEYORA lo riconosce, lo chiude e prosegue.
- Linux: il **limite FPS** dell'overlay proponeva valori che Gamescope non può rispettare (a 60 Hz 40 diventava 60). Ora mostra solo quelli adatti allo schermo e, se non va ricordato, finisce col gioco.
- **Libreria**: risalendo l'elenco col controller, la selezione saltava sui pulsanti in alto prima di arrivare alla prima riga.
- Home: dal pulsante delle catture le frecce muovevano i giochi invece di scorrere la barra in alto.
- Windows: FEYORA compilata dal codice non partiva, perché cercava un modulo che esiste solo su Linux.
- Alcuni testi della libreria erano illeggibili nelle lingue con accenti o con un altro alfabeto.
- Home: il titolo del gioco non ha più un riquadro scuro intorno.
- Linux: la **schermata di avvio** resta finché il gioco non disegna davvero, invece di sparire 30 secondi dopo la prima finestra. Steam, Epic, Nexus e gli altri launcher restano nascosti dietro; se una loro finestra aspetta una risposta, dopo dieci secondi un avviso dice di aprirla da Guida → Finestre. Senza overlay valgono ancora i 30 secondi.
- Linux: la **tastiera virtuale** scrive anche nei giochi Windows, per esempio nella chat di Rocket League. Prima molti ignoravano i suoi tasti.
- Linux: i suoni dell'overlay potevano restare muti per sempre, se il sistema ricordava per loro un volume a zero o se il server audio non rispondeva una volta.
- **Gestione emulatori**: il controller non perde più la selezione dopo un download, e il pulsante selezionato si riconosce sempre.
- Linux, Flatpak: il BIOS di DuckStation inviato dal telefono finiva in una cartella che l'emulatore non legge.
- Copertine, sfondi e logo iniziale nitidi: le immagini si scaricano nella versione più grande disponibile e si preparano alla misura esatta in cui compaiono. Gli sfondi larghi non vengono più rimpiccioliti e poi riallargati, e SteamGridDB non sostituisce un'immagine ufficiale con una più piccola.
- Linux: nella barra delle applicazioni FEYORA ha la sua icona.
- I giochi Epic installati hanno il loro titolo, copertina, ore, dimensione e ultimo avvio, invece del solo nome della cartella.
- Copertine dei giochi Steam più recenti, che hanno un indirizzo diverso dagli altri.
- Linux: il collegamento dell'account Epic non riusciva mai a salvare l'accesso.
- Linux: il puntatore del **Mouse gamepad** si vede sempre, con un cerchio quando fai clic. Prima Gamescope mostrava solo quello di un mouse vero.
- Linux: il contatore delle prestazioni mostra di nuovo FPS e grafico quando FEYORA è aperta sul desktop, non lampeggia più cambiando posizione o livello e non segna picchi dopo una pausa.
- Linux: dopo aver chiuso l'overlay i comandi tornano sempre al gioco. Prima il gioco e Steam potevano credere ancora premuti il tasto Guida o la levetta.
- Linux: l'overlay risponde anche quando Steam affianca al controller la sua copia virtuale, o quando il controller si ricollega.
- Linux: dentro Gamescope i collegamenti si aprono nel browser predefinito invece che in Steam.
- Tema FEYORA: la cornice della tessera scelta coincide con il bordo della copertina.
- Negozio: le immagini di Steam non perdono più il titolo ai lati; i suggerimenti dei tasti seguono la lingua.
- Linux: i giochi di Nexus vengono trovati anche se il launcher è stato spostato o reinstallato come pacchetto.
- Home su schermi bassi o con interfaccia ingrandita: tessere e riquadri restano tutti visibili, e i pulsanti cliccabili.
- Testi e pulsanti poco leggibili nel tema bianco e nella categoria attiva.
- "Recenti" non compare più da sola durante la schermata iniziale.
- Linux: il suono di accensione parte da solo, senza aspettare un clic.
- Linux: il contatore FPS non copre più il launcher.
- Negozio: di nuovo raggiungibili le offerte Xbox.
- Linux: il primo avvio non propone più l'estensione per Xbox Game Bar.
- Alcune voci delle impostazioni mostravano il nome interno al posto del testo e il volume iniziale appariva allo 0%.
- Linux: FEYORA resta dentro Gamescope invece di aprirsi sul desktop Wayland.
- Linux: Gamescope usa la risoluzione del monitor principale, anche con più monitor e avviando i giochi dal launcher.
- Linux: il launcher non reagisce più al controller mentre un gioco è in primo piano.
- Le tessere del negozio, della libreria e degli emulatori compaiono subito, senza cascata.
- Gli effetti di sfondo del launcher si fermano mentre un gioco è in primo piano.
- Linux: X e Y non sono più invertiti sui controller Xbox.
- Linux: l'overlay non compare più da solo all'avvio di un gioco dopo aver premuto Guida nel launcher.
- RPCS3: installata la versione più recente invece di una scelta a caso dall'elenco, e giochi avviati a schermo intero.
- I messaggi di errore degli emulatori citano la console giusta, non sempre PS1.
- FEYORA Helper indica il percorso corretto per i BIOS di RetroArch.
- Il tempo di gioco viene misurato, invece di aggiungere un'ora a ogni avvio.
- L'installazione dei giochi Epic usa l'azione URI `install`.

## [3.0.4] - 2026-12-09

### Aggiunto

- Widget FEYORA Control Center per Xbox Game Bar e HUD nativo con controlli rapidi durante il gioco.
- Controlli HUD per scaling Magpie, prestazioni, audio, finestre, acquisizioni e impostazioni dello schermo.
- Possibilità di ricordare un gioco dall’estensione Game Bar e attivare Magpie automaticamente quando viene riaperto.
- Integrazione Discord Social per consultare amici e presenza dal launcher.
- Indicatore di avanzamento per download e installazioni supportati.

### Modificato

- L’installazione di FEYORA Home per Xbox mode è stata rimossa dal flusso di build e installazione; resta disponibile il widget Game Bar.
- Il setup iniziale e le impostazioni installano e verificano il widget Game Bar senza dipendere da Xbox mode.
- Aggiornati packaging, installer e documentazione per i nuovi componenti.

