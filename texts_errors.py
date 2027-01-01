"""Messaggi d'errore del server nelle altre lingue: li legge translations.py.

ITALIAN: testo nel codice | inglese. {nome} vale per qualsiasi testo; piu' messaggi tecnici possono
portare alla stessa frase, perche' per chi gioca dicono la stessa cosa.
TABLE: inglese | es | fr | de | pt-BR | ru | zh | ja | ko | tr | pl
"""
ITALIAN = """
Installazione Nexus non valida o non più disponibile.|This game is no longer installed.
Nexus Launcher non trovato: reinstallalo o aprilo una volta.|Nexus Launcher was not found: install it or open it once.
Nexus Launcher non trovato.|Nexus Launcher was not found: install it or open it once.
Nexus Launcher non trovato o gioco non valido.|Nexus Launcher was not found: install it or open it once.
Gamescope non è installato o non è nel PATH.|Gamescope is not installed.
Renderer Gamescope FEYORA non trovato. Ricompila il layer o verifica FEYORA_GAMESCOPE_LAYER_DIR.|The FEYORA overlay for Gamescope was not found.
URL immagine non valida|This image cannot be used.
Nome immagine non valido|This image cannot be used.
Immagine non trovata|This image cannot be used.
Immagine troppo grande|The image is too large.
Impossibile caricare questa immagine|This image cannot be used.
Impossibile elaborare questa immagine|This image cannot be used.
Immagine corrotta o non decodificabile|This image cannot be used.
La sorgente non restituisce un'immagine supportata|This image cannot be used.
Host immagine non pubblico|This image cannot be used.
Host immagine non raggiungibile|The image site does not answer.
Troppi reindirizzamenti immagine|This image cannot be used.
Reindirizzamento immagine non valido|This image cannot be used.
Comando audio non riuscito.|The system volume cannot be changed.
Volume di sistema non leggibile.|The system volume cannot be changed.
Controlli audio non disponibili: serve wpctl.|Audio controls need wpctl.
HUD non disponibile in questa sessione|The HUD is not available in this session.
Piattaforma emulata non supportata.|This console is not supported.
Emulatore non disponibile per questa piattaforma.|No emulator is available for this console.
Questo emulatore non risulta installato.|This emulator is not installed.
Installa prima l’emulatore per {name}.|Install the emulator for {name} first.
Seleziona prima la cartella dei giochi {name}.|Choose the {name} games folder first.
RetroArch non trovato in {name}.|RetroArch was not found in {name}.
Il gioco selezionato non appartiene alla cartella {name} configurata.|This game is not in the {name} folder.
Scegli un core RetroArch installato e compatibile.|Choose an installed, compatible RetroArch core.
Core RetroArch non disponibile.|Choose an installed, compatible RetroArch core.
Formato {name} non supportato.|This {name} format is not supported.
Manca il BIOS {name}, che FEYORA non può fornire: invialo con FEYORA Helper o copialo in {folder}.|The {name} BIOS is missing and FEYORA cannot provide it: send it with FEYORA Helper or copy it to {folder}.
Avvio del gioco non riuscito: {reason}|The game could not be started: {reason}
Apertura dell’emulatore non riuscita: {reason}|The emulator could not be opened: {reason}
Seleziona una cartella giochi.|Choose a games folder.
La cartella selezionata non è valida.|This folder cannot be used.
La cartella non esiste o non è accessibile.|This folder cannot be used.
Impossibile leggere la cartella: {reason}|The folder could not be read: {reason}
Impossibile leggere la cartella giochi: {reason}|The folder could not be read: {reason}
Titolo o stato DLC non valido.|This title could not be updated.
Il titolo non è presente nelle cartelle degli emulatori.|This title could not be updated.
Download {name} non riuscito: {reason}|{name} could not be downloaded: {reason}
Installazione {name} non riuscita: {reason}|{name} could not be installed: {reason}
Installazione di {name} incompleta.|{name} could not be installed.
Installazione {name} incompleta.|{name} could not be installed.
Aggiornamento {name} non riuscito: {reason}|{name} could not be updated: {reason}
Download non configurato per questo emulatore.|The official package was not found.
Non trovo il pacchetto Linux ufficiale di {name}.|The official package was not found.
Non trovo un pacchetto Windows x64 verificabile per {name}.|The official package was not found.
Non trovo il pacchetto Windows x64 ufficiale di Dolphin.|The official package was not found.
Non trovo il pacchetto Linux stabile nella pagina ufficiale di Eden.|The official package was not found.
Non trovo il pacchetto Windows x64 stabile nella pagina ufficiale di Eden.|The official package was not found.
Il pacchetto Windows x64 non è presente nell'ultima release ufficiale.|The official package was not found.
Versione ufficiale di RetroArch non valida.|The official package was not found.
GitHub non ha fornito un checksum SHA-256 per {name}.|The download failed its checks: nothing was installed.
GitHub non ha fornito un checksum SHA-256 verificabile per DuckStation.|The download failed its checks: nothing was installed.
L'indirizzo del pacchetto DuckStation non è attendibile.|The download failed its checks: nothing was installed.
La fonte del download non è tra quelle ufficiali consentite.|The download failed its checks: nothing was installed.
Il download è stato reindirizzato a una fonte non consentita.|The download failed its checks: nothing was installed.
Il checksum del pacchetto emulatore non corrisponde: download annullato.|The download failed its checks: nothing was installed.
Il checksum del pacchetto DuckStation non corrisponde: download scartato.|The download failed its checks: nothing was installed.
Il file scaricato non è un AppImage valido: download annullato.|The download failed its checks: nothing was installed.
Il pacchetto emulatore supera il limite di download consentito.|The download failed its checks: nothing was installed.
Il pacchetto DuckStation supera il limite di sicurezza.|The download failed its checks: nothing was installed.
Il file supera il limite di download consentito.|The download failed its checks: nothing was installed.
Archivio emulatore non valido ({reason}).|The download failed its checks: nothing was installed.
Archivio DuckStation non valido ({reason}).|The download failed its checks: nothing was installed.
Archivio DuckStation troppo grande.|The download failed its checks: nothing was installed.
Archivio emulatore troppo grande una volta estratto.|The download failed its checks: nothing was installed.
Formato archivio emulatore non supportato.|The download failed its checks: nothing was installed.
Il pacchetto ufficiale non contiene {name}.|The download failed its checks: nothing was installed.
L'archivio ufficiale non contiene l'eseguibile Windows di DuckStation.|The download failed its checks: nothing was installed.
Installazione DuckStation incompleta.|The download failed its checks: nothing was installed.
La cartella {name} esiste già ma l'eseguibile non è stato trovato.|The {name} folder already exists, but the program is not there.
Gli emulatori per Linux sono disponibili solo per PC a 64 bit x86.|The emulators are available only for 64-bit x86 PCs.
{name} è gestito dal sistema: aggiornalo dal gestore dei programmi.|{name} is managed by the system: update it from your software manager.
Non è stato possibile scaricare i core di RetroArch.|The RetroArch cores could not be downloaded.
{name} per Linux è distribuito come Flatpak, ma Flatpak non è installato. Installa il pacchetto «flatpak» e riprova.|{name} for Linux comes as a Flatpak, but Flatpak is not installed. Install the “flatpak” package and try again.
Flatpak non ha risposto in tempo: riprova più tardi.|Flatpak did not answer in time: try again later.
Operazione già presente o troppi download recenti.|This operation is already running.
Installa Steam e fai l'accesso, oppure collega l'account con FEYORA Helper.|Install Steam and sign in, or connect the account with FEYORA Helper.
Steam non ha restituito la libreria. Verifica la chiave, lo SteamID e la privacy del profilo.|Steam did not return the library. Check the key, the SteamID and the profile privacy.
Il catalogo di Steam non risponde. Riprova tra poco.|Steam does not answer. Try again shortly.
Il gioco non risulta posseduto da questo account Steam.|This game is not in the connected library.
Il gioco non risulta nella libreria Epic collegata.|This game is not in the connected library.
AppID Steam non valido.|This game is not in the connected library.
ID gioco Epic non valido.|This game is not in the connected library.
Steam non risulta installato su questo PC.|Steam is not installed on this PC.
Epic Games Launcher non risulta installato su questo PC.|Epic Games Launcher is not installed on this PC.
Impossibile aprire l'installazione Steam: {reason}|The launcher could not be opened: {reason}
Impossibile aprire Epic Games Launcher: {reason}|The launcher could not be opened: {reason}
Impossibile aprire il download: {reason}|The launcher could not be opened: {reason}
Il catalogo Microsoft non risponde. Riprova tra poco.|The Microsoft catalogue does not answer. Try again shortly.
La libreria Xbox non risponde. Riprova tra poco.|The Microsoft catalogue does not answer. Try again shortly.
Epic non ha restituito la libreria. Riprova tra poco.|Epic does not answer. Try again shortly.
Non riesco a verificare la libreria Epic. Riprova.|Epic does not answer. Try again shortly.
Apri Nexus una volta e fai l'accesso con l'account Microsoft.|Open Nexus once and sign in with your Microsoft account.
Nexus deve rinnovare l'accesso Microsoft: aprilo un momento, poi riprova.|Nexus must renew the Microsoft sign-in: open it for a moment, then try again.
Collega prima il tuo account Epic da FEYORA.|Connect your Epic account in FEYORA first.
Epic non ha restituito un codice di accesso valido.|Epic did not accept the code. Try again from FEYORA.
La richiesta di accesso Epic è scaduta. Riprova da FEYORA.|Epic did not accept the code. Try again from FEYORA.
Epic ha restituito una risposta incompleta.|Epic did not accept the code. Try again from FEYORA.
Accesso Epic non riuscito. Controlla la connessione e riprova.|Epic did not accept the code. Try again from FEYORA.
Codice di ritorno Epic mancante o troppo lungo.|Epic did not accept the code. Try again from FEYORA.
Codice di ritorno Epic non valido.|Epic did not accept the code. Try again from FEYORA.
Sessione Helper scaduta.|The session has expired: scan the new QR code in FEYORA.
Sessione Helper scaduta. Genera un nuovo QR da FEYORA.|The session has expired: scan the new QR code in FEYORA.
La sessione QR è scaduta. Riprova da FEYORA.|The session has expired: scan the new QR code in FEYORA.
Sessione scaduta|The session has expired: scan the new QR code in FEYORA.
Tipo di file non supportato.|This file cannot be used.
Nome o formato del file non valido.|This file cannot be used.
Percorso di destinazione non valido.|This file cannot be used.
Dimensione del file non valida.|This file cannot be used.
Il file selezionato è vuoto.|The file is empty.
Il file è vuoto.|The file is empty.
Il file supera il limite consentito.|The file is too large.
Il file è troppo grande.|The file is too large.
Richiesta troppo grande.|The file is too large.
Accendi l’overlay di FEYORA per usare il telecomando.|Turn on the FEYORA overlay to use the remote control.
Attiva prima il telecomando nella pagina FEYORA Helper.|Turn on the remote control first.
Telecomando temporaneamente limitato. Riprova tra poco.|That did not work. Try again.
Impossibile inviare l’input al PC.|That did not work. Try again.
Testo remoto non valido o troppo lungo.|The text is too long.
Questo file non è adatto a quella console.|This file does not belong to that console.
C’è già un altro file di nome “{name}”.|A different file named “{name}” is already there.
Sul PC non c’è abbastanza spazio libero.|There is not enough free space on the PC.
La cartella dei giochi non è disponibile: {folder}|The games folder is not available: {folder}
Rinomina il file: contiene caratteri non ammessi.|Rename the file: some characters are not allowed.
Il PC non è riuscito a salvare il file. Controlla il disco e riprova.|The PC could not save the file. Check the disk and try again.
C’è già.|It is already there.
Il file non è arrivato intero. Riprova.|The file did not arrive whole. Try again.
Completa prima l'accesso Steam dal QR.|Sign in to Steam first.
Risposta di accesso Steam non valida. Riprova.|Steam did not confirm the sign-in. Try again.
Questa risposta di accesso è già stata usata.|Steam did not confirm the sign-in. Try again.
Steam non ha confermato l’accesso. Riprova.|Steam did not confirm the sign-in. Try again.
Troppi tentativi. Avvia una nuova configurazione Steam.|Too many attempts: start again from FEYORA.
La chiave deve contenere 32 caratteri esadecimali.|The key must have 32 characters, digits and letters from A to F.
Verifica non riuscita. Controlla chiave e privacy dei giochi Steam.|Check failed. Check the key and your Steam game privacy.
Nessun indirizzo IPv4 locale disponibile. Collega il PC alla stessa rete del telefono.|Connect the PC to the same network as the phone.
Non posso aprire una porta temporanea sulla rete locale: {reason}|FEYORA Helper did not start. Check the network permissions and try again.
FEYORA Helper non è partito. Controlla le autorizzazioni di rete e riprova.|FEYORA Helper did not start. Check the network permissions and try again.
Cattura non spostata nel cestino|The capture was not moved to the trash.
Ricerca non valida|This search is not valid.
Browser non disponibile|The browser could not be opened.
Applicazione non trovata|This app was not found.
File non trovato|This file was not found.
Selettore file non disponibile|The file picker is not available.
Chiave API SteamGridDB non valida|The SteamGridDB key is not valid.
SteamGridDB non raggiungibile|SteamGridDB does not answer.
Risposta non valida da SteamGridDB|SteamGridDB does not answer.
Impossibile contattare SteamGridDB (sei online?)|SteamGridDB does not answer.
Questo backup viene da un FEYORA più recente: aggiornalo e riprova.|This backup comes from a newer FEYORA: update it and try again.
Questo file non è un backup di FEYORA.|This file is not a FEYORA backup.
SteamID non valido: inserisci l'ID numerico a 64 bit.|The SteamID must be the 17-digit number.
Inserisci prima il tuo SteamID a 64 bit e salva il campo.|Enter your SteamID first and save it.
La chiave Web API Steam deve contenere 32 caratteri esadecimali.|The key must have 32 characters, digits and letters from A to F.
Chiave non valida o servizio non raggiungibile: {reason}|The key is not valid, or the service does not answer.
Failed to launch game: {reason}|The game could not be started: {reason}
No valid executable or launch URI found|This game cannot be started: its program was not found.
emulatore non trovato|This emulator is not installed.
Steam game details are not visible|Steam did not return the library. Check the key, the SteamID and the profile privacy.
Modalità HUD non valida|That did not work. Try again.
Azione audio non valida.|That did not work. Try again.
Operazione non ancora disponibile|That did not work. Try again.
Input remoto non valido.|That did not work. Try again.
Tipo di input remoto non consentito.|That did not work. Try again.
Formato del modulo non valido.|That did not work. Try again.
Modulo troppo grande.|That did not work. Try again.
Sessione QR scaduta o non valida.|The session has expired: scan the new QR code in FEYORA.
Accesso consentito solo dalla rete locale.|Connect the PC to the same network as the phone.
File dialog error: {reason}|The file picker is not available.
Non è disponibile una nuova release FEYORA completa.|The official package was not found.
Download o verifica dell'aggiornamento non riusciti: {reason}|FEYORA could not be updated: {reason}
Impossibile avviare l'installazione: {reason}|FEYORA could not be updated: {reason}
Verifica dell'installer non riuscita: il file non corrisponde alla release.|The download failed its checks: nothing was installed.
Il download non proviene dai server ufficiali di GitHub.|The download failed its checks: nothing was installed.
La dimensione dell'installer non corrisponde alla release.|The download failed its checks: nothing was installed.
il checksum non corrisponde|the file does not match the official one
assente dall'indice ufficiale|not in the official list
Flatpak: errore {name}|Flatpak: error {name}
Estrai prima lo ZIP: questo emulatore non lo legge.|Extract the ZIP first: this emulator cannot read it.
Non è un gioco per gli emulatori di FEYORA.|This is not a game for FEYORA’s emulators.
"""
TABLE = """
This game is no longer installed.|Este juego ya no está instalado.|Ce jeu n'est plus installé.|Dieses Spiel ist nicht mehr installiert.|Este jogo não está mais instalado.|Эта игра больше не установлена.|此游戏已不再安装。|このゲームはもうインストールされていません。|이 게임은 더 이상 설치되어 있지 않습니다.|Bu oyun artık yüklü değil.|Ta gra nie jest już zainstalowana.
Nexus Launcher was not found: install it or open it once.|No se encuentra Nexus Launcher: instálalo o ábrelo una vez.|Nexus Launcher introuvable : installez-le ou ouvrez-le une fois.|Nexus Launcher nicht gefunden: installieren oder einmal öffnen.|Nexus Launcher não encontrado: instale-o ou abra-o uma vez.|Nexus Launcher не найден: установите или откройте его один раз.|未找到 Nexus Launcher：请安装或打开一次。|Nexus Launcher が見つかりません。インストールするか一度開いてください。|Nexus Launcher를 찾을 수 없습니다. 설치하거나 한 번 여세요.|Nexus Launcher bulunamadı: yükle veya bir kez aç.|Nie znaleziono Nexus Launchera: zainstaluj go lub otwórz raz.
Gamescope is not installed.|Gamescope no está instalado.|Gamescope n'est pas installé.|Gamescope ist nicht installiert.|O Gamescope não está instalado.|Gamescope не установлен.|未安装 Gamescope。|Gamescope がインストールされていません。|Gamescope가 설치되어 있지 않습니다.|Gamescope yüklü değil.|Gamescope nie jest zainstalowany.
The FEYORA overlay for Gamescope was not found.|No se encuentra el overlay de FEYORA para Gamescope.|L'overlay FEYORA pour Gamescope est introuvable.|Das FEYORA-Overlay für Gamescope wurde nicht gefunden.|O overlay do FEYORA para o Gamescope não foi encontrado.|Оверлей FEYORA для Gamescope не найден.|未找到 Gamescope 的 FEYORA 叠加层。|Gamescope 用の FEYORA オーバーレイが見つかりません。|Gamescope용 FEYORA 오버레이를 찾을 수 없습니다.|Gamescope için FEYORA yer paylaşımı bulunamadı.|Nie znaleziono nakładki FEYORA dla Gamescope.
This image cannot be used.|Esta imagen no se puede usar.|Cette image est inutilisable.|Dieses Bild kann nicht verwendet werden.|Esta imagem não pode ser usada.|Это изображение нельзя использовать.|无法使用此图片。|この画像は使えません。|이 이미지는 사용할 수 없습니다.|Bu görsel kullanılamıyor.|Nie można użyć tego obrazu.
The image is too large.|La imagen es demasiado grande.|L'image est trop volumineuse.|Das Bild ist zu groß.|A imagem é grande demais.|Изображение слишком большое.|图片太大。|画像が大きすぎます。|이미지가 너무 큽니다.|Görsel çok büyük.|Obraz jest za duży.
The image site does not answer.|El sitio de la imagen no responde.|Le site de l'image ne répond pas.|Die Bildseite antwortet nicht.|O site da imagem não responde.|Сайт изображения не отвечает.|图片网站无响应。|画像のサイトが応答しません。|이미지 사이트가 응답하지 않습니다.|Görselin sitesi yanıt vermiyor.|Strona z obrazem nie odpowiada.
The system volume cannot be changed.|No se puede cambiar el volumen del sistema.|Impossible de modifier le volume du système.|Die Systemlautstärke lässt sich nicht ändern.|Não é possível mudar o volume do sistema.|Не удаётся изменить громкость системы.|无法更改系统音量。|システムの音量を変更できません。|시스템 볼륨을 변경할 수 없습니다.|Sistem sesi değiştirilemiyor.|Nie można zmienić głośności systemu.
Audio controls need wpctl.|Los controles de audio necesitan wpctl.|Les commandes audio nécessitent wpctl.|Für die Audiosteuerung wird wpctl benötigt.|Os controles de áudio precisam do wpctl.|Для управления звуком нужен wpctl.|音频控制需要 wpctl。|オーディオ操作には wpctl が必要です。|오디오 제어에는 wpctl이 필요합니다.|Ses denetimleri için wpctl gerekir.|Sterowanie dźwiękiem wymaga wpctl.
The HUD is not available in this session.|El HUD no está disponible en esta sesión.|Le HUD n'est pas disponible dans cette session.|Das HUD ist in dieser Sitzung nicht verfügbar.|O HUD não está disponível nesta sessão.|HUD недоступен в этом сеансе.|此会话中 HUD 不可用。|このセッションでは HUD を使えません。|이 세션에서는 HUD를 사용할 수 없습니다.|HUD bu oturumda kullanılamıyor.|HUD jest niedostępny w tej sesji.
This console is not supported.|Esta consola no es compatible.|Cette console n'est pas prise en charge.|Diese Konsole wird nicht unterstützt.|Este console não é compatível.|Эта консоль не поддерживается.|不支持此主机。|このゲーム機には対応していません。|지원되지 않는 콘솔입니다.|Bu konsol desteklenmiyor.|Ta konsola nie jest obsługiwana.
No emulator is available for this console.|No hay emulador disponible para esta consola.|Aucun émulateur disponible pour cette console.|Für diese Konsole gibt es keinen Emulator.|Não há emulador disponível para este console.|Для этой консоли нет эмулятора.|此主机没有可用的模拟器。|このゲーム機用のエミュレーターはありません。|이 콘솔용 에뮬레이터가 없습니다.|Bu konsol için emülatör yok.|Brak emulatora dla tej konsoli.
This emulator is not installed.|Este emulador no está instalado.|Cet émulateur n'est pas installé.|Dieser Emulator ist nicht installiert.|Este emulador não está instalado.|Этот эмулятор не установлен.|未安装此模拟器。|このエミュレーターはインストールされていません。|이 에뮬레이터가 설치되어 있지 않습니다.|Bu emülatör yüklü değil.|Ten emulator nie jest zainstalowany.
Install the emulator for {name} first.|Instala antes el emulador de {name}.|Installez d'abord l'émulateur pour {name}.|Installiere zuerst den Emulator für {name}.|Instale antes o emulador de {name}.|Сначала установите эмулятор для {name}.|请先安装 {name} 的模拟器。|先に {name} のエミュレーターをインストールしてください。|먼저 {name} 에뮬레이터를 설치하세요.|Önce {name} emülatörünü yükle.|Najpierw zainstaluj emulator dla {name}.
Choose the {name} games folder first.|Elige antes la carpeta de juegos de {name}.|Choisissez d'abord le dossier de jeux {name}.|Wähle zuerst den Spieleordner für {name}.|Escolha antes a pasta de jogos de {name}.|Сначала выберите папку игр {name}.|请先选择 {name} 的游戏文件夹。|先に {name} のゲームフォルダーを選んでください。|먼저 {name} 게임 폴더를 선택하세요.|Önce {name} oyun klasörünü seç.|Najpierw wybierz folder gier {name}.
RetroArch was not found in {name}.|No se encuentra RetroArch en {name}.|RetroArch introuvable dans {name}.|RetroArch wurde in {name} nicht gefunden.|RetroArch não encontrado em {name}.|RetroArch не найден в {name}.|在 {name} 中未找到 RetroArch。|{name} に RetroArch が見つかりません。|{name}에서 RetroArch를 찾을 수 없습니다.|{name} içinde RetroArch bulunamadı.|Nie znaleziono RetroArch w {name}.
This game is not in the {name} folder.|Este juego no está en la carpeta de {name}.|Ce jeu n'est pas dans le dossier {name}.|Dieses Spiel liegt nicht im Ordner für {name}.|Este jogo não está na pasta de {name}.|Этой игры нет в папке {name}.|此游戏不在 {name} 文件夹中。|このゲームは {name} のフォルダーにありません。|이 게임은 {name} 폴더에 없습니다.|Bu oyun {name} klasöründe değil.|Tej gry nie ma w folderze {name}.
Choose an installed, compatible RetroArch core.|Elige un core de RetroArch instalado y compatible.|Choisissez un core RetroArch installé et compatible.|Wähle einen installierten, passenden RetroArch-Core.|Escolha um core do RetroArch instalado e compatível.|Выберите установленное совместимое ядро RetroArch.|请选择已安装且兼容的 RetroArch 核心。|インストール済みの対応 RetroArch コアを選んでください。|설치된 호환 RetroArch 코어를 선택하세요.|Yüklü ve uyumlu bir RetroArch çekirdeği seç.|Wybierz zainstalowany, zgodny rdzeń RetroArch.
This {name} format is not supported.|Este formato de {name} no es compatible.|Ce format {name} n'est pas pris en charge.|Dieses {name}-Format wird nicht unterstützt.|Este formato de {name} não é compatível.|Этот формат {name} не поддерживается.|不支持此 {name} 格式。|この {name} 形式には対応していません。|지원되지 않는 {name} 형식입니다.|Bu {name} biçimi desteklenmiyor.|Ten format {name} nie jest obsługiwany.
The {name} BIOS is missing and FEYORA cannot provide it: send it with FEYORA Helper or copy it to {folder}.|Falta el BIOS de {name} y FEYORA no puede proporcionarlo: envíalo con FEYORA Helper o cópialo en {folder}.|Le BIOS {name} manque et FEYORA ne peut pas le fournir : envoyez-le avec FEYORA Helper ou copiez-le dans {folder}.|Das BIOS für {name} fehlt und FEYORA kann es nicht liefern: mit FEYORA Helper senden oder nach {folder} kopieren.|Falta o BIOS de {name} e o FEYORA não pode fornecê-lo: envie com o FEYORA Helper ou copie para {folder}.|Нет BIOS {name}, а FEYORA не может его предоставить: отправьте через FEYORA Helper или скопируйте в {folder}.|缺少 {name} BIOS，FEYORA 无法提供：请用 FEYORA Helper 发送或复制到 {folder}。|{name} の BIOS がありません。FEYORA からは提供できないため、FEYORA Helper で送るか {folder} にコピーしてください。|{name} BIOS가 없으며 FEYORA는 제공할 수 없습니다. FEYORA Helper로 보내거나 {folder}에 복사하세요.|{name} BIOS'u eksik ve FEYORA sağlayamaz: FEYORA Helper ile gönder veya {folder} içine kopyala.|Brakuje BIOS-u {name}, a FEYORA nie może go dostarczyć: wyślij go przez FEYORA Helper lub skopiuj do {folder}.
The game could not be started: {reason}|No se ha podido iniciar el juego: {reason}|Impossible de lancer le jeu : {reason}|Das Spiel konnte nicht gestartet werden: {reason}|Não foi possível iniciar o jogo: {reason}|Не удалось запустить игру: {reason}|无法启动游戏：{reason}|ゲームを起動できませんでした: {reason}|게임을 시작할 수 없습니다: {reason}|Oyun başlatılamadı: {reason}|Nie udało się uruchomić gry: {reason}
The emulator could not be opened: {reason}|No se ha podido abrir el emulador: {reason}|Impossible d'ouvrir l'émulateur : {reason}|Der Emulator konnte nicht geöffnet werden: {reason}|Não foi possível abrir o emulador: {reason}|Не удалось открыть эмулятор: {reason}|无法打开模拟器：{reason}|エミュレーターを開けませんでした: {reason}|에뮬레이터를 열 수 없습니다: {reason}|Emülatör açılamadı: {reason}|Nie udało się otworzyć emulatora: {reason}
Choose a games folder.|Elige una carpeta de juegos.|Choisissez un dossier de jeux.|Wähle einen Spieleordner.|Escolha uma pasta de jogos.|Выберите папку с играми.|请选择游戏文件夹。|ゲームフォルダーを選んでください。|게임 폴더를 선택하세요.|Bir oyun klasörü seç.|Wybierz folder z grami.
This folder cannot be used.|Esta carpeta no se puede usar.|Ce dossier est inutilisable.|Dieser Ordner kann nicht verwendet werden.|Esta pasta não pode ser usada.|Эту папку нельзя использовать.|无法使用此文件夹。|このフォルダーは使えません。|이 폴더는 사용할 수 없습니다.|Bu klasör kullanılamıyor.|Nie można użyć tego folderu.
The folder could not be read: {reason}|No se ha podido leer la carpeta: {reason}|Impossible de lire le dossier : {reason}|Der Ordner konnte nicht gelesen werden: {reason}|Não foi possível ler a pasta: {reason}|Не удалось прочитать папку: {reason}|无法读取文件夹：{reason}|フォルダーを読み込めませんでした: {reason}|폴더를 읽을 수 없습니다: {reason}|Klasör okunamadı: {reason}|Nie udało się odczytać folderu: {reason}
This title could not be updated.|No se ha podido actualizar este título.|Impossible de mettre à jour ce titre.|Dieser Titel konnte nicht geändert werden.|Não foi possível atualizar este título.|Не удалось обновить эту запись.|无法更新此项目。|このタイトルを更新できませんでした。|이 항목을 업데이트할 수 없습니다.|Bu oyun güncellenemedi.|Nie udało się zaktualizować tego tytułu.
{name} could not be downloaded: {reason}|No se ha podido descargar {name}: {reason}|Impossible de télécharger {name} : {reason}|{name} konnte nicht geladen werden: {reason}|Não foi possível baixar {name}: {reason}|Не удалось скачать {name}: {reason}|无法下载 {name}：{reason}|{name} をダウンロードできませんでした: {reason}|{name}을(를) 다운로드할 수 없습니다: {reason}|{name} indirilemedi: {reason}|Nie udało się pobrać {name}: {reason}
{name} could not be installed: {reason}|No se ha podido instalar {name}: {reason}|Impossible d'installer {name} : {reason}|{name} konnte nicht installiert werden: {reason}|Não foi possível instalar {name}: {reason}|Не удалось установить {name}: {reason}|无法安装 {name}：{reason}|{name} をインストールできませんでした: {reason}|{name}을(를) 설치할 수 없습니다: {reason}|{name} yüklenemedi: {reason}|Nie udało się zainstalować {name}: {reason}
{name} could not be installed.|No se ha podido instalar {name}.|Impossible d'installer {name}.|{name} konnte nicht installiert werden.|Não foi possível instalar {name}.|Не удалось установить {name}.|无法安装 {name}。|{name} をインストールできませんでした。|{name}을(를) 설치할 수 없습니다.|{name} yüklenemedi.|Nie udało się zainstalować {name}.
{name} could not be updated: {reason}|No se ha podido actualizar {name}: {reason}|Impossible de mettre à jour {name} : {reason}|{name} konnte nicht aktualisiert werden: {reason}|Não foi possível atualizar {name}: {reason}|Не удалось обновить {name}: {reason}|无法更新 {name}：{reason}|{name} を更新できませんでした: {reason}|{name}을(를) 업데이트할 수 없습니다: {reason}|{name} güncellenemedi: {reason}|Nie udało się zaktualizować {name}: {reason}
The official package was not found.|No se encuentra el paquete oficial.|Le paquet officiel est introuvable.|Das offizielle Paket wurde nicht gefunden.|O pacote oficial não foi encontrado.|Официальный пакет не найден.|未找到官方安装包。|公式パッケージが見つかりません。|공식 패키지를 찾을 수 없습니다.|Resmî paket bulunamadı.|Nie znaleziono oficjalnego pakietu.
The download failed its checks: nothing was installed.|La descarga no supera las comprobaciones: no se ha instalado nada.|Le téléchargement n'a pas passé les contrôles : rien n'a été installé.|Der Download hat die Prüfung nicht bestanden: Nichts wurde installiert.|O download não passou nas verificações: nada foi instalado.|Загрузка не прошла проверку: ничего не установлено.|下载未通过校验：未安装任何内容。|ダウンロードの検証に失敗したため、何もインストールしていません。|다운로드가 검증에 실패하여 아무것도 설치하지 않았습니다.|İndirme denetimlerden geçemedi: hiçbir şey yüklenmedi.|Pobrany plik nie przeszedł kontroli: nic nie zainstalowano.
The {name} folder already exists, but the program is not there.|La carpeta {name} ya existe, pero el programa no está.|Le dossier {name} existe déjà, mais le programme n'y est pas.|Der Ordner {name} existiert bereits, aber das Programm fehlt.|A pasta {name} já existe, mas o programa não está lá.|Папка {name} уже есть, но программы в ней нет.|{name} 文件夹已存在，但其中没有程序。|{name} フォルダーはありますが、プログラムがありません。|{name} 폴더가 이미 있지만 프로그램이 없습니다.|{name} klasörü zaten var ama program içinde değil.|Folder {name} już istnieje, ale nie ma w nim programu.
The emulators are available only for 64-bit x86 PCs.|Los emuladores solo están disponibles para PC x86 de 64 bits.|Les émulateurs ne sont disponibles que pour les PC x86 64 bits.|Die Emulatoren gibt es nur für 64-Bit-x86-PCs.|Os emuladores só estão disponíveis para PCs x86 de 64 bits.|Эмуляторы доступны только для 64-битных ПК x86.|模拟器仅适用于 64 位 x86 电脑。|エミュレーターは64ビット x86 の PC 専用です。|에뮬레이터는 64비트 x86 PC에서만 사용할 수 있습니다.|Emülatörler yalnızca 64 bit x86 PC'ler içindir.|Emulatory są dostępne tylko dla 64-bitowych komputerów x86.
{name} is managed by the system: update it from your software manager.|{name} lo gestiona el sistema: actualízalo desde el gestor de programas.|{name} est géré par le système : mettez-le à jour depuis le gestionnaire de logiciels.|{name} wird vom System verwaltet: über die Softwareverwaltung aktualisieren.|{name} é gerenciado pelo sistema: atualize pelo gerenciador de programas.|{name} управляется системой: обновите через менеджер программ.|{name} 由系统管理：请从软件管理器更新。|{name} はシステムが管理しています。ソフトウェア管理から更新してください。|{name}은(는) 시스템에서 관리합니다. 소프트웨어 관리자에서 업데이트하세요.|{name} sistem tarafından yönetiliyor: yazılım yöneticisinden güncelle.|{name} jest zarządzany przez system: zaktualizuj go w menedżerze programów.
The RetroArch cores could not be downloaded.|No se han podido descargar los cores de RetroArch.|Impossible de télécharger les cores RetroArch.|Die RetroArch-Cores konnten nicht geladen werden.|Não foi possível baixar os cores do RetroArch.|Не удалось скачать ядра RetroArch.|无法下载 RetroArch 核心。|RetroArch のコアをダウンロードできませんでした。|RetroArch 코어를 다운로드할 수 없습니다.|RetroArch çekirdekleri indirilemedi.|Nie udało się pobrać rdzeni RetroArch.
{name} for Linux comes as a Flatpak, but Flatpak is not installed. Install the “flatpak” package and try again.|{name} para Linux se distribuye como Flatpak, pero Flatpak no está instalado. Instala el paquete «flatpak» e inténtalo de nuevo.|{name} pour Linux est distribué en Flatpak, mais Flatpak n'est pas installé. Installez le paquet « flatpak » et réessayez.|{name} für Linux gibt es als Flatpak, aber Flatpak ist nicht installiert. Installiere das Paket „flatpak“ und versuche es erneut.|O {name} para Linux é distribuído como Flatpak, mas o Flatpak não está instalado. Instale o pacote “flatpak” e tente de novo.|{name} для Linux распространяется как Flatpak, но Flatpak не установлен. Установите пакет «flatpak» и повторите.|Linux 版 {name} 以 Flatpak 形式提供，但未安装 Flatpak。请安装“flatpak”软件包后重试。|Linux 版 {name} は Flatpak で配布されていますが、Flatpak がありません。「flatpak」をインストールしてからお試しください。|Linux용 {name}은(는) Flatpak으로 제공되지만 Flatpak이 설치되어 있지 않습니다. “flatpak” 패키지를 설치하고 다시 시도하세요.|Linux için {name} Flatpak olarak dağıtılır ama Flatpak yüklü değil. “flatpak” paketini yükleyip tekrar dene.|{name} dla Linuksa jest dostępny jako Flatpak, ale Flatpak nie jest zainstalowany. Zainstaluj pakiet „flatpak” i spróbuj ponownie.
Flatpak did not answer in time: try again later.|Flatpak no ha respondido a tiempo: inténtalo más tarde.|Flatpak n'a pas répondu à temps : réessayez plus tard.|Flatpak hat nicht rechtzeitig geantwortet: später erneut versuchen.|O Flatpak não respondeu a tempo: tente mais tarde.|Flatpak не ответил вовремя: повторите позже.|Flatpak 响应超时：请稍后重试。|Flatpak が時間内に応答しませんでした。後でお試しください。|Flatpak이 제시간에 응답하지 않았습니다. 나중에 다시 시도하세요.|Flatpak zamanında yanıt vermedi: daha sonra tekrar dene.|Flatpak nie odpowiedział na czas: spróbuj później.
This operation is already running.|Esta operación ya está en curso.|Cette opération est déjà en cours.|Dieser Vorgang läuft bereits.|Esta operação já está em andamento.|Эта операция уже выполняется.|此操作已在进行中。|この操作はすでに実行中です。|이 작업은 이미 진행 중입니다.|Bu işlem zaten sürüyor.|Ta operacja już trwa.
Install Steam and sign in, or connect the account with FEYORA Helper.|Instala Steam e inicia sesión, o conecta la cuenta con FEYORA Helper.|Installez Steam et connectez-vous, ou associez le compte avec FEYORA Helper.|Installiere Steam und melde dich an oder verbinde das Konto mit FEYORA Helper.|Instale a Steam e entre, ou conecte a conta com o FEYORA Helper.|Установите Steam и войдите или подключите аккаунт через FEYORA Helper.|请安装 Steam 并登录，或用 FEYORA Helper 连接账户。|Steam を入れてログインするか、FEYORA Helper でアカウントを接続してください。|Steam을 설치하고 로그인하거나 FEYORA Helper로 계정을 연결하세요.|Steam'i yükleyip giriş yap veya hesabı FEYORA Helper ile bağla.|Zainstaluj Steam i zaloguj się albo połącz konto przez FEYORA Helper.
Steam did not return the library. Check the key, the SteamID and the profile privacy.|Steam no ha devuelto la biblioteca. Comprueba la clave, el SteamID y la privacidad del perfil.|Steam n'a pas renvoyé la bibliothèque. Vérifiez la clé, le SteamID et la confidentialité du profil.|Steam hat die Bibliothek nicht geliefert. Prüfe Schlüssel, SteamID und Profil-Privatsphäre.|A Steam não retornou a biblioteca. Verifique a chave, o SteamID e a privacidade do perfil.|Steam не вернул библиотеку. Проверьте ключ, SteamID и приватность профиля.|Steam 未返回库。请检查密钥、SteamID 和个人资料隐私设置。|Steam からライブラリを取得できません。キー、SteamID、プロフィールの公開設定を確認してください。|Steam이 라이브러리를 반환하지 않았습니다. 키, SteamID, 프로필 공개 설정을 확인하세요.|Steam kitaplığı vermedi. Anahtarı, SteamID'yi ve profil gizliliğini kontrol et.|Steam nie zwrócił biblioteki. Sprawdź klucz, SteamID i prywatność profilu.
Steam does not answer. Try again shortly.|Steam no responde. Inténtalo en un momento.|Steam ne répond pas. Réessayez bientôt.|Steam antwortet nicht. Versuche es gleich erneut.|A Steam não responde. Tente daqui a pouco.|Steam не отвечает. Повторите чуть позже.|Steam 无响应。请稍后重试。|Steam が応答しません。少し待ってからお試しください。|Steam이 응답하지 않습니다. 잠시 후 다시 시도하세요.|Steam yanıt vermiyor. Birazdan tekrar dene.|Steam nie odpowiada. Spróbuj za chwilę.
This game is not in the connected library.|Este juego no está en la biblioteca conectada.|Ce jeu n'est pas dans la bibliothèque associée.|Dieses Spiel ist nicht in der verbundenen Bibliothek.|Este jogo não está na biblioteca conectada.|Этой игры нет в подключённой библиотеке.|此游戏不在已连接的库中。|このゲームは接続中のライブラリにありません。|이 게임은 연결된 라이브러리에 없습니다.|Bu oyun bağlı kitaplıkta yok.|Tej gry nie ma w połączonej bibliotece.
Steam is not installed on this PC.|Steam no está instalado en este PC.|Steam n'est pas installé sur ce PC.|Steam ist auf diesem PC nicht installiert.|A Steam não está instalada neste PC.|Steam не установлен на этом ПК.|此电脑未安装 Steam。|この PC に Steam はインストールされていません。|이 PC에 Steam이 설치되어 있지 않습니다.|Steam bu PC'de yüklü değil.|Steam nie jest zainstalowany na tym PC.
Epic Games Launcher is not installed on this PC.|Epic Games Launcher no está instalado en este PC.|Epic Games Launcher n'est pas installé sur ce PC.|Der Epic Games Launcher ist auf diesem PC nicht installiert.|O Epic Games Launcher não está instalado neste PC.|Epic Games Launcher не установлен на этом ПК.|此电脑未安装 Epic Games Launcher。|この PC に Epic Games Launcher はインストールされていません。|이 PC에 Epic Games Launcher가 설치되어 있지 않습니다.|Epic Games Launcher bu PC'de yüklü değil.|Epic Games Launcher nie jest zainstalowany na tym PC.
The launcher could not be opened: {reason}|No se ha podido abrir el launcher: {reason}|Impossible d'ouvrir le launcher : {reason}|Der Launcher konnte nicht geöffnet werden: {reason}|Não foi possível abrir o launcher: {reason}|Не удалось открыть лаунчер: {reason}|无法打开启动器：{reason}|ランチャーを開けませんでした: {reason}|런처를 열 수 없습니다: {reason}|Başlatıcı açılamadı: {reason}|Nie udało się otworzyć launchera: {reason}
The Microsoft catalogue does not answer. Try again shortly.|El catálogo de Microsoft no responde. Inténtalo en un momento.|Le catalogue Microsoft ne répond pas. Réessayez bientôt.|Der Microsoft-Katalog antwortet nicht. Versuche es gleich erneut.|O catálogo da Microsoft não responde. Tente daqui a pouco.|Каталог Microsoft не отвечает. Повторите чуть позже.|Microsoft 目录无响应。请稍后重试。|Microsoft のカタログが応答しません。少し待ってからお試しください。|Microsoft 카탈로그가 응답하지 않습니다. 잠시 후 다시 시도하세요.|Microsoft kataloğu yanıt vermiyor. Birazdan tekrar dene.|Katalog Microsoft nie odpowiada. Spróbuj za chwilę.
Epic does not answer. Try again shortly.|Epic no responde. Inténtalo en un momento.|Epic ne répond pas. Réessayez bientôt.|Epic antwortet nicht. Versuche es gleich erneut.|A Epic não responde. Tente daqui a pouco.|Epic не отвечает. Повторите чуть позже.|Epic 无响应。请稍后重试。|Epic が応答しません。少し待ってからお試しください。|Epic이 응답하지 않습니다. 잠시 후 다시 시도하세요.|Epic yanıt vermiyor. Birazdan tekrar dene.|Epic nie odpowiada. Spróbuj za chwilę.
Open Nexus once and sign in with your Microsoft account.|Abre Nexus una vez e inicia sesión con tu cuenta de Microsoft.|Ouvrez Nexus une fois et connectez-vous avec votre compte Microsoft.|Öffne Nexus einmal und melde dich mit deinem Microsoft-Konto an.|Abra o Nexus uma vez e entre com sua conta Microsoft.|Откройте Nexus один раз и войдите в учётную запись Microsoft.|请打开一次 Nexus 并使用 Microsoft 账户登录。|Nexus を一度開き、Microsoft アカウントでログインしてください。|Nexus를 한 번 열고 Microsoft 계정으로 로그인하세요.|Nexus'u bir kez aç ve Microsoft hesabınla giriş yap.|Otwórz raz Nexus i zaloguj się kontem Microsoft.
Nexus must renew the Microsoft sign-in: open it for a moment, then try again.|Nexus debe renovar el acceso de Microsoft: ábrelo un momento y vuelve a intentarlo.|Nexus doit renouveler la connexion Microsoft : ouvrez-le un instant, puis réessayez.|Nexus muss die Microsoft-Anmeldung erneuern: kurz öffnen und dann erneut versuchen.|O Nexus precisa renovar o login da Microsoft: abra-o um momento e tente de novo.|Nexus должен обновить вход Microsoft: откройте его ненадолго и повторите.|Nexus 需要更新 Microsoft 登录：请打开片刻后重试。|Nexus で Microsoft のログインを更新する必要があります。少し開いてからお試しください。|Nexus가 Microsoft 로그인을 갱신해야 합니다. 잠시 연 후 다시 시도하세요.|Nexus'un Microsoft girişini yenilemesi gerekiyor: kısa süre aç, sonra tekrar dene.|Nexus musi odnowić logowanie Microsoft: otwórz go na chwilę i spróbuj ponownie.
Connect your Epic account in FEYORA first.|Conecta antes tu cuenta de Epic en FEYORA.|Associez d'abord votre compte Epic dans FEYORA.|Verbinde zuerst dein Epic-Konto in FEYORA.|Conecte antes sua conta Epic no FEYORA.|Сначала подключите аккаунт Epic в FEYORA.|请先在 FEYORA 中连接您的 Epic 账户。|先に FEYORA で Epic アカウントを接続してください。|먼저 FEYORA에서 Epic 계정을 연결하세요.|Önce FEYORA'da Epic hesabını bağla.|Najpierw połącz konto Epic w FEYORA.
Epic did not accept the code. Try again from FEYORA.|Epic no ha aceptado el código. Inténtalo de nuevo desde FEYORA.|Epic n'a pas accepté le code. Réessayez depuis FEYORA.|Epic hat den Code nicht akzeptiert. Versuche es in FEYORA erneut.|A Epic não aceitou o código. Tente de novo pelo FEYORA.|Epic не принял код. Повторите из FEYORA.|Epic 未接受代码。请从 FEYORA 重试。|Epic がコードを受け付けませんでした。FEYORA からもう一度お試しください。|Epic이 코드를 수락하지 않았습니다. FEYORA에서 다시 시도하세요.|Epic kodu kabul etmedi. FEYORA'dan tekrar dene.|Epic nie przyjął kodu. Spróbuj ponownie z FEYORA.
The session has expired: scan the new QR code in FEYORA.|La sesión ha caducado: escanea el nuevo código QR en FEYORA.|La session a expiré : scannez le nouveau QR code dans FEYORA.|Die Sitzung ist abgelaufen: Scanne den neuen QR-Code in FEYORA.|A sessão expirou: escaneie o novo QR code no FEYORA.|Сеанс истёк: отсканируйте новый QR-код в FEYORA.|会话已过期：请扫描 FEYORA 中的新二维码。|セッションの期限が切れました。FEYORA の新しい QR コードを読み取ってください。|세션이 만료되었습니다. FEYORA에서 새 QR 코드를 스캔하세요.|Oturumun süresi doldu: FEYORA'daki yeni QR kodu tara.|Sesja wygasła: zeskanuj nowy kod QR w FEYORA.
This file cannot be used.|Este archivo no se puede usar.|Ce fichier est inutilisable.|Diese Datei kann nicht verwendet werden.|Este arquivo não pode ser usado.|Этот файл нельзя использовать.|无法使用此文件。|このファイルは使えません。|이 파일은 사용할 수 없습니다.|Bu dosya kullanılamıyor.|Nie można użyć tego pliku.
The file is empty.|El archivo está vacío.|Le fichier est vide.|Die Datei ist leer.|O arquivo está vazio.|Файл пуст.|文件为空。|ファイルが空です。|파일이 비어 있습니다.|Dosya boş.|Plik jest pusty.
Turn on the FEYORA overlay to use the remote control.|Activa el overlay de FEYORA para usar el mando.|Activez l'overlay de FEYORA pour utiliser la télécommande.|Schalte das FEYORA-Overlay ein, um die Fernbedienung zu nutzen.|Ative o overlay do FEYORA para usar o controle.|Включите оверлей FEYORA, чтобы пользоваться пультом.|请开启 FEYORA 叠加层以使用遥控。|リモコンを使うには FEYORA のオーバーレイをオンにしてください。|리모컨을 사용하려면 FEYORA 오버레이를 켜세요.|Kumandayı kullanmak için FEYORA yer paylaşımını aç.|Włącz nakładkę FEYORA, aby używać pilota.
Turn on the remote control first.|Activa antes el mando.|Activez d'abord la télécommande.|Schalte zuerst die Fernbedienung ein.|Ative antes o controle.|Сначала включите пульт.|请先开启遥控。|先にリモコンをオンにしてください。|먼저 리모컨을 켜세요.|Önce kumandayı aç.|Najpierw włącz pilota.
The text is too long.|El texto es demasiado largo.|Le texte est trop long.|Der Text ist zu lang.|O texto é longo demais.|Текст слишком длинный.|文字过长。|文字が長すぎます。|텍스트가 너무 깁니다.|Metin çok uzun.|Tekst jest za długi.
This file does not belong to that console.|Este archivo no es de esa consola.|Ce fichier ne correspond pas à cette console.|Diese Datei gehört nicht zu dieser Konsole.|Este arquivo não é desse console.|Этот файл не для этой консоли.|此文件不属于该主机。|このファイルはそのゲーム機用ではありません。|이 파일은 해당 콘솔용이 아닙니다.|Bu dosya o konsola ait değil.|Ten plik nie pasuje do tej konsoli.
A different file named “{name}” is already there.|Ya hay otro archivo llamado «{name}».|Un autre fichier nommé « {name} » existe déjà.|Es gibt dort schon eine andere Datei namens „{name}“.|Já existe outro arquivo chamado “{name}”.|Там уже есть другой файл «{name}».|已有另一个名为“{name}”的文件。|「{name}」という別のファイルがすでにあります。|이름이 “{name}”인 다른 파일이 이미 있습니다.|“{name}” adlı başka bir dosya zaten var.|Jest już inny plik o nazwie „{name}”.
There is not enough free space on the PC.|No hay espacio suficiente en el PC.|Il n'y a pas assez d'espace libre sur le PC.|Auf dem PC ist nicht genug Platz frei.|Não há espaço livre suficiente no PC.|На ПК недостаточно места.|电脑可用空间不足。|PC の空き容量が足りません。|PC에 여유 공간이 부족합니다.|PC'de yeterli boş alan yok.|Na PC jest za mało wolnego miejsca.
The games folder is not available: {folder}|La carpeta de juegos no está disponible: {folder}|Le dossier de jeux n'est pas disponible : {folder}|Der Spieleordner ist nicht verfügbar: {folder}|A pasta de jogos não está disponível: {folder}|Папка с играми недоступна: {folder}|游戏文件夹不可用：{folder}|ゲームフォルダーを利用できません: {folder}|게임 폴더를 사용할 수 없습니다: {folder}|Oyun klasörü kullanılamıyor: {folder}|Folder z grami jest niedostępny: {folder}
Rename the file: some characters are not allowed.|Cambia el nombre del archivo: contiene caracteres no permitidos.|Renommez le fichier : certains caractères ne sont pas autorisés.|Benenne die Datei um: Einige Zeichen sind nicht erlaubt.|Renomeie o arquivo: há caracteres não permitidos.|Переименуйте файл: в имени недопустимые символы.|请重命名文件：含有不允许的字符。|ファイル名を変更してください。使えない文字が含まれています。|파일 이름을 바꾸세요. 허용되지 않는 문자가 있습니다.|Dosyayı yeniden adlandır: izin verilmeyen karakterler var.|Zmień nazwę pliku: zawiera niedozwolone znaki.
The PC could not save the file. Check the disk and try again.|El PC no ha podido guardar el archivo. Comprueba el disco e inténtalo de nuevo.|Le PC n'a pas pu enregistrer le fichier. Vérifiez le disque et réessayez.|Der PC konnte die Datei nicht speichern. Prüfe das Laufwerk und versuche es erneut.|O PC não conseguiu salvar o arquivo. Verifique o disco e tente de novo.|ПК не смог сохранить файл. Проверьте диск и повторите.|电脑无法保存文件。请检查磁盘后重试。|PC にファイルを保存できませんでした。ディスクを確認してもう一度お試しください。|PC가 파일을 저장하지 못했습니다. 디스크를 확인하고 다시 시도하세요.|PC dosyayı kaydedemedi. Diski kontrol edip tekrar dene.|PC nie mógł zapisać pliku. Sprawdź dysk i spróbuj ponownie.
It is already there.|Ya está.|Il y est déjà.|Schon vorhanden.|Já está lá.|Уже есть.|已存在。|すでにあります。|이미 있습니다.|Zaten var.|Już tam jest.
The file did not arrive whole. Try again.|El archivo no ha llegado entero. Inténtalo de nuevo.|Le fichier est arrivé incomplet. Réessayez.|Die Datei kam nicht vollständig an. Versuche es erneut.|O arquivo não chegou inteiro. Tente de novo.|Файл пришёл не полностью. Повторите.|文件未完整送达。请重试。|ファイルが最後まで届きませんでした。もう一度お試しください。|파일이 완전히 도착하지 않았습니다. 다시 시도하세요.|Dosya eksik geldi. Tekrar dene.|Plik nie dotarł w całości. Spróbuj ponownie.
Sign in to Steam first.|Inicia sesión antes en Steam.|Connectez-vous d'abord à Steam.|Melde dich zuerst bei Steam an.|Entre antes na Steam.|Сначала войдите в Steam.|请先登录 Steam。|先に Steam にログインしてください。|먼저 Steam에 로그인하세요.|Önce Steam'e giriş yap.|Najpierw zaloguj się do Steam.
Steam did not confirm the sign-in. Try again.|Steam no ha confirmado el acceso. Inténtalo de nuevo.|Steam n'a pas confirmé la connexion. Réessayez.|Steam hat die Anmeldung nicht bestätigt. Versuche es erneut.|A Steam não confirmou o login. Tente de novo.|Steam не подтвердил вход. Повторите.|Steam 未确认登录。请重试。|Steam でログインを確認できませんでした。もう一度お試しください。|Steam이 로그인을 확인하지 않았습니다. 다시 시도하세요.|Steam girişi onaylamadı. Tekrar dene.|Steam nie potwierdził logowania. Spróbuj ponownie.
Too many attempts: start again from FEYORA.|Demasiados intentos: empieza de nuevo desde FEYORA.|Trop de tentatives : recommencez depuis FEYORA.|Zu viele Versuche: Beginne in FEYORA von vorn.|Tentativas demais: comece de novo pelo FEYORA.|Слишком много попыток: начните заново в FEYORA.|尝试次数过多：请从 FEYORA 重新开始。|試行回数が多すぎます。FEYORA からやり直してください。|시도 횟수가 너무 많습니다. FEYORA에서 다시 시작하세요.|Çok fazla deneme: FEYORA'dan yeniden başla.|Zbyt wiele prób: zacznij od nowa w FEYORA.
The key must have 32 characters, digits and letters from A to F.|La clave debe tener 32 caracteres, cifras y letras de la A a la F.|La clé doit comporter 32 caractères, chiffres et lettres de A à F.|Der Schlüssel muss 32 Zeichen haben: Ziffern und Buchstaben von A bis F.|A chave deve ter 32 caracteres, números e letras de A a F.|В ключе должно быть 32 символа: цифры и буквы от A до F.|密钥必须为 32 个字符，由数字和字母 A 到 F 组成。|キーは数字と A〜F の英字からなる32文字です。|키는 숫자와 A~F 문자로 된 32자여야 합니다.|Anahtar 32 karakter olmalı: rakamlar ve A'dan F'ye harfler.|Klucz musi mieć 32 znaki: cyfry i litery od A do F.
Check failed. Check the key and your Steam game privacy.|La comprobación ha fallado. Revisa la clave y la privacidad de tus juegos de Steam.|Échec de la vérification. Vérifiez la clé et la confidentialité de vos jeux Steam.|Prüfung fehlgeschlagen. Kontrolliere Schlüssel und Steam-Spieleprivatsphäre.|A verificação falhou. Confira a chave e a privacidade dos jogos na Steam.|Проверка не удалась. Проверьте ключ и приватность игр Steam.|验证失败。请检查密钥和 Steam 游戏隐私设置。|確認できませんでした。キーと Steam ゲームの公開設定を確認してください。|확인하지 못했습니다. 키와 Steam 게임 공개 설정을 확인하세요.|Doğrulama başarısız. Anahtarı ve Steam oyun gizliliğini kontrol et.|Weryfikacja nie powiodła się. Sprawdź klucz i prywatność gier Steam.
Connect the PC to the same network as the phone.|Conecta el PC a la misma red que el teléfono.|Connectez le PC au même réseau que le téléphone.|Verbinde den PC mit demselben Netzwerk wie das Telefon.|Conecte o PC à mesma rede do celular.|Подключите ПК к той же сети, что и телефон.|请将电脑连接到与手机相同的网络。|PC をスマホと同じネットワークに接続してください。|PC를 휴대폰과 같은 네트워크에 연결하세요.|PC'yi telefonla aynı ağa bağla.|Połącz PC z tą samą siecią co telefon.
FEYORA Helper did not start. Check the network permissions and try again.|FEYORA Helper no ha arrancado. Comprueba los permisos de red e inténtalo de nuevo.|FEYORA Helper n'a pas démarré. Vérifiez les autorisations réseau et réessayez.|FEYORA Helper ist nicht gestartet. Prüfe die Netzwerkberechtigungen und versuche es erneut.|O FEYORA Helper não iniciou. Verifique as permissões de rede e tente de novo.|FEYORA Helper не запустился. Проверьте сетевые разрешения и повторите.|FEYORA Helper 未启动。请检查网络权限后重试。|FEYORA Helper を起動できませんでした。ネットワークの許可を確認してお試しください。|FEYORA Helper가 시작되지 않았습니다. 네트워크 권한을 확인하고 다시 시도하세요.|FEYORA Helper başlamadı. Ağ izinlerini kontrol edip tekrar dene.|FEYORA Helper się nie uruchomił. Sprawdź uprawnienia sieci i spróbuj ponownie.
The capture was not moved to the trash.|La captura no se ha movido a la papelera.|La capture n'a pas été mise à la corbeille.|Die Aufnahme wurde nicht in den Papierkorb verschoben.|A captura não foi movida para a lixeira.|Снимок не перемещён в корзину.|截图未移到回收站。|キャプチャをゴミ箱に移動できませんでした。|캡처를 휴지통으로 옮기지 못했습니다.|Görüntü çöp kutusuna taşınmadı.|Nie przeniesiono zrzutu do kosza.
This search is not valid.|Esta búsqueda no es válida.|Cette recherche n'est pas valide.|Diese Suche ist ungültig.|Esta pesquisa não é válida.|Недопустимый поисковый запрос.|此搜索无效。|この検索は無効です。|잘못된 검색입니다.|Bu arama geçerli değil.|To wyszukiwanie jest nieprawidłowe.
The browser could not be opened.|No se ha podido abrir el navegador.|Impossible d'ouvrir le navigateur.|Der Browser konnte nicht geöffnet werden.|Não foi possível abrir o navegador.|Не удалось открыть браузер.|无法打开浏览器。|ブラウザーを開けませんでした。|브라우저를 열 수 없습니다.|Tarayıcı açılamadı.|Nie udało się otworzyć przeglądarki.
This app was not found.|No se encuentra esta aplicación.|Cette application est introuvable.|Diese App wurde nicht gefunden.|Este app não foi encontrado.|Приложение не найдено.|未找到此应用。|このアプリが見つかりません。|이 앱을 찾을 수 없습니다.|Bu uygulama bulunamadı.|Nie znaleziono tej aplikacji.
This file was not found.|No se encuentra este archivo.|Ce fichier est introuvable.|Diese Datei wurde nicht gefunden.|Este arquivo não foi encontrado.|Файл не найден.|未找到此文件。|このファイルが見つかりません。|이 파일을 찾을 수 없습니다.|Bu dosya bulunamadı.|Nie znaleziono tego pliku.
The file picker is not available.|El selector de archivos no está disponible.|Le sélecteur de fichiers n'est pas disponible.|Die Dateiauswahl ist nicht verfügbar.|O seletor de arquivos não está disponível.|Выбор файлов недоступен.|文件选择器不可用。|ファイル選択を利用できません。|파일 선택기를 사용할 수 없습니다.|Dosya seçici kullanılamıyor.|Wybór plików jest niedostępny.
The SteamGridDB key is not valid.|La clave de SteamGridDB no es válida.|La clé SteamGridDB n'est pas valide.|Der SteamGridDB-Schlüssel ist ungültig.|A chave do SteamGridDB não é válida.|Недействительный ключ SteamGridDB.|SteamGridDB 密钥无效。|SteamGridDB のキーが無効です。|SteamGridDB 키가 올바르지 않습니다.|SteamGridDB anahtarı geçersiz.|Klucz SteamGridDB jest nieprawidłowy.
SteamGridDB does not answer.|SteamGridDB no responde.|SteamGridDB ne répond pas.|SteamGridDB antwortet nicht.|O SteamGridDB não responde.|SteamGridDB не отвечает.|SteamGridDB 无响应。|SteamGridDB が応答しません。|SteamGridDB가 응답하지 않습니다.|SteamGridDB yanıt vermiyor.|SteamGridDB nie odpowiada.
This is not a game for FEYORA’s emulators.|No es un juego para los emuladores de FEYORA.|Ce n'est pas un jeu pour les émulateurs de FEYORA.|Das ist kein Spiel für die Emulatoren von FEYORA.|Não é um jogo para os emuladores do FEYORA.|Это не игра для эмуляторов FEYORA.|这不是 FEYORA 模拟器支持的游戏。|FEYORA のエミュレーター用のゲームではありません。|FEYORA 에뮬레이터용 게임이 아닙니다.|Bu, FEYORA emülatörleri için bir oyun değil.|To nie jest gra dla emulatorów FEYORA.
Extract the ZIP first: this emulator cannot read it.|Extrae antes el ZIP: este emulador no lo lee.|Décompressez d'abord le ZIP : cet émulateur ne le lit pas.|Entpacke zuerst die ZIP-Datei: Dieser Emulator kann sie nicht lesen.|Extraia antes o ZIP: este emulador não o lê.|Сначала распакуйте ZIP: этот эмулятор его не читает.|请先解压 ZIP：此模拟器无法读取。|先に ZIP を展開してください。このエミュレーターでは読めません。|먼저 ZIP 압축을 푸세요. 이 에뮬레이터는 읽을 수 없습니다.|Önce ZIP'i çıkar: bu emülatör onu okuyamaz.|Najpierw rozpakuj ZIP: ten emulator go nie odczyta.
This backup comes from a newer FEYORA: update it and try again.|Esta copia viene de un FEYORA más reciente: actualízalo e inténtalo de nuevo.|Cette sauvegarde vient d'un FEYORA plus récent : mettez-le à jour et réessayez.|Dieses Backup stammt von einem neueren FEYORA: aktualisieren und erneut versuchen.|Este backup é de um FEYORA mais recente: atualize e tente de novo.|Эта копия из более новой FEYORA: обновите её и повторите.|此备份来自更新版本的 FEYORA：请更新后重试。|このバックアップは新しい FEYORA のものです。更新してからお試しください。|더 최신 FEYORA의 백업입니다. 업데이트한 후 다시 시도하세요.|Bu yedek daha yeni bir FEYORA'dan: güncelleyip tekrar dene.|Ta kopia pochodzi z nowszej wersji FEYORA: zaktualizuj ją i spróbuj ponownie.
This file is not a FEYORA backup.|Este archivo no es una copia de FEYORA.|Ce fichier n'est pas une sauvegarde de FEYORA.|Diese Datei ist kein FEYORA-Backup.|Este arquivo não é um backup do FEYORA.|Этот файл не является копией FEYORA.|此文件不是 FEYORA 备份。|このファイルは FEYORA のバックアップではありません。|FEYORA 백업 파일이 아닙니다.|Bu dosya bir FEYORA yedeği değil.|Ten plik nie jest kopią FEYORA.
The SteamID must be the 17-digit number.|El SteamID debe ser el número de 17 cifras.|Le SteamID doit être le nombre à 17 chiffres.|Die SteamID muss die 17-stellige Zahl sein.|O SteamID deve ser o número de 17 dígitos.|SteamID — это число из 17 цифр.|SteamID 必须是 17 位数字。|SteamID は17桁の数字です。|SteamID는 17자리 숫자여야 합니다.|SteamID 17 haneli sayı olmalı.|SteamID musi być 17-cyfrową liczbą.
Enter your SteamID first and save it.|Introduce antes tu SteamID y guárdalo.|Saisissez d'abord votre SteamID et enregistrez-le.|Gib zuerst deine SteamID ein und speichere sie.|Informe antes seu SteamID e salve.|Сначала введите и сохраните SteamID.|请先输入并保存您的 SteamID。|先に SteamID を入力して保存してください。|먼저 SteamID를 입력하고 저장하세요.|Önce SteamID'ni girip kaydet.|Najpierw wpisz i zapisz swój SteamID.
The key is not valid, or the service does not answer.|La clave no es válida o el servicio no responde.|La clé n'est pas valide ou le service ne répond pas.|Der Schlüssel ist ungültig oder der Dienst antwortet nicht.|A chave não é válida ou o serviço não responde.|Ключ недействителен, или сервис не отвечает.|密钥无效或服务无响应。|キーが無効か、サービスが応答しません。|키가 올바르지 않거나 서비스가 응답하지 않습니다.|Anahtar geçersiz veya hizmet yanıt vermiyor.|Klucz jest nieprawidłowy lub usługa nie odpowiada.
This game cannot be started: its program was not found.|No se puede iniciar este juego: no se encuentra su programa.|Impossible de lancer ce jeu : son programme est introuvable.|Dieses Spiel kann nicht starten: Das Programm wurde nicht gefunden.|Não é possível iniciar este jogo: o programa não foi encontrado.|Игру нельзя запустить: её программа не найдена.|无法启动此游戏：未找到其程序。|このゲームは起動できません。プログラムが見つかりません。|이 게임을 시작할 수 없습니다. 프로그램을 찾을 수 없습니다.|Bu oyun başlatılamıyor: programı bulunamadı.|Nie można uruchomić tej gry: nie znaleziono jej programu.
FEYORA could not be updated: {reason}|No se ha podido actualizar FEYORA: {reason}|Impossible de mettre à jour FEYORA : {reason}|FEYORA konnte nicht aktualisiert werden: {reason}|Não foi possível atualizar o FEYORA: {reason}|Не удалось обновить FEYORA: {reason}|无法更新 FEYORA：{reason}|FEYORA を更新できませんでした: {reason}|FEYORA를 업데이트할 수 없습니다: {reason}|FEYORA güncellenemedi: {reason}|Nie udało się zaktualizować FEYORA: {reason}
the file does not match the official one|el archivo no coincide con el oficial|le fichier ne correspond pas à l'officiel|die Datei stimmt nicht mit der offiziellen überein|o arquivo não corresponde ao oficial|файл не совпадает с официальным|文件与官方版本不符|公式のファイルと一致しません|공식 파일과 일치하지 않습니다|dosya resmî olanla eşleşmiyor|plik nie zgadza się z oficjalnym
not in the official list|no está en la lista oficial|absent de la liste officielle|nicht in der offiziellen Liste|não está na lista oficial|нет в официальном списке|不在官方列表中|公式の一覧にありません|공식 목록에 없습니다|resmî listede yok|brak na oficjalnej liście
Flatpak: error {name}|Flatpak: error {name}|Flatpak : erreur {name}|Flatpak: Fehler {name}|Flatpak: erro {name}|Flatpak: ошибка {name}|Flatpak：错误 {name}|Flatpak: エラー {name}|Flatpak: 오류 {name}|Flatpak: hata {name}|Flatpak: błąd {name}
"""
