// Local UI sound effects and home ambience.
// Audio files are bundled with FEYORA so the launcher remains fully offline.
// Every style in static/sounds has the same cues, made by tools/build_sounds.py
// (tools/build_feyora_sounds.py for 'feyora'):
// their loudness is already balanced there, so no cue needs its own gain here.
const SOUND_STYLES = ['feyora', 'console', 'cinema', 'arcade', 'zen'];
const SOUND_CUES = ['move', 'step', 'edge', 'tab', 'select', 'back', 'open', 'close', 'on', 'off',
  'success', 'error', 'favorite', 'ready', 'launch'];
const semitones = (count) => 2 ** (count / 12);

class SoundFX {
  constructor() {
    this.enabled = true;
    this.foreground = true;
    this.volume = 0.7;
    this.idleFactor = 1;
    this.pan = 0;               // where the focused element is, -1 left to 1 right
    this.calls = 0;             // lets callers know whether an action already made a sound
    this.style = '';
    this.buffers = new Map();
    this.context = null;
    this.contextTimer = null;
    this.lastMove = 0;
    this.moveGain = 1;
    this.currentScene = 'silent';
    this.musicTrack = 'home-ambience';
    this.music = this._musicAudio(this.musicTrack);
    this.musicTarget = 0;
    this.musicFade = null;
    this.bootFinished = false;
    this.bootStarted = false;
    this.bootRequested = false;
    this.setStyle('feyora');
    this._unlocked = false;
    this._unlock = () => this.unlockMusic();
    document.addEventListener('pointerdown', this._unlock, { passive: true });
    document.addEventListener('keydown', this._unlock, { passive: true });
  }

  _url(cue) { return `/static/sounds/${this.style}/${cue}.wav`; }

  setStyle(style) {
    if (!SOUND_STYLES.includes(style)) style = 'feyora';
    if (style === this.style) return;
    this.style = style;
    this.buffers = new Map();
    if (this.context) this._loadBuffers();
    if (this.bootStarted) return;
    this.bootAudio = new Audio(this._url('boot'));
    this.bootAudio.preload = 'auto';
    this.bootAudio.addEventListener('canplay', () => {
      if (this.bootRequested) this.playEntrance();
    });
  }

  _musicAudio(track) {
    const audio = new Audio(`/static/music/${track === 'whales' ? 'whales-dolphins' : 'home-ambience'}.mp3`);
    audio.loop = true;
    audio.preload = 'auto';
    return audio;
  }

  setMusicTrack(track) {
    track = track === 'whales' ? 'whales' : 'home-ambience';
    if (track === this.musicTrack) return;
    const wasPlaying = !this.music.paused;
    const volume = this.music.volume;
    this.music.pause();
    this.musicTrack = track;
    this.music = this._musicAudio(track);
    this.music.volume = volume;
    if (wasPlaying && this._unlocked) this._setMusicPlaying(true);
  }

