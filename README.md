<div align="center">
  <img src="icon.png" alt="Logo FEYORA" width="180">
  <p><strong>Gaming. Should be easy</strong></p>
  <h1>FEYORA</h1>
  <p><strong>Un Vibe-coded Game Launcher per Linux e Windows.</strong></p>
  <p>I tuoi giochi, gli emulatori e le tue app in un'unica interfaccia pensata per il controller.</p>
  <a href="https://youtu.be/tjLE8nGv_2c"><img src="docs/video.jpg" alt="Guarda il video di presentazione di FEYORA su YouTube" width="640"></a>
  <p>▶ <a href="https://youtu.be/tjLE8nGv_2c"><strong>Guarda il video di presentazione</strong></a><br><em>Shot on CachyOS</em></p>
</div>

## Cos'è FEYORA?

FEYORA è un launcher che porta sul PC la semplicità di una console: apri la tua libreria, scegli cosa giocare e avvialo dal divano, con il controller in mano.

Riunisce giochi installati da Steam ed Epic Games, titoli emulati e applicazioni aggiunte manualmente. Puoi organizzare i preferiti, cambiare copertine e sfondi, consultare le offerte e controllare la musica senza passare continuamente da una finestra all'altra.

Si apre come un'app desktop, anche a schermo intero, senza schede o barra degli indirizzi del browser. Mouse e tastiera restano disponibili quando preferisci usarli.

## Da dove nasce l'idea

L'idea alla base di FEYORA è semplice: rendere più immediato giocare su PC. Tra librerie separate, emulatori e collegamenti sul desktop, scegliere un gioco può richiedere più passaggi del necessario. FEYORA vuole raccogliere questi punti di accesso in una schermata comoda da usare anche davanti alla TV.

L'esperienza prende ispirazione dalle dashboard delle console e dalle interfacce da salotto come Steam Big Picture. **Playnite** è una fonte di ispirazione per la libreria unificata e il flusso di collegamento degli account. Il design parte anche da proposte realizzate con **Google Stitch**, adattate durante lo sviluppo.

### Un Vibe-coded Game Launcher

FEYORA è un **Vibe-coded Game Launcher**: un progetto sviluppato con l'aiuto dell'intelligenza artificiale, attraverso idee, prototipi, modifiche al codice e miglioramenti nell'uso quotidiano.

È un progetto in evoluzione: interfaccia, navigazione e integrazioni vengono affinate nel tempo, con l'obiettivo di rendere l'esperienza sempre più semplice e piacevole.

## Le sezioni del launcher

| Sezione | Cosa trovi |
| --- | --- |
| **Giochi** | Giochi installati, avvio rapido e accesso alla libreria dei titoli posseduti. |
| **EMU** | Giochi emulati e gestione degli emulatori. |
| **Preferiti** | I titoli che vuoi tenere a portata di mano. |
| **App** | Programmi e collegamenti aggiunti al launcher. |
| **Negozio** | Giochi in evidenza, uscite, ricerca e confronto delle offerte disponibili. |

## Tutte le funzioni

### Giochi e libreria unificata

