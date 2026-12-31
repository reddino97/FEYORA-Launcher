using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using Windows.Data.Json;
using Windows.Storage;
using Windows.System;
using Windows.UI;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Automation;
using Windows.UI.Xaml.Controls;
using Windows.UI.Xaml.Input;
using Windows.UI.Xaml.Media;
using Windows.UI.Xaml.Media.Animation;
using Microsoft.Gaming.XboxGameBar;

namespace Feyora.GameBarWidget
{
 public sealed partial class WidgetPage : Page
 {
  readonly string[] categories = { "home", "scaling", "performance", "audio", "discord", "captures", "system" };
  readonly string[] labels = { "Home", "Scaling", "Prestazioni", "Audio", "Discord", "Catture", "Sistema" };
  readonly string[] icons = { "\uE80F", "\uE740", "\uE9D9", "\uE767", "\uE8D4", "\uE722", "\uE713" };
  readonly string[] subtitles = {
   "Riprendi il gioco o passa a un’altra finestra.", "Scegli il modello e controlla Magpie.",
   "Il tuo PC, in tempo reale.", "Volume di Windows e riproduzione Spotify.",
   "Amici online e presenza.", "Conserva i tuoi momenti di gioco.", "Il tuo spazio di gioco, a portata di mano." };
  readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
  readonly SemaphoreSlim writes = new SemaphoreSlim(1, 1);
  readonly Dictionary<string, TextBlock> fields = new Dictionary<string, TextBlock>();
  readonly Dictionary<string, Button> actions = new Dictionary<string, Button>();
  readonly List<Button> categoryButtons = new List<Button>();
  readonly List<StackPanel> categoryBodies = new List<StackPanel>();
  readonly List<TextBlock> categoryIndicators = new List<TextBlock>();
  readonly string session = Guid.NewGuid().ToString("N");
  StorageFolder folder;
  XboxGameBarWidget widget;
  StackPanel ContentPanel;
  JsonObject model = new JsonObject();
  long sequence;
  double closeSequence;
  DateTimeOffset forceCloseConfirmUntil = DateTimeOffset.MinValue;
  int category;
  bool expanded;
  bool updating, loaded, connected;
  DateTimeOffset lastRead = DateTimeOffset.MinValue, lastHeartbeat = DateTimeOffset.MinValue;
  DateTimeOffset receivedAt = DateTimeOffset.MinValue;
  string structure = "";
  StackPanel dynamicList;

  static SolidColorBrush Brush(byte r, byte g, byte b) => new SolidColorBrush(Color.FromArgb(255, r, g, b));
  static JsonObject Object(JsonObject obj, string key) => obj.ContainsKey(key) && obj[key].ValueType == JsonValueType.Object ? obj[key].GetObject() : new JsonObject();
  static JsonArray Array(JsonObject obj, string key) => obj.ContainsKey(key) && obj[key].ValueType == JsonValueType.Array ? obj[key].GetArray() : new JsonArray();
  static string Text(JsonObject obj, string key, string fallback = "") => obj.ContainsKey(key) && obj[key].ValueType == JsonValueType.String ? obj[key].GetString() : fallback;
  static bool Flag(JsonObject obj, string key) => obj.ContainsKey(key) && obj[key].ValueType == JsonValueType.Boolean && obj[key].GetBoolean();
  static double? Number(JsonObject obj, string key) => obj.ContainsKey(key) && obj[key].ValueType == JsonValueType.Number ? (double?)obj[key].GetNumber() : null;