  // Web Audio starts a sound at once and can pitch and place it; <audio> stays as a fallback
  // for the moments when the browser keeps the context suspended.
  _wakeContext() {
    if (!this.context) {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) return;
      this.context = new Context({ latencyHint: 'interactive' });
      this._loadBuffers();
    }
    if (this.context.state !== 'running') this.context.resume().catch(() => {});
    // An idle context keeps the audio device busy: release it after a while.
    clearTimeout(this.contextTimer);
    this.contextTimer = setTimeout(() => this.context.suspend().catch(() => {}), 30000);
  }

  _loadBuffers() {
    const buffers = this.buffers;
    SOUND_CUES.forEach(async (cue) => {
      try {
        const data = await (await fetch(this._url(cue))).arrayBuffer();
        this.context.decodeAudioData(data, (buffer) => buffers.set(cue, buffer), () => {});
      } catch (e) { /* audio is optional */ }
    });
  }

  _play(cue, { gain = 1, rate = 1 } = {}) {
    this.calls++;
    if (!this.enabled || !this.foreground) return;
    const level = Math.max(0, Math.min(1, this.volume * gain));
    try {
      this._wakeContext();
      const buffer = this.buffers.get(cue);
      if (buffer && this.context.state === 'running') {
        const source = this.context.createBufferSource();
        const volume = this.context.createGain();
        source.buffer = buffer;
        source.playbackRate.value = rate;
        volume.gain.value = level;
        source.connect(volume);
        if (this.context.createStereoPanner) {
          const panner = this.context.createStereoPanner();
          panner.pan.value = Math.max(-0.4, Math.min(0.4, this.pan * 0.4));
          volume.connect(panner).connect(this.context.destination);
        } else volume.connect(this.context.destination);
        source.start();
        return;
      }
      const audio = new Audio(this._url(cue));
      audio.volume = level;
      audio.play().catch(() => {});
    } catch (e) { /* audio is optional */ }
  }

  // direction: -1 left/up, 1 right/down. Going back is a tone lower, still in key.
  playMove(direction = 1) {
    const now = performance.now();
    // Holding a direction repeats the cue: it steps back instead of hammering.
    this.moveGain = now - this.lastMove < 170 ? Math.max(0.5, this.moveGain * 0.88) : 1;
    this.lastMove = now;
    this._play('move', { gain: this.moveGain, rate: direction < 0 ? semitones(-2) : 1 });
  }
  playEdge() { this._play('edge'); }
  playStep(direction = 1) { this._play('step', { rate: direction < 0 ? semitones(-3) : 1 }); }
  playTab(direction = 1) { this._play('tab', { rate: direction < 0 ? semitones(-3) : 1 }); }
  playSelect() { this._play('select'); }
  playBack() { this._play('back'); }
  playOpen() { this._play('open'); }
  playClose() { this._play('close'); }
  playOn() { this._play('on'); }
  playOff() { this._play('off'); }
  playSuccess() { this._play('success'); }
  playError() { this._play('error'); }
  playFavorite() { this._play('favorite'); }
  playLaunch() { this._play('launch'); }
  playReady() { this._play('ready'); }
  playEntrance() {
    this.bootRequested = true;
    if (!this.enabled || !this.foreground || this.bootFinished || this.bootStarted) return;
    this.bootStarted = true;
    this._unlocked = true;
    try {
      const audio = this.bootAudio;
      audio.volume = this.volume;
      audio.play().then(() => {
        if (this.bootFinished) audio.pause();
      }).catch(() => { this.bootStarted = false; });
    } catch (e) { this.bootStarted = false; }
  }
  finishBootAudio() {
    this.bootFinished = true;
    this.bootAudio.pause();
  }

  unlockMusic() {
    if (this.bootRequested && !this.bootFinished) this.playEntrance();
    if (this._unlocked) return;
    this._unlocked = true;
    this.setMusicScene(this.currentScene);
  }

  _setMusicPlaying(playing) {
    if (!playing) { this.music.pause(); return; }
    this.music.play().catch(() => { this._unlocked = false; });
  }

  _fadeMusic(target) {
    target = Math.max(0, Math.min(1, target));
    this.musicTarget = target;
    clearInterval(this.musicFade);
    if (target > 0) this._setMusicPlaying(true);
    const start = this.music.volume;
    const started = performance.now();
    this.musicFade = setInterval(() => {
      const p = Math.min(1, (performance.now() - started) / 420);
      this.music.volume = start + (target - start) * p;
      if (p >= 1) {
        clearInterval(this.musicFade);
        this.musicFade = null;
        if (target === 0) this.music.pause();
      }
    }, 30);
  }

  // Home uses the user's volume; internal views soften it by 20%.
  setMusicScene(scene) {
    this.currentScene = scene;
    if (!this.enabled || !this.foreground) { this._fadeMusic(0); return; }
    const sceneGain = scene === 'home' ? 1 : (scene === 'settings' ? 0.8 : 0);
    this._fadeMusic(this.volume * sceneGain * this.idleFactor);
  }

  setForeground(active) {
    this.foreground = !!active;
    this.setMusicScene(this.currentScene);
    // While a game is in front nothing plays: leave the audio device to it, after the last tail.
    if (!active && this.context) {
      clearTimeout(this.contextTimer);
      this.contextTimer = setTimeout(() => this.context.suspend().catch(() => {}), 5500);
    }
  }

  setIdle(idle) {
    this.idleFactor = idle ? 0.35 : 1;
    this.setMusicScene(this.currentScene);
  }
}

window.SFX = new SoundFX();