- Rilevamento dei giochi installati da **Steam ed Epic Games**, anche mentre FEYORA è aperta: un gioco installato o rimosso si aggiorna da solo. La scansione si può sempre ripetere.
- **Libreria** dei titoli posseduti ma non installati, divisa per store con LB/RB, con ricerca (Y) e ordinamento (X).
- **Download in sottofondo** (Linux, Steam): scegliendo un gioco FEYORA lo affida a Steam, che lo scarica senza mostrare la sua finestra. Il disco si sceglie da solo; se ce n'è più di uno adatto, FEYORA chiede quale usare. Se Steam è già aperto viene riavviato nascosto, mai mentre un suo gioco è in esecuzione. Epic Games apre la propria finestra, perché l'installazione va confermata lì. I giochi Xbox si scaricano dentro FEYORA, con il motore di Nexus; se Nexus è già aperto si usa la sua finestra. Su Windows si apre sempre il client.
- **Avanzamento nella Home** (Linux): la copertina si riempie con il download, con la percentuale.
- **Launcher** (Linux), in **Impostazioni → Libreria**: Steam, Epic Games e Nexus si installano da FEYORA se mancano, e FEYORA avvisa quando c'è un aggiornamento. Steam ed Epic richiedono Arch o CachyOS e la password di amministratore; Nexus arriva dalla sua pagina ufficiale.
- **Aggiornamenti** (Linux): all'accensione FEYORA avvia Steam nascosto, ed Epic Games se l'overlay è acceso, perché controllino i giochi installati; quelli da aggiornare sono segnati sulla copertina. A scaricare è sempre il client, e Steam può rimandare un aggiornamento di qualche ora: **Aggiorna ora**, nelle **Opzioni** del gioco, apre i suoi download. Si disattiva in **Impostazioni → Generale**. Emulatori e Proton si aggiornano dalle loro pagine.
- Con Steam ed Epic Games Launcher installati non serve collegare nessun account: FEYORA legge titoli, copertine e ore di gioco dai file che i client tengono sul PC, senza toccare le credenziali. Per nomi e immagini invia a Steam soltanto gli AppID. Il collegamento degli account resta disponibile per chi non ha il client.
- Su Linux la libreria **Xbox**, Game Pass compreso, arriva da [Nexus Launcher](https://github.com/domsvoboda/nexus-launcher) e dal suo motore [Xodus](https://github.com/xodus-gaming/xodus), con un comando di sola lettura. L'accesso Microsoft si fa in Nexus. Su un disco Btrfs FEYORA aggiunge `~/Games/Xbox` alle cartelle di Nexus, che altrimenti dopo un riavvio può dare per interrotti i giochi già scaricati.
- Su Windows vengono trovati i giochi installati con l'app Xbox.
- Su Linux **Minecraft** compare da solo se [Prism Launcher](https://prismlauncher.org), da pacchetto o Flatpak, ha almeno un'istanza. La scheda è una sola: con più istanze, **Avvia gioco** chiede quale aprire, partendo dall'ultima giocata. Se Prism Launcher è già aperto sul desktop va prima chiuso, altrimenti il gioco partirebbe lì.
- Aggiunta di altri programmi: su Linux si scelgono dal menu delle applicazioni del desktop, con le loro icone, oppure da un file; su Windows da un file `.exe`, `.lnk`, `.bat` o `.url`.
- Avvio dei giochi direttamente dalla loro scheda.
- Preferiti e ordinamento per giochi recenti, più giocati o aggiunti.
- Dettagli con tempo di gioco misurato dal launcher mentre il gioco è in esecuzione, ultimo avvio, percorso e dimensione su disco quando disponibili.
- Rimozione dalla libreria dei collegamenti aggiunti manualmente.
- **Nascondi**, nelle opzioni, toglie un gioco dalle schede senza disinstallarlo. Si rivede in **Impostazioni → Libreria → Giochi nascosti**.
- **Opzioni** di ogni gioco con il tasto **Menu**: avvio, versione di Proton, opzioni di avvio, preferito, copertina e sfondo, dettagli, Nascondi.
- **Proton** (Linux), in **Impostazioni → Proton**: scarica e aggiorna [GE-Proton](https://github.com/GloriousEggroll/proton-ge-custom) e [Proton-CachyOS](https://github.com/CachyOS/proton-cachyos) per Steam dalle pagine ufficiali, controllandone l'impronta. Da lì si passano i giochi alla versione più recente e si rimuovono quelle installate da FEYORA che nessun gioco usa. La versione per un singolo gioco si sceglie dalle sue **Opzioni**; Epic e Nexus la scelgono da soli e FEYORA la mostra soltanto.
- **Opzioni di avvio** (Linux), per i giochi Steam, Epic e Nexus: interruttori per i parametri più usati e, con Steam, la versione di Proton. Le scelte si salvano nel client del gioco, che deve essere chiuso: Steam lo chiude FEYORA quando si preme **Applica**, gli altri vanno chiusi a mano. I parametri scritti da te restano, e accanto al file modificato rimane una copia `.feyora-backup`.
- **Catture** (Linux), dall'icona in alto: le immagini fatte dall'overlay, da vedere a schermo intero, cestinare o scaricare con FEYORA Helper.

I client delle piattaforme continuano a gestire le proprie installazioni e gli eventuali accessi richiesti dai giochi.

### Emulatori

La sezione **Gestisci emulatori** raccoglie installazione, aggiornamento e configurazione dei percorsi. Puoi selezionare un eseguibile già presente, scegliere la cartella dei giochi e avviare i titoli dalla sezione EMU.

| Sistema | Emulatore integrato nella gestione |
| --- | --- |
| PlayStation 1 | DuckStation |
| PlayStation 2 | PCSX2 |
| PlayStation Portable | PPSSPP |
| Nintendo GameCube e Wii | Dolphin |
| PlayStation 3 | RPCS3 |
| Nintendo 3DS | Azahar |
| Nintendo Wii U | Cemu |
| Nintendo Switch | Eden |
| Altre console | RetroArch, con selezione del core |

Sono disponibili anche lo stato della configurazione, la scansione dei giochi e la possibilità di contrassegnare le voci DLC per escluderle dai titoli avviabili.

Ogni scheda dice se l'emulatore è **pronto** o cosa manca: il BIOS o la cartella dei giochi.

Su Linux **DuckStation e PCSX2 si configurano da soli** quando li installi o li apri da FEYORA: controller (anche collegato più tardi), risoluzione adatta allo schermo, cartella dei giochi e procedura iniziale saltata. **L3 + R3** apre il loro menu di pausa. FEYORA non cambia ciò che hai già scelto nell'emulatore e, prima della prima modifica, conserva il file originale accanto al nuovo, con il nome che finisce in `.prima-di-feyora`.

**Apri e configura** avvia l'emulatore senza gioco, per cambiarne le impostazioni o, negli altri, per la prima configurazione.

Su **Linux** (PC x86-64):

- FEYORA scarica gli AppImage ufficiali nella propria cartella dati, ne verifica il checksum quando il progetto lo pubblica e li aggiorna con **Aggiorna**. Non servono password.
- Dolphin per Linux è distribuito ufficialmente come Flatpak: FEYORA lo installa da Flathub solo per il tuo utente. Il primo download è grande perché comprende le librerie di KDE.
- Un emulatore già installato nel sistema (pacchetto o Flatpak) viene riconosciuto e usato; in quel caso si aggiorna dal gestore dei programmi.
- RetroArch arriva con i core per NES, SNES, Game Boy, Game Boy Advance, Nintendo 64, Nintendo DS, Virtual Boy, console Sega, PC Engine, Neo Geo Pocket, WonderSwan, Atari e arcade. Con **Automatico** il core dipende dal gioco, anche dentro uno `.zip`. I dischi (`.cue`, `.chd`, `.iso`, `.m3u`) vengono riconosciuti se la cartella ha il nome della console, per esempio `Saturn` o `Dreamcast`.
- I file inviati con FEYORA Helper finiscono dove l'emulatore li cerca: `~/.local/share/duckstation/bios`, `~/.config/PCSX2/bios`, `~/.local/share/Cemu` e la cartella `system` di RetroArch.

FEYORA non include giochi, BIOS o firmware. Alcuni emulatori richiedono file di sistema e passaggi di configurazione nella propria interfaccia; compatibilità e funzionamento dei singoli giochi dipendono dall'emulatore utilizzato.

### FEYORA Helper

FEYORA Helper è una pagina di supporto accessibile tramite **codice QR**, con telefono e PC sulla stessa rete locale. Aiuta a completare operazioni meno comode con il controller:

- **Telecomando**, da attivare esplicitamente: touchpad (un dito muove, un tocco fa clic, due dita scorrono o fanno clic destro), frecce e testo nell'applicazione attiva. Su Linux agisce dentro FEYORA e richiede l'overlay acceso.
- **Account**: mostra da dove arriva ogni libreria. Se Steam ed Epic sono installati e connessi sul PC non serve accedere; collegare l'account resta possibile.
- **Foto** (Linux): le ultime 60 catture, da scaricare sul telefono.
- **File**: invio dei propri giochi per gli emulatori, backup di FEYORA e file di sistema degli emulatori, con il loro stato.

I **giochi** finiscono nella cartella scelta per la loro console in **Gestisci emulatori**; se non c'è, FEYORA crea `~/ROM/<console>` e la aggiunge alla libreria. La console si riconosce dall'estensione e dal contenuto del file; quando non basta, per esempio con i `.chd`, la chiede il telefono. I file `.cue` vanno scelti insieme ai loro `.bin`. FEYORA non sovrascrive i giochi già presenti. Durante l'invio la pagina deve restare aperta, con lo schermo acceso.

Il **backup** contiene impostazioni, preferiti, giochi nascosti, app aggiunte, ore di gioco e le chiavi di SteamGridDB e IsThereAnyDeal; non gli accessi a Steam ed Epic né le immagini scelte dal PC. Il ripristino aggiunge senza cancellare ciò che c'è già. Il file contiene le chiavi in chiaro e viaggia sulla rete locale senza cifratura: usa una rete fidata e non condividerlo.

Si apre da **Impostazioni → Libreria → FEYORA Helper** o dalla sezione EMU.

Il QR si scansiona **una volta sola**: poi il telefono rientra da solo ogni volta che FEYORA è aperto, e se si chiude aspetta che torni. Con **Aggiungi alla schermata Home**, dal browser del telefono, FEYORA Helper ha la sua icona. Ogni telefono riceve una chiave propria, che non viaggia sulla rete; si toglie da **Scollega il telefono** sulla pagina, o per tutti da **Impostazioni → Libreria → Scollega i telefoni**. Con almeno un telefono collegato FEYORA resta in ascolto sulla rete di casa (porta 28470) finché è aperto. La pagina non è cifrata: usala su una rete fidata.

Su Linux il firewall può bloccare il telefono. FEYORA se ne accorge con `ufw` e `firewalld` e propone di aprire la porta TCP 28470 alla sola rete locale. A mano, con `ufw`: `sudo ufw allow from 192.168.1.0/24 to any port 28470 proto tcp`, adattando la rete. Per annullare, lo stesso comando con `ufw delete allow`.

### Copertine, sfondi e aspetto

- Pagina a schermo intero per **copertina e sfondo** di ogni gioco: ogni immagine si prova dal vero mentre si scorre la fila, con provenienza e misure. Quelle abbastanza grandi per lo schermo vengono prima, e un avviso segnala quelle che si vedrebbero sgranate.
- Immagini ufficiali e schermate da Steam, anche per i giochi di altri store (FEYORA vi cerca il titolo quando apri la pagina), dal PC o da un link.
- **X** regola l'inquadratura della copertina con la croce direzionale.
- **Cerca** ripete la ricerca su Steam e SteamGridDB con un altro nome, se quello del gioco è sbagliato; accanto alle misure compare il gioco trovato.
- Se non basta c'è **Google Immagini**: su Linux si apre dentro FEYORA e si usa col controller (**A** sceglie, **Y** cambia nome, **B** torna indietro). FEYORA cerca il nome solo quando la apri e rifiuta i cookie facoltativi; quelli necessari restano nella cartella dei dati, in `google`. Le immagini arrivano da siti di ogni tipo e possono essere protette da diritto d'autore. Su Windows si apre il browser e l'indirizzo dell'immagine si incolla in **Da un link**.
- Ripristino della grafica predefinita.
- Integrazione facoltativa con **SteamGridDB**, tramite una propria chiave API, per recuperare altre immagini.
- Tile orizzontali o verticali nelle sezioni principali; la libreria dei giochi da installare mantiene le copertine verticali.
- Sfondo che segue il gioco selezionato, con intensità regolabile.
- Temi: **FEYORA**, **Nero** (fondo spento, adatto agli schermi OLED), **Bianco** e **FEYORA Beta**, che prova una Home più leggera: sfondo, titolo e **Avvia gioco** in primo piano; musica, collegamenti e telemetria compaiono scendendo sotto la fila dei giochi.
- **Colore d'accento** per ogni tema: FEYORA, azzurro, verde, viola o arancio. Vale anche per l'overlay e per FEYORA Helper.
- Dimensione dell'interfaccia regolabile e opzione per ridurre le animazioni.

### Negozio

Il negozio permette di scoprire giochi e confrontare le offerte disponibili da **Steam, Epic Games e Xbox / Microsoft Store**.

- Gioco scelto in un grande riquadro con i prezzi a confronto e, sotto, file per preferiti, offerte, gratis e ultime uscite.
- Ricerca per titolo, anche con la tastiera virtuale.
- Confronto dei prezzi disponibili, sconti e indicazione dell'offerta più conveniente tra quelle recuperate.
- Preferiti del negozio e aggiornamento manuale dei risultati.
- **Pagina del negozio** (Linux) dentro FEYORA, da usare col controller. Su Windows si apre il browser.
- **Acquista** apre lo store ufficiale: accesso e pagamento avvengono solo lì, FEYORA non li gestisce e non li vede.
- **Instant Gaming** fra le offerte: FEYORA apre la ricerca sul suo sito, dove si legge il prezzo.
- Selezione del paese e dei negozi da includere.
- I prezzi arrivano direttamente da Steam, Epic Games e Microsoft, senza chiavi. **IsThereAnyDeal**, facoltativo e con chiave API, completa quelli che mancano.
- Strumento nelle impostazioni per controllare la connessione ai servizi.

Le offerte si aprono nel browser sul sito del venditore, dove puoi consultare i dettagli e completare l'acquisto. Prezzi e risultati dipendono dalla regione, dalla disponibilità dei servizi e dai dati restituiti: una fonte non raggiungibile può lasciare alcune offerte mancanti.

### Musica, widget e informazioni

- Musica di sottofondo ed effetti sonori dell'interfaccia, con controlli audio nelle impostazioni.
- Widget multimediale con informazioni sul brano e comandi di riproduzione tramite i controlli multimediali di Windows, compatibile con Spotify e altre app supportate.
- Collegamenti rapidi a Spotify, Discord e browser.
- Attività su Discord: a scelta, gli amici vedono il gioco avviato da FEYORA.
- Discord dentro FEYORA (Linux, con l'overlay): si apre sopra il gioco con un solo tasto e si usa col **Mouse gamepad**. Attività, apertura automatica e amici online si regolano in **Impostazioni → Libreria**.
- Telemetria del PC, inclusi utilizzo di CPU e memoria.
- Indicatori di rete e controller.
- Possibilità di mostrare o nascondere i widget.

### Impostazioni e lingue

Le impostazioni occupano una schermata dedicata e sono divise in **Generale, Aspetto, Controller e audio, Libreria, Proton (Linux), Negozio, HUD e Sistema**, ognuna con le voci raccolte in gruppi.

Puoi cambiare nickname e lingua, avvio con Windows, apertura a schermo intero, tema, colore d'accento, scala dell'interfaccia, widget, sorgenti della libreria, simboli dei pulsanti Xbox o PlayStation, vibrazione e intensità, audio e volume. Sono disponibili anche pulizia della cache, apertura della cartella dati e ripristino delle impostazioni.

L'interfaccia supporta **12 lingue**: italiano, inglese, spagnolo, francese, tedesco, portoghese brasiliano, russo, cinese semplificato, giapponese, coreano, turco e polacco. Al primo avvio viene scelta una lingua in base a quella del sistema, quando supportata.

## Usare FEYORA con il controller

La navigazione è pensata per il gamepad. Un anello mostra sempre dove sei; il colore d'accento segna ciò che è attivo o scelto. In basso a destra ci sono i tasti utili in quel momento, che possono cambiare nei menu e negli editor.

| Pulsante, con nomi Xbox | Azione principale |
| --- | --- |
| Croce direzionale / stick sinistro | Spostarsi tra gli elementi. |
| **A** | Confermare, aprire o avviare. |
| **B** | Tornare indietro o chiudere. |
| **X** | Aprire i dettagli del gioco; nel negozio, cercare. |
| **Y** | Aggiungere ai preferiti o togliere. |
| **LB / RB** | Cambiare sezione; nella pagina delle immagini passare tra copertina e sfondo. |
| **LT / RT** | Scorrere veloce tra i giochi. |
| **Start / Menu** | Aprire le opzioni del gioco selezionato. |
| **Select / View** | Aprire le impostazioni. |

Nella pagina di **copertina e sfondo**, **A** usa l'immagine scelta, **X** la inquadra e **Y** rimette quella predefinita.

Nel **negozio**, **A** entra nelle offerte di un gioco e conferma quella selezionata; **B** torna alle schede, **X** apre la ricerca e **Y** gestisce il preferito. I comandi sono sempre scritti in basso.

Puoi usare anche mouse e tastiera: frecce per muoverti, **Invio** per confermare, **Esc** per tornare indietro e **F11** per cambiare la modalità a schermo intero. Le finestre esterne dei client e degli emulatori seguono i propri comandi.

## Come iniziare

FEYORA è nato su Windows e oggi si sviluppa soprattutto su **Linux**. È un'alpha: qualcosa può non funzionare.

| Sistema | Come si ottiene | Stato |
| --- | --- | --- |
| **Linux** | Dal codice di questa pagina: [Flatpak](#installare-su-linux) o avvio diretto. | Versione più aggiornata, provata su CachyOS con GNOME e una scheda AMD. |
| **Windows** | Programma di installazione in [Releases](https://github.com/reddino97/FEYORA-Launcher/releases), o dal codice. | L'installer è del 15 dicembre 2026. Le novità successive sono nel codice, ma non sono ancora state provate su Windows. |

### Installare su Linux

Servono `git`, `flatpak` e, per l'overlay e la modalità gioco, Gamescope. Il primo passaggio scarica gli strumenti di compilazione ed è il più lungo.

```bash
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.flatpak.Builder org.gnome.Platform//50 org.gnome.Sdk//50
git clone https://github.com/reddino97/FEYORA-Launcher.git
cd FEYORA-Launcher
bash build-flatpak.sh
flatpak install --user dist/FEYORA.flatpak
```

**FEYORA** compare nel menu delle applicazioni. Se Gamescope non funziona sul tuo computer c'è [FEYORA Legacy](#feyora-legacy), ancora sperimentale.

### FEYORA su Linux

FEYORA usa WebKitGTK tramite pywebview. Rileva i giochi installati in Steam, nell'Epic Games Launcher per Linux e in Nexus Launcher, e li avvia tenendo nascoste, dove possibile, le finestre dei client. Con `./run-gamescope.sh` e nella modalità gioco i client restano dietro a FEYORA; se una loro finestra aspetta una risposta, un avviso dice di aprirla da **Guida → Finestre**.

Su Linux, avviando FEYORA con `./run-gamescope.sh`, l'overlay è una finestra che Gamescope compone sopra il gioco, come i menu di Steam Deck: non inserisce codice nel gioco e non dipende dalla sua API grafica. Abilita **FEYORA HUD** in **Impostazioni → HUD**, chiudi Steam prima di avviare FEYORA e premi Guida.

**Tastiera virtuale.** Quando con il controller entri in un campo da scrivere compare una tastiera: **A** scrive, **X** cancella, **Y** spazio, **LB/RB** spostano il cursore, **LT** maiuscole, **RT** simboli e accenti, **Start** conferma e **B** smette di scrivere. Funziona in FEYORA e, con l'overlay, negli altri programmi: col **Mouse gamepad** acceso basta fare clic su un testo, oppure premere **Menu** se non compare da sola. In un gioco, per esempio per la chat, tieni premuto **Guida** e premi **X**: il Mouse gamepad non serve. Si disattiva in **Impostazioni → Controller e audio**.

Nel pannello LB/RB cambiano sezione, la croce direzionale o la levetta scelgono, A conferma e B chiude. I colori seguono l'accento scelto nel launcher:

- **Gioco**: riprendi, passa dal gioco a FEYORA e viceversa, cattura (in `FEYORA` dentro la cartella Immagini), chiudi il gioco con doppia conferma. **Mouse gamepad** trasforma il controller in mouse per le schermate che non lo supportano: levetta sinistra per il puntatore, destra per scorrere, A clic, X clic destro, Y Invio, B Esc. Vale solo per il programma in cui lo accendi; View lo spegne.
- **Finestre**: tutte le finestre aperte dentro FEYORA (giochi, Steam, Discord, browser, installazioni), con icona e anteprima. A passa a quella scelta senza chiudere le altre, X la chiude normalmente, Y due volte la chiude con la forza.
- **Connessione**: dice se sei collegato via cavo (con la velocità) o in Wi-Fi e quale DNS usi. **Reti Wi-Fi** elenca quelle visibili e chiede la password con una tastiera su schermo; **DNS** passa fra automatico, Cloudflare, Google, Quad9 e AdGuard. Se la connessione manca compare un avviso sopra il gioco: premendo Guida si apre questa sezione. Usa NetworkManager (`nmcli`); le reti aziendali vanno configurate dal desktop. Nella stessa sezione c'è il **Bluetooth**: si accende e si spegne, e **Dispositivi** elenca quelli abbinati, con la batteria se la comunicano, e quelli vicini in abbinamento. **A** collega o scollega, **X** due volte rimuove. Usa BlueZ; per cercare dispositivi nuovi serve `bluetoothctl` (pacchetto `bluez-utils` su Arch). I dispositivi che chiedono un codice vanno abbinati dal desktop.
- **Audio**: volume, muto e microfono. **Cambia uscita** apre l'elenco di uscite e microfoni collegati, **Volume app** regola ogni applicazione che sta suonando (`wpctl` e `pw-dump`).
- **Suoni**: gli stessi del launcher, anche sopra il gioco. Stile e volume si scelgono in **Controller e audio**; **Suoni dell'overlay**, in **HUD**, li spegne solo lì.
- **Musica**: copertina, avanzamento e comandi del lettore attivo (MPRIS). **Apri Spotify** lo apre in sottofondo, senza coprire FEYORA o il gioco: la sua finestra si raggiunge da **Finestre** e si usa col **Mouse gamepad**; se era già aperto, anche sul desktop, resta com'è. **Cambia lettore** passa a un altro lettore aperto o ne apre uno installato, sempre in sottofondo, e la scelta viene ricordata. Le copertine online, come quelle di Spotify, vengono scaricate dall'indirizzo indicato dal lettore.
- **Prestazioni**: CPU, GPU, RAM e VRAM, contatore FPS sempre visibile (essenziale o completo, in uno dei quattro angoli), limite FPS, profilo energia (`powerprofilesctl`), **Refresh variabile** e **HDR**. Questi ultimi due richiedono uno schermo che li preveda; dentro il desktop vanno accesi anche nelle impostazioni degli schermi, e per l'HDR serve pure la voce nelle **Opzioni di avvio** del gioco. I dati della GPU sono disponibili con le schede AMD e, in FEYORA Legacy, NVIDIA. Il contatore non richiede MangoHud.
- **Scaling**: filtri Lineare, FSR, NIS e Pixel di Gamescope con nitidezza. Hanno effetto solo se il gioco usa una risoluzione più bassa dello schermo. **Ricorda** li riapplica, insieme al limite FPS, quando il gioco viene riaperto.
- **OptiScaler e NoExcuse** (in Scaling): mod che si inseriscono nel gioco, solo per giocare da soli. FEYORA le blocca se Steam segnala multigiocatore, cooperativa o schermo condiviso, se la cartella contiene un anti-cheat o se non riesce a verificarlo. Valgono dal prossimo avvio, si tolgono dallo stesso tasto e **Menu mod** apre il loro pannello nel gioco. [OptiScaler](https://github.com/optiscaler/OptiScaler) richiede Proton-CachyOS o GE-Proton, che lo scaricano da soli. [NoExcuse-FG](https://github.com/versodv/NoExcuse-FG) è sperimentale su Linux: richiede una Radeon RX 7000 o 9000 e un gioco con la generazione di fotogrammi FSR 3.1. FEYORA non lo include: scarica dal suo autore la versione ufficiale e ne controlla l'impronta; il file originale del gioco resta accanto, col nome `.old`.
- **Batteria del controller**: un avviso compare sopra il gioco al 20% e al 10%, se il controller comunica la carica.
- **Arresta**: spegni, riavvia e sospendi. Spegnimento e riavvii chiedono una seconda pressione. Su CachyOS, dopo `sudo eac-setup`, compare **Riavvia con EAC**: riavvia una sola volta nella voce di avvio per [Easy Anti-Cheat](https://wiki.cachyos.org/configuration/easy_anti_cheat/), richiesta da giochi come Fortnite, e dopo l'accesso FEYORA si riapre da sola. Chiede la password dell'amministratore finché non si installa la modalità gioco.

**Finestre a schermo intero.** Dentro Gamescope le finestre dei programmi si aprono a schermo intero, disegnate alla risoluzione dello schermo invece che ingrandite. Restano com'erano i giochi con una finestra a misura fissa: conservano la risoluzione scelta, che serve ai filtri di **Scaling**.

**Notifiche.** Le notifiche dei programmi compaiono anche sopra il gioco, con l'overlay acceso. Rispettano **Non disturbare** di GNOME.

**Modalità gioco.** FEYORA può prendere tutto lo schermo senza desktop intorno, come SteamOS. Si apre da **Impostazioni → Sistema → Modalità gioco**, dalla sezione **Arresta** dell'overlay o con il tasto destro sull'icona. Il desktop resta aperto su un altro schermo virtuale: **Torna al desktop**, nella sezione **Arresta**, o la chiusura di FEYORA ci riportano com'era, senza password. Prima del passaggio FEYORA chiude lo Steam del desktop, che altrimenti riceverebbe i giochi.

**Accendere il computer in FEYORA.** Con GNOME e GDM, **Impostazioni → Sistema → Accendi in FEYORA** fa partire il computer direttamente in Gamescope e FEYORA, senza desktop e senza password, come SteamOS. Si attiva dal desktop e chiede la password di amministratore una volta.

- **Torna al desktop**, o la chiusura di FEYORA, apre GNOME nello stesso accesso, senza password. Da lì **Modalità gioco** riporta a FEYORA lasciando GNOME aperto.
- **Riavvia in GNOME**, nella sezione **Arresta** dell'overlay, o **Prossima accensione in GNOME**, nelle impostazioni, valgono una volta sola.
- Se FEYORA non parte due volte di seguito si apre GNOME. I dettagli sono in `~/.local/share/FEYORA/gamemode.log`.
- L'accesso è automatico: chi accende il computer entra nell'account. La password dell'utente non cambia, ma il portachiavi resta chiuso finché un programma non la chiede.

`linux_session/console-setup.sh` aggiunge la sessione **FEYORA** (`/usr/share/wayland-sessions/feyora-gamescope.desktop`), i suoi script in `/usr/local/lib/feyora-gamemode` e la scelta dei portali, poi attiva l'accesso automatico di GDM. Spegnendo l'opzione torna tutto com'era; se FEYORA non c'è più: `sudo sh /usr/local/lib/feyora-gamemode/setup.sh remove`.

In modalità gioco l'overlay è sempre acceso e fa la parte del desktop: gestisce i tasti multimediali della tastiera (volume, muto, microfono, brani) e mostra le richieste di password, da scrivere con la tastiera o col controller. Con il Flatpak valgono solo per i comandi di FEYORA, come **Riavvia con EAC**: se la password la chiede un altro programma, la finestra resta sul desktop. Accendendo il computer in FEYORA il desktop non c'è, e le mostra tutte FEYORA. Se un programma si blocca, Guida apre comunque l'overlay: da **Finestre** lo si chiude con la forza, da **Arresta** si torna al desktop.

Servono Gamescope, systemd e polkit. La prima volta FEYORA chiede la password di amministratore ed esegue `linux_session/setup.sh`, che installa due file: il servizio `/etc/systemd/system/feyora-gamemode@.service` e la regola `/etc/polkit-1/rules.d/49-feyora-gamemode.rules`, con cui ogni utente avvia e ferma soltanto la propria sessione e riavvia per Easy Anti-Cheat senza password. Si tolgono con `sudo sh linux_session/setup.sh remove`. Se qualcosa non va, i dettagli sono in `~/.local/share/FEYORA/gamemode.log`; `Ctrl+Alt+F2` torna comunque al desktop.

Senza `run-gamescope.sh` si usa ancora il renderer precedente, che disegna nel processo di gioco con il layer Vulkan e l'hook GLX. Compila il renderer con `bash build-gamescope-vulkan-layer.sh` (servono un compilatore C++, header Vulkan e header GLX), abilita **FEYORA HUD** in **Impostazioni → HUD** e lascia FEYORA in esecuzione. Con l'HUD abilitato, FEYORA avvia il gioco tramite Gamescope e inietta il renderer nel processo lanciato, senza opzioni di avvio per ciascun titolo e senza usare l'overlay Steam. Se Steam o un altro launcher è già aperto fuori da Gamescope, potrebbe ricevere la richiesta tramite IPC e avviare il gioco senza l'ambiente FEYORA: il launcher mostrerà un avviso perché l'overlay non è garantito. Con `./run-gamescope.sh` questo renderer è disattivato; per usarlo al posto della finestra overlay imposta `FEYORA_ENABLE_VULKAN_HUD_LAYER=1`. Wayland non consente a una finestra FEYORA normale di sovrapporsi globalmente a processi arbitrari.

Per una prova fullscreen in Gamescope dalla sessione desktop corrente, esegui `PYTHON=/percorso/venv/bin/python ./run-gamescope.sh`; il comando non modifica la sessione di login. La navigazione del launcher in Gamescope usa input Linux nativo (D-pad, A/B/X/Y, LB/RB, Start/Select), senza dipendere dal supporto Gamepad API di WebKitGTK. Guida mostra/nasconde il pannello, il D-pad naviga e A attiva i controlli audio o riprende il gioco. Il pannello funziona anche sopra FEYORA. Il layer richiede accesso leggibile al controller in `/dev/input`; il controller viene acquisito dall'HUD solo dopo la conferma del disegno. I controlli audio richiedono `wpctl`. Su CachyOS/Arch gli header si installano con `sudo pacman -S vulkan-headers libglvnd`. Game Bar, widget WinRT e bridge nativi di Windows non fanno parte della build Linux.

Sia lo script Gamescope sia l'avvio dei giochi con l'HUD attivo rilevano con `xrandr` la risoluzione del monitor principale (o del primo collegato) e la usano come risoluzione interna, evitando il default Gamescope di 1280×720. Se `xrandr` non è disponibile o non riesce a leggere la modalità, Gamescope usa il proprio default.

**Flatpak.** `bash build-flatpak.sh` crea `dist/FEYORA.flatpak`; servono `flatpak-builder` (o `org.flatpak.Builder`) e `org.gnome.Sdk//50` da Flathub. Si installa con `flatpak install --user dist/FEYORA.flatpak` e aggiunge **FEYORA** al menu: si apre dentro Gamescope, con l'overlay, oppure in una finestra se Gamescope non è installato. Per aprirlo in finestra anche con Gamescope: `flatpak run org.feyora.Launcher --window`. Steam, Gamescope, emulatori e comandi audio restano quelli del sistema: per questo il pacchetto può accedere ai file dell'utente ed eseguire programmi fuori dalla sandbox, che quindi non isola FEYORA. Impostazioni ed emulatori stanno in `~/.local/share/FEYORA`, come nella versione AppImage.

### FEYORA Legacy

Per i computer su cui Gamescope non funziona, per esempio con schede NVIDIA vecchie. È lo stesso FEYORA in un altro pacchetto: `bash build-flatpak.sh --legacy` crea `dist/FEYORA-Legacy.flatpak`, che si installa con `flatpak install --user dist/FEYORA-Legacy.flatpak` e può stare accanto all'altro, con le stesse impostazioni. Dal codice sorgente si avvia con `./run-legacy.sh`. FEYORA e i giochi stanno sul desktop e l'overlay viene disegnato dentro il fotogramma del gioco, come fa Steam: un layer Vulkan per i giochi Vulkan e Proton, un gancio OpenGL per i giochi OpenGL avviati da FEYORA. Dove non può entrare (gli altri programmi, i giochi OpenGL avviati da Steam, l'HDR) l'overlay è una finestra che il desktop tiene sopra a tutto, e il passaggio è automatico. È provato su GNOME con Wayland e una scheda AMD, non ancora con schede NVIDIA né con giochi protetti da anti-cheat.

Il layer è registrato in `~/.local/share/vulkan/implicit_layer.d` solo mentre FEYORA è aperto. Se un gioco dà problemi, `DISABLE_FEYORA_FRAME=1 %command%` nelle sue opzioni di avvio di Steam toglie il layer da quel gioco; `FEYORA_FRAME=0` nell'ambiente di FEYORA usa sempre la finestra.

Rispetto alla versione con Gamescope:

- manca ciò che faceva Gamescope: VRR e HDR dall'overlay, filtri di Scaling e sfocatura dietro il pannello;
- il limite FPS funziona solo nei giochi in cui l'overlay è dentro il fotogramma;
- negli altri il contatore FPS conta gli aggiornamenti della finestra (estensione X11 Damage). I dati delle schede NVIDIA arrivano da `nvidia-smi`;
- l'overlay riconosce le finestre X11, come quelle di Steam e Proton. FEYORA avvia tutto in X11; un programma aperto altrove come finestra Wayland non compare in **Finestre** e non si può catturare;
- il gioco è ciò che apre FEYORA o Steam: gli altri programmi del desktop non vengono mai chiusi da **Chiudi gioco**;
- **Mouse gamepad**, tastiera su schermo e telecomando usano `/dev/uinput`, accessibile con le regole di Steam per i controller (pacchetto `steam-devices`). Senza, GNOME può chiedere un permesso.

*Sessione FEYORA.* Al posto della modalità gioco, **Impostazioni → Sistema → Modalità gioco** aggiunge la voce **FEYORA** alla schermata di accesso (la prima volta serve la password di amministratore). Esci da GNOME, sceglila dall'ingranaggio e si apre solo FEYORA, con Mutter e senza il resto di GNOME. In questa sessione FEYORA si occupa anche di:

- richieste della password di amministratore, da scrivere con la tastiera o col controller;
- notifiche dei programmi, mostrate come avvisi dell'overlay;
- tasti volume, muto, microfono e musica della tastiera;
- finestre per scegliere un file, in cui il mouse gamepad si accende da solo.

**Torna al desktop** apre GNOME senza un nuovo accesso. Se FEYORA non si avvia due volte di seguito, oppure non compare entro due minuti, si apre GNOME; vale anche se hai dovuto spegnere il computer. I dettagli sono in `~/.local/share/FEYORA/gamemode.log`. Per aprirla all'accensione attiva l'accesso automatico in GNOME (**Impostazioni → Sistema → Utenti**) dopo averla provata a mano: viene riaperta l'ultima sessione usata. Si toglie con `sudo sh /usr/local/lib/feyora/setup.sh remove`.

Per creare la cartella Linux PyInstaller esegui `PYTHON=/percorso/venv/bin/python bash build-linux.sh`. Per creare `dist/FEYORA-x86_64.AppImage`, installa `appimagetool`, un compilatore C++ e gli header Vulkan, poi avvia `PYTHON=/percorso/venv/bin/python APPIMAGETOOL=/percorso/appimagetool bash build-appimage.sh`. La build usa directory separate da `dist/FEYORA` per non sovrascrivere il pacchetto Windows e include il wrapper Gamescope e il layer Vulkan. Per aprire FEYORA in Gamescope usa `FEYORA_RUN_GAMESCOPE=1 ./dist/FEYORA-x86_64.AppImage`; l'overlay si attiva da **FEYORA HUD** in **Impostazioni → HUD**. Sul sistema di destinazione deve essere disponibile WebKit2GTK; per la modalità Gamescope serve anche Gamescope.

### Primo avvio

Su Linux apri **FEYORA** dal menu delle applicazioni. Su Windows installa il programma scaricato da [Releases](https://github.com/reddino97/FEYORA-Launcher/releases) e aprilo dal collegamento creato; se hai la cartella già compilata, avvia `FEYORA.exe`.

Su Linux si apre la **configurazione iniziale**: lingua, testi e volume, tastiera, data e ora, negozi, una guida ai comandi da provare col controller e l'accesso agli account. **View** la salta; si rifà da **Impostazioni → Sistema → Configurazione iniziale**. Per il resto:

1. Avvia il launcher e lascia completare la scansione dei giochi installati.
2. Apri **Impostazioni → Libreria** per scegliere le piattaforme e collegare gli account.
3. Aggiungi eventuali giochi e app mancanti con il riquadro **Aggiungi**.
4. Per i giochi emulati, apri **EMU → Gestisci emulatori** e imposta emulatore e cartella dei giochi.
5. Seleziona un titolo e avvialo. Puoi personalizzarne la grafica dall'editor.

### Avvio dal codice sorgente

Su Windows occorrono Python con `pip` e WebView2 Runtime. Dalla cartella del progetto, installa le dipendenze:

```powershell
pip install -r requirements.txt
```

Poi avvia [run.bat](run.bat). Su Linux servono Python, GTK 3 e WebKit2GTK installati dal sistema; per compilare l'HUD Gamescope servono anche un compilatore C++ e gli header Vulkan. Installa le dipendenze Python e avvia `python3 main.py`. Per le build Linux usa `bash build-linux.sh` oppure `bash build-appimage.sh`. Le dipendenze WinRT vengono installate solo su Windows.

## Dati e connessione

Le preferenze e le immagini personalizzate vengono conservate sul PC:

| Modalità | Cartella dati |
| --- | --- |
| Avvio dal sorgente | `data` nella cartella del progetto. |
| Linux, Flatpak o AppImage | `~/.local/share/FEYORA/data` |
| Windows, versione installata | `%APPDATA%\FEYORA\data` |

Puoi aprire il percorso effettivamente utilizzato da **Impostazioni → Sistema**. Il backup si fa con FEYORA Helper; per una copia completa, comprese le immagini, chiudi FEYORA e copia la cartella dati. La variabile d'ambiente `FEYORA_DATA_DIR` permette di scegliere un percorso alternativo.

Font, icone e risorse dell'interfaccia sono locali. Ricerca delle immagini, collegamento degli account, negozio e download degli emulatori richiedono una connessione; l'avvio dei giochi già presenti dipende anche dai requisiti dei rispettivi client e titoli.

Le chiavi SteamGridDB e IsThereAnyDeal sono facoltative: servono ad abilitare le rispettive integrazioni.

## Per chi vuole modificare il progetto

FEYORA usa **Python, FastAPI e pywebview** per l'app desktop e il backend, con un'interfaccia **HTML, CSS e JavaScript**. Il frontend servito dall'app si trova in [static](static/).

### Ricompilare lo stile Tailwind

Con Node.js e npm disponibili:

```powershell
npm i tailwindcss@3.4.17
npx tailwindcss -c tailwind.config.js -i input.css -o static/app.css --minify
```

### Creare l'app per Windows

Esegui [build.bat](build.bat): lo script prepara le dipendenze e genera l'app in `dist\FEYORA\FEYORA.exe`.

Se è disponibile **Inno Setup 6**, viene creato anche l'installer in `installer_output`. Il bootstrapper WebView2 può essere incluso collocandolo in `redist\MicrosoftEdgeWebview2Setup.exe` prima della compilazione.

Per la lista amici Discord opzionale, consultare [DISCORD_SOCIAL_SDK.md](DISCORD_SOCIAL_SDK.md). Il pacchetto ufficiale non è richiesto per compilare FEYORA e deve restare fuori dal repository. La build (anche `./build-flatpak.sh`) include automaticamente l'integrazione quando trova l'SDK locale; `FEYORA_DISCORD_SOCIAL_ENABLED=0` la esclude esplicitamente. Il pulsante **Collega account** nella finestra Discord avvia l'autorizzazione dell'account. Gli avvisi e i riferimenti alle licenze sono in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Ringraziamenti

FEYORA si appoggia al lavoro dei progetti e dei servizi che integra: gli emulatori, le librerie software, le piattaforme di gioco e i servizi di immagini e offerte. Un ringraziamento particolare a **Playnite** per l'ispirazione alla libreria unificata e al collegamento degli account, e a [**Magpie**](https://github.com/Blinue/Magpie) e ai suoi autori per il progetto open source di upscaling che FEYORA integra come applicazione esterna opzionale.

Nomi e marchi citati appartengono ai rispettivi proprietari.