  public WidgetPage()
  {
   InitializeComponent();
   ContentPanel = new StackPanel { Spacing = 10, Margin = new Thickness(10, 4, 0, 8) };
   ContentPanel.ChildrenTransitions = new TransitionCollection { new EntranceThemeTransition { IsStaggeringEnabled = true } };
   for (int i = 0; i < categories.Length; i++) {
    var index = i;
    var row = new Grid { ColumnSpacing = 10 };
    row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(28) });
    row.ColumnDefinitions.Add(new ColumnDefinition());
    row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
    row.Children.Add(new TextBlock { Text = icons[i], FontFamily = new FontFamily("Segoe MDL2 Assets"), FontSize = 17, VerticalAlignment = VerticalAlignment.Center });
    var heading = new StackPanel { Spacing = 3 };
    heading.Children.Add(new TextBlock { Text = labels[i], FontSize = 15, FontWeight = Windows.UI.Text.FontWeights.SemiBold });
    heading.Children.Add(new TextBlock { Text = subtitles[i], FontSize = 11, TextWrapping = TextWrapping.Wrap, Opacity = .8 });
    Grid.SetColumn(heading, 1); row.Children.Add(heading);
    var indicator = new TextBlock { Text = "\uE76C", FontFamily = new FontFamily("Segoe MDL2 Assets"), FontSize = 12, VerticalAlignment = VerticalAlignment.Center };
    Grid.SetColumn(indicator, 2); row.Children.Add(indicator);
    var button = new Button { Content = row, Tag = i, CornerRadius = new CornerRadius(12), MinHeight = 60, FontSize = 14, HorizontalContentAlignment = HorizontalAlignment.Stretch };
    AutomationProperties.SetName(button, labels[i]);
    button.Click += (s, e) => { if (index == category && expanded) CollapseCategory(); else SelectCategory(index); };
    categoryButtons.Add(button);
    categoryIndicators.Add(indicator);
    var body = new StackPanel();
    categoryBodies.Add(body);
    var section = new StackPanel { Spacing = 4 };
    section.Children.Add(button);
    section.Children.Add(body);
    Navigation.Children.Add(section);
   }
   SelectCategory(0);
   timer.Tick += Tick;
   Loaded += OnLoaded;
   Unloaded += OnUnloaded;
  }
  protected override void OnNavigatedTo(Windows.UI.Xaml.Navigation.NavigationEventArgs e)
  {
   widget = e.Parameter as XboxGameBarWidget;
   base.OnNavigatedTo(e);
  }
  async void OnLoaded(object sender, RoutedEventArgs e)
  {
   try {
    folder = await ApplicationData.Current.LocalFolder.CreateFolderAsync("FeyoraWidget", CreationCollisionOption.OpenIfExists);
    loaded = true;
    timer.Start();
    categoryButtons[category].Focus(FocusState.Programmatic);
   } catch (Exception ex) { ConnectionText.Text = "Collegamento non disponibile: " + ex.Message; }
  }
  async void OnUnloaded(object sender, RoutedEventArgs e)
  {
   loaded = false;
   timer.Stop();
   try { if (folder != null) await Heartbeat(false); } catch { }
  }
  async Task WriteAtomic(string name, string content)
  {
   await writes.WaitAsync();
   try {
    var file = await folder.CreateFileAsync(name + ".tmp", CreationCollisionOption.ReplaceExisting);
    await FileIO.WriteTextAsync(file, content);
    await file.RenameAsync(name, NameCollisionOption.ReplaceExisting);
   } finally { writes.Release(); }
  }
  Task Heartbeat(bool visible)
  {
   return WriteAtomic("heartbeat.json", new JsonObject {
    ["session"] = JsonValue.CreateStringValue(session), ["visible"] = JsonValue.CreateBooleanValue(visible),
    ["close"] = JsonValue.CreateNumberValue(closeSequence), ["category"] = JsonValue.CreateStringValue(categories[category])
   }.Stringify());
  }
  async void Tick(object sender, object e)
  {
   if (updating || !loaded || folder == null) return;
   updating = true;
   try {
    bool visible = widget?.Visible ?? Window.Current.Visible;
    if (DateTimeOffset.UtcNow - lastHeartbeat > TimeSpan.FromSeconds(1)) {
     await Heartbeat(visible);
     lastHeartbeat = DateTimeOffset.UtcNow;
    }
    if (forceCloseConfirmUntil != DateTimeOffset.MinValue && DateTimeOffset.UtcNow >= forceCloseConfirmUntil)
     ResetForceCloseConfirmation();
    if (!visible) return;
    ClockText.Text = DateTime.Now.ToString("HH:mm");
    var file = await folder.TryGetItemAsync("state.json") as StorageFile;
    if (file != null) {
     var properties = await file.GetBasicPropertiesAsync();
     if (properties.DateModified != lastRead) {
      string json;
      using (var stream = new FileStream(file.Path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
      using (var reader = new StreamReader(stream)) json = await reader.ReadToEndAsync();
      var state = JsonObject.Parse(json);
      if (Text(state, "session") == session && Number(state, "protocol") == 2) {
       model = state;
       lastRead = properties.DateModified;
       receivedAt = DateTimeOffset.UtcNow;
       connected = true;
       RefreshContent();
       var requestedClose = Number(state, "close") ?? 0;
       if (requestedClose > closeSequence) {
        closeSequence = requestedClose;
        if (widget != null) await widget.MinimizeAsync();
        await Heartbeat(false);
       }
      }
     }
    }
    var alive = await folder.TryGetItemAsync("host-alive.txt") as StorageFile;
    if (connected && alive != null && DateTimeOffset.UtcNow - (await alive.GetBasicPropertiesAsync()).DateModified < TimeSpan.FromSeconds(4))
     receivedAt = DateTimeOffset.UtcNow;
    if (DateTimeOffset.UtcNow - receivedAt > TimeSpan.FromSeconds(4)) connected = false;
    ConnectionPanel.Visibility = connected ? Visibility.Collapsed : Visibility.Visible;
    ConnectionText.Text = "Avvia FEYORA per collegare i servizi. L’HUD nativo può restare spento.";
    ContentPanel.IsHitTestVisible = connected;
    ContentPanel.Opacity = connected ? 1 : .45;
    if (!connected) foreach (var button in actions.Values) button.IsEnabled = false;
   } catch (Exception ex) {
    if (DateTimeOffset.UtcNow - receivedAt > TimeSpan.FromSeconds(4)) {
     connected = false;
     ContentPanel.IsHitTestVisible = false;
     foreach (var button in actions.Values) button.IsEnabled = false;
     ConnectionPanel.Visibility = Visibility.Visible;
     ConnectionText.Text = "Collegamento a FEYORA non disponibile: " + ex.Message;
    }
   } finally { updating = false; }
  }
  void SelectCategory(int index)
  {
   categoryBodies[category].Children.Clear();
   category = (index + categories.Length) % categories.Length;
   expanded = true;
   lastHeartbeat = DateTimeOffset.MinValue;
   categoryBodies[category].Children.Add(ContentPanel);
   ContentPanel.Visibility = Visibility.Visible;
   ContentPanel.Children.Clear(); fields.Clear(); actions.Clear(); structure = ""; dynamicList = null;
   BuildContent();
   RefreshContent();
   ContentPanel.Opacity = connected ? 1 : .45;
   UpdateNavigation();
   if (loaded) {
    categoryButtons[category].Focus(FocusState.Programmatic);
    categoryButtons[category].StartBringIntoView();
   }
  }
  void CollapseCategory()
  {
   // Move focus before hiding its containing panel.
   categoryButtons[category].Focus(FocusState.Programmatic);
   expanded = false;
   ContentPanel.Visibility = Visibility.Collapsed;
   UpdateNavigation();
   categoryButtons[category].StartBringIntoView();
  }
  void UpdateNavigation()
  {
   for (int i = 0; i < categoryButtons.Count; i++) {
    var tab = categoryButtons[i];
    bool open = expanded && i == category;
    tab.Background = open ? Brush(216,239,73) : Brush(18,62,64);
    tab.Foreground = open ? Brush(16,24,9) : Brush(242,247,250);
    categoryIndicators[i].Text = open ? "\uE70E" : "\uE70D";
    AutomationProperties.SetItemStatus(tab, open ? "Sezione aperta" : "Sezione chiusa");
    AutomationProperties.SetHelpText(tab, open ? "Premi per richiudere la sezione" : "Premi per mostrare i comandi");
   }
   NavigationHint.Text = expanded ? "A  Seleziona · B / Esc  Chiudi sezione" : "A  Apri sezione · B / Esc  Torna al gioco";
  }
  StackPanel Card(string title, string icon)
  {
   var panel = new StackPanel { Spacing = 10 };
   var header = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 10 };
   header.Children.Add(new TextBlock { Text = icon, FontFamily = new FontFamily("Segoe MDL2 Assets"), FontSize = 19, Foreground = Brush(216,239,73), VerticalAlignment = VerticalAlignment.Center });
   header.Children.Add(new TextBlock { Text = title, FontSize = 16, FontWeight = Windows.UI.Text.FontWeights.SemiBold, Foreground = Brush(242,247,250) });
   panel.Children.Add(header);
   ContentPanel.Children.Add(new Border { Background = (Brush)Resources["PanelAcrylic"], BorderBrush = Brush(15,54,55), BorderThickness = new Thickness(0), CornerRadius = new CornerRadius(20), Padding = new Thickness(14), Child = panel });
   return panel;
  }
  TextBlock Field(Panel parent, string key, string text = "", double size = 12)
  {
   var field = new TextBlock { Text = text, FontSize = size, Foreground = Brush(174,189,200), TextWrapping = TextWrapping.Wrap };
   fields[key] = field;
   parent.Children.Add(field);
   return field;
  }
  Button Action(Panel parent, string label, string action, string icon = "\uE76C", bool primary = false)
  {
   var row = new Grid { ColumnSpacing = 10, HorizontalAlignment = HorizontalAlignment.Stretch };
   row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(20) });
   row.ColumnDefinitions.Add(new ColumnDefinition());
   row.Children.Add(new TextBlock { Text = icon, FontFamily = new FontFamily("Segoe MDL2 Assets"), VerticalAlignment = VerticalAlignment.Center });
   var caption = new TextBlock { Text = label, TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center };
   Grid.SetColumn(caption, 1); row.Children.Add(caption);
   var button = new Button { Content = row, Tag = action, HorizontalContentAlignment = HorizontalAlignment.Stretch };
   AutomationProperties.SetName(button, label);
   if (primary) { button.Background = Brush(216,239,73); button.Foreground = Brush(16,24,9); }
   button.Click += Action_Click;
   actions[action] = button;
   parent.Children.Add(button);
   return button;
  }
  void BuildContent()
  {
   StackPanel panel;
   switch (category) {
    case 0:
     panel = Card("In gioco", icons[0]);
     Field(panel, "target", "La tua sessione", 14);
     Action(panel, "Riprendi il gioco", "close", "\uE768", true);
     var forceClose = Action(panel, "Forza chiusura app in corso", "force_close", "\uE74D");
     forceClose.Background = Brush(82, 34, 41);
     forceClose.Foreground = Brush(255, 230, 232);
     Action(panel, "Apri il launcher", "launcher", "\uE80F");
     panel = Card("Finestre aperte", "\uE8A7");
     Action(panel, "Aggiorna finestre", "window_switcher", "\uE72C");
     dynamicList = new StackPanel { Spacing = 6 }; panel.Children.Add(dynamicList);
     break;
    case 1:
     panel = Card("Magpie", icons[1]);
     Field(panel, "magpieStatus", "Verifica disponibilità…");
     Action(panel, "Avvia / ferma scaling", "magpie_toggle", icons[1], true);
     Action(panel, "Ricorda questo gioco", "magpie_remember", "\uE735");
     panel = Card("Modello di scaling", "\uE8F1");
     dynamicList = new StackPanel { Spacing = 6 }; panel.Children.Add(dynamicList);
     panel = Card("Strumenti", "\uE713");
     Action(panel, "Apri Magpie", "magpie_open", "\uE8A7");
     Action(panel, "Installa Magpie", "magpie_install", "\uE896");
     Action(panel, "Informazioni su Magpie", "magpie_info", "\uE946");
     Field(panel, "scalingHint", "Magpie gestisce lo scaling. Frame Generation non supportata.");
     break;
    case 2:
     panel = Card("Monitoraggio live", icons[2]);
     var metrics = new Grid { ColumnSpacing = 10, RowSpacing = 10 };
     metrics.ColumnDefinitions.Add(new ColumnDefinition()); metrics.ColumnDefinitions.Add(new ColumnDefinition());
     for (int row = 0; row < 3; row++) metrics.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
     string[] names = { "FPS", "1% LOW", "CPU", "GPU", "RAM", "VRAM" };
     for (int i = 0; i < names.Length; i++) {
      var tile = new StackPanel { Spacing = 4 };
      tile.Children.Add(new TextBlock { Text = names[i], FontSize = 10, Foreground = Brush(174,189,200) });
      var value = Field(tile, names[i], "N/D", 21); value.Foreground = Brush(216,239,73);
      var border = new Border { Background = (Brush)Resources["CardAcrylic"], CornerRadius = new CornerRadius(14), Padding = new Thickness(12), Child = tile };
      Grid.SetRow(border, i / 2); Grid.SetColumn(border, i % 2); metrics.Children.Add(border);
     }
     panel.Children.Add(metrics);
     Field(panel, "performanceStatus", "In attesa dei sensori");
     panel = Card("Durante il gioco", "\uE7F4");
     Action(panel, "Mostra / nascondi OSD", "performance_osd", icons[2]);
     Field(panel, "osdStatus", "OSD disattivato");
     Action(panel, "Sposta angolo OSD", "performance_osd_position", "\uE8B7");
     Field(panel, "osdPosition", "Angolo: alto sinistra");
     Action(panel, "Installa PresentMon", "presentmon_install", "\uE896");
     Action(panel, "Gestione attività", "taskmgr", "\uE9D9");
     break;
    case 3:
     panel = Card("Volume di sistema", icons[3]);
     var volume = new Grid { ColumnSpacing = 6 };
     for (int i = 0; i < 3; i++) volume.ColumnDefinitions.Add(new ColumnDefinition());
     var minus = Action(volume, "−", "volume_down", "\uE993"); Grid.SetColumn(minus, 0);
     var mute = Action(volume, "Muto", "volume_mute", "\uE74F"); Grid.SetColumn(mute, 1);
     var plus = Action(volume, "+", "volume_up", "\uE767"); Grid.SetColumn(plus, 2);
     panel.Children.Add(volume);
     Action(panel, "Mixer applicazioni", "sndvol", "\uE9E9");
     Action(panel, "Dispositivi e microfono", "audio_settings", "\uE713");
     panel = Card("Spotify", "\uE8D6");
     Field(panel, "spotifyHint", "Controlla la riproduzione senza uscire dal gioco.");
     var playback = new Grid { ColumnSpacing = 6 };
     for (int i = 0; i < 3; i++) playback.ColumnDefinitions.Add(new ColumnDefinition());
     Grid.SetColumn(Action(playback, "", "spotify_prev", "\uE892"), 0);
     Grid.SetColumn(Action(playback, "", "spotify_toggle", "\uE768", true), 1);
     Grid.SetColumn(Action(playback, "", "spotify_next", "\uE893"), 2);
     AutomationProperties.SetName(actions["spotify_prev"], "Spotify: precedente");
     AutomationProperties.SetName(actions["spotify_toggle"], "Spotify: play o pausa");
     AutomationProperties.SetName(actions["spotify_next"], "Spotify: successivo");
     panel.Children.Add(playback);
     break;
    case 4:
     panel = Card("Il tuo account", icons[4]);
     Field(panel, "discordStatus", "Collega il tuo account");
     Action(panel, "Collega Discord", "discord_connect", "\uE774", true);
     Action(panel, "Aggiorna amici", "discord_refresh", "\uE72C");
     panel = Card("Amici online", "\uE716");
     dynamicList = new StackPanel { Spacing = 8 }; panel.Children.Add(dynamicList);
     panel = Card("Conversazioni", "\uE8F2");
     Field(panel, "discordHint", "Chat e canali vocali si aprono nell’app Discord.");
     Action(panel, "Apri Discord", "discord_open", "\uE8A7");
     break;
    case 5:
     panel = Card("Cattura un momento", icons[5]);
     Field(panel, "captureHint", "Seleziona un’area con lo strumento di cattura di Windows.");
     Action(panel, "Cattura schermo", "snip", icons[5], true);
     panel = Card("Le tue immagini", "\uE8B7");
     Action(panel, "Apri cartella Screenshot", "screenshots", "\uE8B7");
     break;
    default:
     panel = Card("FEYORA", "\uE80F");
     Action(panel, "Apri il launcher", "launcher", "\uE80F", true);
     panel = Card("Windows", "\uE713");
     Action(panel, "Impostazioni Game Bar", "gamebar_settings", "\uE713");
     Action(panel, "Impostazioni audio", "audio_settings", "\uE767");
     panel = Card("Output schermo", "\uE7F4");
     Field(panel, "displayStatus", "Rilevamento delle modalità supportate…");
     Field(panel, "displayHint", "Scegli una modalità dichiarata dal monitor. Nessuno zoom: proporzioni originali e scala Windows invariata.");
     dynamicList = new StackPanel { Spacing = 6 }; panel.Children.Add(dynamicList);
     panel = Card("FEYORA e sistema", "\uE80F");
     Field(panel, "systemHint", "FEYORA si adatta allo spazio disponibile, con layout proporzionato e minimo consigliato di 720p. Per tenere il widget sullo schermo usa la puntina di Game Bar.");
     break;
   }
  }
  void SetField(string key, string text) { if (fields.ContainsKey(key)) fields[key].Text = text; }
  string Metric(JsonObject data, string key, string suffix = "") => Number(data, key)?.ToString("0", CultureInfo.CurrentCulture) + (Number(data, key).HasValue ? suffix : "N/D");
  string Memory(JsonObject data, string key, double divisor) => Number(data, key).HasValue ? (Number(data, key).Value / divisor).ToString("0.0") + " GB" : "N/D";
  void RefreshContent()
  {
   StatusText.Text = Text(model, "status", "In attesa del launcher");
   SetField("target", Text(model, "target", "Nessun gioco selezionato"));
   var magpie = Object(model, "magpie");
   SetField("magpieStatus", Text(magpie, "status", "Verifica disponibilità…"));
   if (actions.ContainsKey("magpie_remember")) SetActionCaption(actions["magpie_remember"], Flag(model, "magpie_remembered") ? "Gioco ricordato · Magpie automatico" : "Ricorda questo gioco");
   var data = Object(model, "performance");
   SetField("FPS", Metric(data, "fps")); SetField("1% LOW", Metric(data, "one_percent_low"));
   SetField("CPU", Metric(data, "cpu_percent", "%")); SetField("GPU", Metric(data, "gpu_percent", "%"));
   SetField("RAM", Memory(data, "ram_used", 1073741824)); SetField("VRAM", Memory(data, "vram_used_mb", 1024));
   SetField("performanceStatus", Text(data, "status", "Seleziona questa sezione per avviare i sensori."));
   SetField("osdStatus", Flag(model, "osd") ? "OSD attivo sopra il gioco" : "OSD disattivato");
   SetField("osdPosition", "Angolo: " + Text(model, "osd_position", "alto sinistra"));
   var display = Object(model, "display");
   SetField("displayStatus", Number(display, "width").HasValue
    ? "Risoluzione attuale: " + Number(display, "width")?.ToString("0") + " × " + Number(display, "height")?.ToString("0")
    : Text(display, "error", "Rilevamento delle modalità supportate…"));
   var discord = Object(model, "discord");
   SetField("discordStatus", Flag(discord, "connected") ? "Account collegato" : Text(discord, "error", Text(discord, "status", "Collega Discord")));
   if (actions.ContainsKey("magpie_install")) actions["magpie_install"].Visibility = Flag(magpie, "installed") ? Visibility.Collapsed : Visibility.Visible;
   if (actions.ContainsKey("presentmon_install")) actions["presentmon_install"].Visibility = Flag(data, "presentmon_installed") ? Visibility.Collapsed : Visibility.Visible;
   if (dynamicList != null) {
    var items = category == 0 ? Array(model, "windows") : category == 1 ? Array(magpie, "modes") : category == 6 ? Array(display, "options") : Array(discord, "friends");
    var signature = items.Stringify() + (category == 1 ? (Number(magpie, "current") ?? -1).ToString() : category == 6 ? (Number(display, "width") ?? 0).ToString() + "x" + (Number(display, "height") ?? 0).ToString() : "");
    if (signature != structure) {
     var focusedAction = (FocusManager.GetFocusedElement() as Button)?.Tag as string;
     var expired = new List<string>();
     foreach (var key in actions.Keys) if (key.StartsWith("switch_window:") || key.StartsWith("magpie_mode:") || key.StartsWith("display_mode:")) expired.Add(key);
     foreach (var key in expired) actions.Remove(key);
     structure = signature; dynamicList.Children.Clear();
     if (items.Count == 0) dynamicList.Children.Add(new TextBlock { Text = category == 0 ? "Nessuna finestra disponibile" : category == 1 ? "Installa o configura Magpie per vedere i modelli." : category == 6 ? "Il monitor non dichiara modalità 720p, 1080p o 4K utilizzabili." : "Nessun amico online al momento.", Foreground = Brush(174,189,200), TextWrapping = TextWrapping.Wrap });
     for (int i = 0; i < items.Count; i++) {
      if (category == 0) {
       var item = items[i].GetObject(); Action(dynamicList, Text(item, "title"), "switch_window:" + Text(item, "id"), "\uE8A7");
      } else if (category == 1) {
       bool selected = i == Number(magpie, "current");
       Action(dynamicList, items[i].GetString() + (selected ? " · attivo" : ""), "magpie_mode:" + i, selected ? "\uE73E" : "\uE739", selected);
      } else if (category == 6) {
       var option = items[i].GetObject();
       bool selected = Flag(option, "current");
       Action(dynamicList, Text(option, "label") + (selected ? " · attuale" : ""), "display_mode:" + Text(option, "id"), selected ? "\uE73E" : "\uE739", selected);
      } else {
       var friend = items[i].GetObject();
       var row = new StackPanel { Spacing = 2 };
       row.Children.Add(new TextBlock { Text = Text(friend, "name", "Amico Discord"), FontSize = 14, Foreground = Brush(242,247,250) });
       row.Children.Add(new TextBlock { Text = Text(friend, "status", "Online").Replace("OnlinePlayingGame", "In gioco"), FontSize = 11, Foreground = Brush(216,239,73) });
       dynamicList.Children.Add(new Border { Padding = new Thickness(12), Background = (Brush)Resources["CardAcrylic"], CornerRadius = new CornerRadius(12), Child = row });
      }
     }
     if (focusedAction != null && actions.ContainsKey(focusedAction)) actions[focusedAction].Focus(FocusState.Keyboard);
    }
   }
   var busy = Array(model, "busy");
   var pending = new HashSet<string>(); foreach (var item in busy) pending.Add(item.GetString());
   foreach (var item in actions) item.Value.IsEnabled = connected && !pending.Contains(item.Key);
   if (actions.ContainsKey("force_close"))
    actions["force_close"].IsEnabled = connected && !pending.Contains("force_close") && Number(model, "target_pid").HasValue;
  }
  async Task Send(string action)
  {
   if (!connected || folder == null || widget?.Visible == false) return;
   var current = ++sequence;
   var command = new JsonObject { ["session"] = JsonValue.CreateStringValue(session),
    ["sequence"] = JsonValue.CreateNumberValue(current), ["kind"] = JsonValue.CreateStringValue("action"), ["value"] = JsonValue.CreateStringValue(action) };
   try { await WriteAtomic("command-" + current.ToString("D12") + ".json", command.Stringify()); }
   catch (Exception ex) { StatusText.Text = ex.Message; }
  }
  async void Action_Click(object sender, RoutedEventArgs e)
  {
   var button = (Button)sender;
   var action = (string)button.Tag;
   if (action == "force_close") {
    if (DateTimeOffset.UtcNow >= forceCloseConfirmUntil) {
     forceCloseConfirmUntil = DateTimeOffset.UtcNow.AddSeconds(5);
     SetActionCaption(button, "Premi di nuovo per confermare");
     StatusText.Text = "La chiusura forzata può far perdere i progressi non salvati.";
     return;
    }
    forceCloseConfirmUntil = DateTimeOffset.MinValue;
    SetActionCaption(button, "Forza chiusura app in corso");
    StatusText.Text = "Chiusura forzata in corso…";
   }
   await Send(action);
  }
  void SetActionCaption(Button button, string text)
  {
   var row = button.Content as Grid;
   if (row != null && row.Children.Count > 1 && row.Children[1] is TextBlock caption) caption.Text = text;
  }
  void ResetForceCloseConfirmation()
  {
   forceCloseConfirmUntil = DateTimeOffset.MinValue;
   if (actions.ContainsKey("force_close")) SetActionCaption(actions["force_close"], "Forza chiusura app in corso");
  }
  async void Page_KeyDown(object sender, KeyRoutedEventArgs e)
  {
   var focusedHeader = categoryButtons.IndexOf(FocusManager.GetFocusedElement() as Button);
   var currentSection = focusedHeader >= 0 ? focusedHeader : category;
   if (e.Key == VirtualKey.GamepadLeftShoulder || e.Key == VirtualKey.PageUp) { e.Handled = true; SelectCategory(currentSection - 1); }
   else if (e.Key == VirtualKey.GamepadRightShoulder || e.Key == VirtualKey.PageDown) { e.Handled = true; SelectCategory(currentSection + 1); }
   else if (e.Key == VirtualKey.GamepadB || e.Key == VirtualKey.Escape) {
    e.Handled = true;
    if (expanded) CollapseCategory();
    else if (connected) await Send("close");
    else if (widget != null) await widget.MinimizeAsync();
   }
  }
  async void Launch_Click(object sender, RoutedEventArgs e)
  {
   try {
    if (!await Launcher.LaunchUriAsync(new Uri("feyora-hud://action/launcher")))
     ConnectionText.Text = "Apri FEYORA dal menu Start.";
   } catch (Exception ex) { ConnectionText.Text = ex.Message; }
  }
 }
}
