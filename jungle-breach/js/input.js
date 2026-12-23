// Keyboard, gamepad and touch all feed the same small state object.
const Input = {
  keys: {}, pad: {}, touch: { x: 0, y: 0, jump: false, fire: false }, autoFire: false, jumpQueued: false,
  map: {
    ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right', ArrowUp: 'up', KeyW: 'up', ArrowDown: 'down', KeyS: 'down',
    KeyJ: 'fire', KeyX: 'fire', KeyK: 'jump', KeyZ: 'jump', Space: 'jump', KeyL: 'lock', ShiftLeft: 'lock', ShiftRight: 'lock',
  },

  init(onCommand) {
    addEventListener('keydown', e => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.code === 'Escape' || e.code === 'KeyP') { if (!e.repeat) onCommand('pause'); return; }
      if (e.code === 'KeyM') { if (!e.repeat) onCommand('mute'); return; }
      const a = this.map[e.code];
      if (!a || !this.active) return; // menus keep normal keyboard behaviour
      e.preventDefault();
      if (a === 'jump' && !e.repeat) this.jumpQueued = true;
      this.keys[a] = true;
    });
    addEventListener('keyup', e => { const a = this.map[e.code]; if (a) this.keys[a] = false; });
    addEventListener('blur', () => { this.clear(); onCommand('blur'); });
    document.addEventListener('visibilitychange', () => { if (document.hidden) { this.clear(); onCommand('blur'); } });

    // Floating stick: anywhere on the left pad becomes the centre when touched.
    const zone = document.getElementById('stick'), knob = document.getElementById('knob');
    let id = null, ox = 0, oy = 0;
    const move = e => {
      const dx = e.clientX - ox, dy = e.clientY - oy, d = Math.hypot(dx, dy), t = this.touch;
      const k = Math.min(1, 38 / (d || 1));
      knob.style.transform = `translate(${dx * k}px,${dy * k}px)`;
      if (d < 12) { t.x = t.y = 0; return; }
      const oct = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * Math.PI / 4;
      t.x = Math.round(Math.cos(oct)); t.y = Math.round(Math.sin(oct));
    };
    zone.addEventListener('pointerdown', e => {
      e.preventDefault(); id = e.pointerId; zone.setPointerCapture(id);
      const r = zone.getBoundingClientRect(); ox = r.left + r.width / 2; oy = r.top + r.height / 2; move(e);
    });
    zone.addEventListener('pointermove', e => { if (e.pointerId === id) move(e); });
    const end = e => { if (e.pointerId === id) { id = null; this.touch.x = this.touch.y = 0; knob.style.transform = ''; } };
    zone.addEventListener('pointerup', end); zone.addEventListener('pointercancel', end);
    for (const name of ['jump', 'fire']) {
      const b = document.getElementById('t-' + name);
      b.addEventListener('pointerdown', e => { e.preventDefault(); b.setPointerCapture(e.pointerId); this.touch[name] = true; if (name === 'jump') this.jumpQueued = true; });
      for (const ev of ['pointerup', 'pointercancel']) b.addEventListener(ev, () => { this.touch[name] = false; });
    }
    document.addEventListener('contextmenu', e => { if (e.target.closest('#touch, canvas')) e.preventDefault(); });
  },

  clear() { this.keys = {}; this.touch.x = this.touch.y = 0; this.touch.jump = this.touch.fire = false; this.jumpQueued = false; },

  poll(onCommand) {
    let g = null;
    try { g = [...(navigator.getGamepads?.() || [])].find(p => p && p.connected); } catch { /* blocked by the frame */ }
    if (!g) { this.pad = {}; return; }
    const b = i => !!g.buttons[i]?.pressed, was = this.pad;
    this.pad = {
      left: b(14) || g.axes[0] < -0.45, right: b(15) || g.axes[0] > 0.45, up: b(12) || g.axes[1] < -0.45, down: b(13) || g.axes[1] > 0.45,
      jump: b(0), fire: b(2) || b(7), lock: b(4) || b(5), start: b(9),
    };
    if (this.pad.jump && !was.jump) this.jumpQueued = true;
    if (this.pad.start && !was.start) onCommand('pause');
  },

  read() {
    const k = this.keys, p = this.pad, t = this.touch, on = n => !!(k[n] || p[n]);
    const s = {
      x: Math.sign((on('right') ? 1 : 0) - (on('left') ? 1 : 0) + t.x), y: Math.sign((on('down') ? 1 : 0) - (on('up') ? 1 : 0) + t.y),
      jump: on('jump') || t.jump, fire: on('fire') || t.fire || this.autoFire, lock: on('lock'), jumpPressed: this.jumpQueued,
    };
    this.jumpQueued = false;
    return s;
  },
};
