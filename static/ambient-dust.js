// Depth-layered dust carried by slow currents and illuminated by moving beams.
(() => {
  const host = document.getElementById('ambient-canvas');
  if (!host) return;

  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
  host.appendChild(canvas);
  const ctx = canvas.getContext('2d');
  if (!ctx) { canvas.remove(); return; }
  host.classList.add('independent-dust');

  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const rand = (min, max) => min + Math.random() * (max - min);
  const colors = ['132,234,242', '216,239,73', '255,255,255'];
  const sprites = colors.map(color => [0, 1, 2].map(depth => {
    const sprite = document.createElement('canvas');
    sprite.width = sprite.height = 128;
    const c = sprite.getContext('2d');
    const glow = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    glow.addColorStop(0, `rgba(${color},${.82 - depth * .14})`);
    glow.addColorStop(.55 - depth * .18, `rgba(${color},${.65 - depth * .2})`);
    glow.addColorStop(.78, `rgba(${color},.06)`);
    glow.addColorStop(1, `rgba(${color},0)`);
    c.fillStyle = glow;
    c.fillRect(0, 0, 128, 128);
    return sprite;
  }));

  let width = 0, height = 0, particles = [], frame = 0, last = 0;
  let time = 0;
  const phase = rand(0, Math.PI * 2);
  const reduced = () => motion.matches || document.documentElement.classList.contains('reduce-motion');

  function resize() {
    width = host.clientWidth;
    height = host.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const count = Math.min(110, Math.max(32, Math.round(width * height / 14500)));
    particles = Array.from({ length: count }, () => {
      const depth = Math.pow(Math.random(), 2.4);
      return {
      x: rand(0, width), y: rand(0, height),
      radius: (20 + depth * 50) * 96 / 72 / 2,
      depth, phase: rand(0, Math.PI * 2), rate: rand(.22, .58),
      vx: rand(-8, 8), vy: rand(-7, 7), alpha: .1,
      sprite: sprites[Math.floor(rand(0, colors.length))][Math.min(2, Math.floor(depth * 3))]
    }; });
    restart();
  }

  function draw(now) {
    frame = 0;
    const dt = last ? Math.min((now - last) / 1000, .05) : 0;
    last = now;
    ctx.clearRect(0, 0, width, height);
    const stationary = reduced();
    if (!stationary) time += dt;
    const beamA = .42 + Math.sin(time * .07 + phase) * .065;
    const beamB = .69 + Math.sin(time * .043 + phase * .7) * .05;
    host.style.setProperty('--dust-beam-a', `${beamA * 100}%`);
    host.style.setProperty('--dust-beam-b', `${beamB * 100}%`);
    for (const p of particles) {
      if (!stationary) {
        const x = p.x / Math.max(width, 1), y = p.y / Math.max(height, 1);
        const parallax = .65 + p.depth * 1.1;
        const tx = (8 + 7 * Math.sin(time * .19 + y * 5 + phase)
          + 4 * Math.sin(time * p.rate + p.phase)) * parallax;
        const ty = (-3 + 6 * Math.cos(time * .15 + x * 6 + phase)
          + 3 * Math.cos(time * p.rate * .81 + p.phase)) * parallax;
        const ease = 1 - Math.exp(-dt * .9);
        p.vx += (tx - p.vx) * ease;
        p.vy += (ty - p.vy) * ease;
        p.x += p.vx * dt * 2.4;
        p.y += p.vy * dt * 2.4;
        const pad = p.radius * 2;
        if (p.x < -pad) p.x = width + pad;
        if (p.x > width + pad) p.x = -pad;
        if (p.y < -pad) p.y = height + pad;
        if (p.y > height + pad) p.y = -pad;
      }
      // Same 118-degree projection and beam centers as the CSS light layer.
      const projection = (.883 * p.x + .469 * p.y) / Math.max(.883 * width + .469 * height, 1);
      const light = Math.exp(-Math.pow((projection - beamA) / .105, 2))
        + .7 * Math.exp(-Math.pow((projection - beamB) / .085, 2));
      const brightness = (.055 + Math.min(light, 1.4) * .28) * (1 - p.depth * .3);
      p.alpha += (brightness - p.alpha) * (stationary || !dt ? 1 : 1 - Math.exp(-dt * 2));
      ctx.globalAlpha = p.alpha;
      ctx.drawImage(p.sprite, p.x - p.radius, p.y - p.radius, p.radius * 2, p.radius * 2);
    }
    ctx.globalAlpha = 1;
    // Ferma anche dietro a un gioco: la finestra resta visibile ma perde il focus.
    if (!stationary && !document.hidden && document.hasFocus()) frame = requestAnimationFrame(draw);
  }

  function restart() {
    cancelAnimationFrame(frame);
    last = 0;
    if (!document.hidden) frame = requestAnimationFrame(draw);
  }

  new ResizeObserver(resize).observe(host);
  new MutationObserver(restart).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  motion.addEventListener('change', restart);
  document.addEventListener('visibilitychange', restart);
})();
