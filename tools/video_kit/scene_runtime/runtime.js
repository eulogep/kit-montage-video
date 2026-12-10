/* Video Kit — runtime de scène déterministe (P10).
   Contrat : l'image à l'instant t ne dépend QUE de (t, paramètres de scène, assets, graine).
   Aucun timer, aucune horloge, aucun réseau, aucun Math.random : rendre deux fois la même image donne les mêmes
   pixels. Le rendu image par image est piloté de l'extérieur (scene_render.py) via VK.frame(i).

   Une scène appelle :
     VK.scene({ duration, fps, background, words, audio, draw(ctx, t, api) })
   - words : { cle: [{mot, debut, fin}] } (horodatage des mots d'une réplique, base de temps de la réplique)
   - audio : [{ id, debut, fichier }] ; le moteur injecte l'enveloppe de chaque piste (VK._env[id], 1 valeur/image)
   - api   : primitives de mise en scène (motion grammar, caméra, texte, événements) — voir plus bas.
   Les personnages d'une chaîne sont un module privé facultatif chargé avant la scène (ex. drawCharacter global). */
(function () {
  'use strict';
  const VK = (window.VK = window.VK || {});
  const W = 1920, H = 1080;
  VK.W = W; VK.H = H;
  VK._env = VK._env || {};
  VK.events = [];

  // ---------------------------------------------------------------- courbes (slow in / slow out…)
  const E = {
    linear: x => x,
    inCubic: x => x * x * x,
    outCubic: x => 1 - Math.pow(1 - x, 3),
    inOutCubic: x => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
    inOutSine: x => -(Math.cos(Math.PI * x) - 1) / 2,
    // bornes exactes : outBack(0) valait 2,2e-16 > 0 et les gardes « p <= 0 » laissaient dessiner un élément à l'échelle ~0
    outBack: x => { if (x <= 0) return 0; if (x >= 1) return 1; const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); },
    outElastic: x => (x === 0 || x === 1 ? x : Math.pow(2, -10 * x) * Math.sin((x * 10 - 0.75) * (2 * Math.PI) / 3) + 1)
  };
  const cl = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const mix = (a, b, p) => a + (b - a) * p;
  /** progression 0→1 entre t0 et t1 (anticipation/retombée via la courbe) */
  const tw = (t, t0, t1, ease = 'inOutCubic') => (E[ease] || E.linear)(cl((t - t0) / Math.max(1e-6, t1 - t0)));
  /** générateur pseudo-aléatoire à graine (mulberry32) : reproductible */
  function rng(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  /** valeur interpolée entre images clés [{t, …valeurs}] */
  function keys(t, list, ease = 'inOutCubic') {
    if (t <= list[0].t) return Object.assign({}, list[0]);
    for (let i = 0; i < list.length - 1; i++) {
      const a = list[i], b = list[i + 1];
      if (t <= b.t) {
        const p = tw(t, a.t, b.t, b.ease || ease), o = {};
        for (const k of Object.keys(b)) if (k !== 't' && k !== 'ease') o[k] = typeof b[k] === 'number' ? mix(a[k], b[k], p) : b[k];
        return o;
      }
    }
    return Object.assign({}, list[list.length - 1]);
  }

  // ---------------------------------------------------------------- dessin
  function rrect(ctx, x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function star(ctx, x, y, r, fill, stroke) {
    ctx.beginPath();
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.45 : r;
      ctx.lineTo(x + Math.cos(a) * rr, y + Math.sin(a) * rr);
    }
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = r * 0.12; ctx.stroke(); }
  }
  const FONT = '"Avenir Next", "Helvetica Neue", Arial, sans-serif';
  function text(ctx, s, x, y, o = {}) {
    ctx.save();
    ctx.font = `${o.weight || 700} ${o.size || 48}px ${o.font || FONT}`;
    ctx.fillStyle = o.color || '#1B2A4A';
    ctx.textAlign = o.align || 'center'; ctx.textBaseline = o.baseline || 'middle';
    if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
    ctx.fillText(s, x, y);
    if (VK._els && !o.nomark) {
      const sz = o.size || 48, tw_ = ctx.measureText(s).width, al = ctx.textAlign;
      const x0 = al === 'center' ? x - tw_ / 2 : (al === 'right' || al === 'end' ? x - tw_ : x);
      const y0 = ctx.textBaseline === 'middle' ? y - sz * 0.6 : (ctx.textBaseline === 'top' ? y : y - sz);
      mark(ctx, 'texte', x0, y0, tw_, sz * 1.2, { label: o.label || s.slice(0, 24), size: sz, deco: o.deco, ghost: o.ghost, focus: o.focus });
    }
    ctx.restore();
  }
  /** sous-titre dans la zone de sécurité basse (jamais sous un élément clé : la scène réserve cette bande) */
  function subtitle(ctx, s, o = {}) {
    if (!s) return;
    ctx.save();
    ctx.font = `600 ${o.size || 40}px ${FONT}`;
    const words = s.split(' '), lines = [], maxW = W * 0.62;
    let cur = '';
    for (const w of words) { const n = cur ? cur + ' ' + w : w; if (ctx.measureText(n).width > maxW && cur) { lines.push(cur); cur = w; } else cur = n; }
    if (cur) lines.push(cur);
    const lh = (o.size || 40) * 1.3, h = lines.length * lh + 28, y0 = H - 70 - h;
    const w = Math.max(...lines.map(l => ctx.measureText(l).width)) + 56;
    ctx.globalAlpha = o.alpha === undefined ? 1 : o.alpha;
    ctx.fillStyle = o.bg || 'rgba(27,42,74,0.88)'; rrect(ctx, (W - w) / 2, y0, w, h, 18); ctx.fill();
    ctx.fillStyle = o.color || '#FFF4D6'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    lines.forEach((l, i) => ctx.fillText(l, W / 2, y0 + 14 + lh * (i + 0.5)));
    ctx.restore();
    VK._subtitleBox = { x: (W - w) / 2, y: y0, w, h };
    if (VK._els) VK._els.push({ kind: 'sous-titre', label: 'sous-titre', x: (W - w) / 2, y: y0, w, h, alpha: 1, seq: _seq++, shot: 'overlay' });
  }
  /** caméra : transforme le monde (x, y = point visé, zoom) ; tout ce qui est dessiné ensuite la suit */
  function camera(ctx, c) {
    ctx.translate(W / 2, H / 2); ctx.scale(c.zoom || 1, c.zoom || 1); ctx.translate(-(c.x === undefined ? W / 2 : c.x), -(c.y === undefined ? H / 2 : c.y));
  }

  // ---------------------------------------------------------------- caméra : grammaire de plans
  /* Un plan est une échelle + un point visé. La caméra ne bouge que pour une intention (installer, suivre,
     resserrer sur une idée, révéler) : les mouvements sont des images clés explicites, jamais du bruit. */
  const SHOTS = { 'tres-large': 0.86, large: 1.0, moyen: 1.32, 'gros-plan': 1.9, insert: 2.3, 'tres-gros-plan': 2.8 };
  /** cadre clampé : quand zoom ≥ 1, l'image ne sort jamais du décor (pas de bord vide) */
  function frameCam(c) {
    const z = c.zoom || 1;
    if (z < 1) return { x: W / 2 + (c.x - W / 2) * 0, y: H / 2, zoom: z };
    const hw = W / 2 / z, hh = H / 2 / z;
    return { x: cl(c.x, hw, W - hw), y: cl(c.y, hh, H - hh), zoom: z };
  }
  /** plan nommé sur une cible {x, y} ; `headroom` remonte le cadre pour laisser de l'air au-dessus d'un visage */
  function shot(type, target, o = {}) {
    const z = (SHOTS[type] || type || 1) * (o.scale || 1);
    const tg = target || { x: W / 2, y: H / 2 };
    return frameCam({ x: tg.x + (o.dx || 0), y: tg.y - (o.headroom || 0) + (o.dy || 0), zoom: z });
  }
  /** plan cadré sur un **sujet** (anc = {x, y, R} rendu par le dessin du personnage) et non sur un point :
      l'échelle vient de la taille de la tête et le visage est placé sous le tiers haut (air au-dessus). */
  const HEAD_RATIO = { 'tres-gros-plan': 0.62, 'gros-plan': 0.42, moyen: 0.27, large: 0 };
  function shotOn(type, anc, o = {}) {
    const r = HEAD_RATIO[type];
    if (!r) return frameCam({ x: W / 2, y: H / 2, zoom: 1 });
    const z = Math.max(1, (r * H) / (2 * anc.R)) * (o.scale || 1);
    const yFace = o.yFace || 0.46;                       // hauteur du centre du visage à l'écran (fraction)
    return frameCam({ x: anc.x + (o.dx || 0), y: anc.y + (0.5 - yFace) * H / z, zoom: z });
  }
  /** trajectoire de caméra : [{t, shot|zoom, x, y, ease}] → caméra interpolée (zoom en échelle log : vitesse perçue constante) */
  function camPath(t, list) {
    const pts = list.map(k => {
      const c = k.on ? shotOn(k.shot || 'gros-plan', k.on, k)
        : (k.shot ? shot(k.shot, { x: k.x, y: k.y }, k) : frameCam({ x: k.x, y: k.y, zoom: k.zoom || 1 }));
      return { t: k.t, x: c.x, y: c.y, lz: Math.log(c.zoom), ease: k.ease };
    });
    const v = keys(t, pts);
    return frameCam({ x: v.x, y: v.y, zoom: Math.exp(v.lz) });
  }
  /** parallaxe : un plan de profondeur `depth` (0 = collé à l'écran, 1 = monde, > 1 = premier plan) */
  function parallax(ctx, cam, depth, draw) {
    ctx.save();
    const z = Math.pow(cam.zoom || 1, depth);
    ctx.translate(W / 2, H / 2); ctx.scale(z, z);
    ctx.translate(-(W / 2 + ((cam.x === undefined ? W / 2 : cam.x) - W / 2) * depth),
                  -(H / 2 + ((cam.y === undefined ? H / 2 : cam.y) - H / 2) * depth));
    draw(ctx);
    ctx.restore();
  }

  // ---------------------------------------------------------------- jeu des personnages (acting)
  /** anticipation → action → retombée : -a avant t0, dépassement puis 1 (principe d'animation classique) */
  function antic(t, t0, dur = 0.45, a = 0.18) {
    if (t <= t0 - dur * 0.35) return 0;
    if (t < t0) return -a * Math.sin(((t - (t0 - dur * 0.35)) / (dur * 0.35)) * Math.PI / 2);
    return E.outBack(cl((t - t0) / dur));
  }
  /** pulsation de réaction 0→1→0 (sursaut, hochement, choc) */
  function pulse(t, t0, dur = 0.4) {
    const x = (t - t0) / dur;
    return x <= 0 || x >= 1 ? 0 : Math.sin(x * Math.PI) * (1 - x * 0.3);
  }
  /** regard horizontal d'un personnage vers une cible (-1 … 1) */
  function gaze(fromX, toX, range = 320) { return cl((toX - fromX) / range, -1, 1); }
  /** transforme autour d'un pivot (les pieds) : penché, écrasé/étiré, sauté ; puis dessine */
  function act(ctx, pivot, o, draw) {
    ctx.save();
    ctx.translate(pivot.x + (o.dx || 0), pivot.y + (o.dy || 0));
    ctx.rotate(o.lean || 0);
    ctx.scale(o.sx || 1, o.sy || 1);
    ctx.translate(-pivot.x, -pivot.y);
    const r = draw(ctx);
    ctx.restore();
    return r;
  }

  // ---------------------------------------------------------------- carnet : encre et écriture
  /** trace une polyligne jusqu'à la proportion p (0–1) de sa longueur */
  function ink(ctx, pts, p, o = {}) {
    if (p <= 0 || pts.length < 2) return;
    const seg = [];
    let L = 0;
    for (let i = 1; i < pts.length; i++) { const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); seg.push(d); L += d; }
    let left = L * cl(p);
    ctx.save();
    ctx.strokeStyle = o.color || '#1B2A4A'; ctx.lineWidth = o.width || 6; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
    ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length && left > 0; i++) {
      const k = Math.min(1, left / seg[i - 1]);
      ctx.lineTo(mix(pts[i - 1][0], pts[i][0], k), mix(pts[i - 1][1], pts[i][1], k));
      left -= seg[i - 1];
    }
    ctx.stroke(); ctx.restore();
  }
  /** texte écrit progressivement (révélation de gauche à droite, p = 0–1) */
  function write(ctx, s, x, y, p, o = {}) {
    if (p <= 0) return;
    ctx.save();
    ctx.font = `${o.weight || 700} ${o.size || 48}px ${o.font || FONT}`;
    const w = ctx.measureText(s).width, x0 = o.align === 'center' ? x - w / 2 : x;
    ctx.beginPath(); ctx.rect(x0 - 4, y - (o.size || 48), (w + 8) * cl(p), (o.size || 48) * 2); ctx.clip();
    ctx.fillStyle = o.color || '#1B2A4A'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
    if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
    ctx.fillText(s, x0, y);
    ctx.restore();
    if (VK._els && !o.nomark) {
      ctx.save(); if (o.alpha !== undefined) ctx.globalAlpha *= o.alpha;
      const sz = o.size || 48;
      mark(ctx, 'texte', x0, y - sz * 0.6, w, sz * 1.2, { label: o.label || s.slice(0, 24), size: sz, deco: o.deco, ghost: o.ghost, focus: o.focus });
      ctx.restore();
    }
  }

  // ---------------------------------------------------------------- intelligence spatiale
  /* Chaque élément relevé l'est en coordonnées d'ÉCRAN : la matrice courante du canvas (caméra, jeu, zoom) est
     appliquée à sa boîte. Un élément bien placé dans le décor mais coupé par le cadrage est donc vu coupé. */
  let _seq = 0, _shotId = null, _inTrans = false;
  function mark(ctx, kind, x, y, w, h, o = {}) {
    if (!VK._els) return;
    const m = ctx.getTransform();
    const pts = [[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([px, py]) => [m.a * px + m.c * py + m.e, m.b * px + m.d * py + m.f]);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const sc = Math.hypot(m.a, m.b);
    const bx = Math.min(...xs), by = Math.min(...ys);
    VK._els.push({ kind, label: o.label || kind, x: bx, y: by, w: Math.max(...xs) - bx, h: Math.max(...ys) - by,
      alpha: ctx.globalAlpha * (o.alpha === undefined ? 1 : o.alpha), seq: _seq++, shot: _shotId, trans: _inTrans,
      size: o.size ? o.size * sc : undefined, ghost: !!o.ghost, focus: !!o.focus, deco: !!o.deco, porte: !!o.porte,
      voulu: !!o.voulu, bord: !!o.bord });
  }
  /** cycle de vie d'un élément : 0 avant t0, fondu d'entrée, 1, fondu de sortie, puis **exactement 0** après t1
      (un élément « effacé » à 10 % reste un résidu à l'écran) */
  function life(t, t0, t1, fin = 0.3, fout = 0.3) {
    if (t < t0 || t > t1) return 0;
    return Math.min(fin > 0 ? cl((t - t0) / fin) : 1, fout > 0 ? cl((t1 - t) / fout) : 1);
  }
  VK.spatial = function (t) {
    VK._els = []; _seq = 0;
    try { VK.renderAt(t); return VK._els; } finally { VK._els = null; }
  };

  // ---------------------------------------------------------------- scène
  let S = null, ctx = null;
  const buffers = [];
  function buffer(k) {
    if (!buffers[k]) { const c = document.createElement('canvas'); c.width = W; c.height = H; buffers[k] = c; }
    const b = buffers[k], bx = b.getContext('2d');
    bx.setTransform(1, 0, 0, 1, 0, 0); bx.globalAlpha = 1; bx.clearRect(0, 0, W, H);
    return [b, bx];
  }
  VK.scene = function (spec) {
    S = spec;
    S.fps = S.fps || 30;
    if (S.shots) {           // séquence de plans : la durée est la somme des plans
      let t0 = 0;
      S.shots.forEach(sh => { sh.start = t0; t0 += sh.d; });
      S.duration = S.duration || t0;
    }
    const cv = document.getElementById('vk-canvas');
    cv.width = W; cv.height = H;
    ctx = cv.getContext('2d');
    VK.events = []; VK.cues = [];
    // visages relevés automatiquement si un module de personnages fournit drawCharacter (rend {x, y, R})
    if (typeof window.drawCharacter === 'function' && !window.drawCharacter._vk) {
      const dc = window.drawCharacter;
      const wrapped = function (c, ch, ...rest) {
        const r = dc(c, ch, ...rest);
        if (r && VK._els && r.R) mark(c, 'visage', r.x - r.R, r.y - r.R, 2 * r.R, 1.9 * r.R, { label: ch.id || ch.type, bord: !!ch.bord });
        return r;
      };
      wrapped._vk = true;
      window.drawCharacter = wrapped;
    }
  };
  /** instant absolu d'un mot : at('01', 'five') = début de la réplique 01 + début du mot ; at('01', 3) = 4e mot */
  function at(line, word, which = 'debut') {
    const tr = (S.audio || []).find(a => a.id === line);
    const ws = (S.words || {})[line] || [];
    const w = typeof word === 'number' ? ws[word]
      : ws.find(x => x.mot.toLowerCase().replace(/[^a-z0-9'à-ü-]/g, '').startsWith(String(word).toLowerCase()));
    if (!tr || !w) throw new Error(`mot introuvable : ${line}/${word}`);  // jamais d'événement désynchronisé en silence
    return tr.debut + w[which];
  }
  /** ouverture de bouche 0–1 d'une piste à l'instant t (enveloppe précalculée, déterministe) */
  function mouth(id, t) {
    const env = VK._env[id], tr = (S.audio || []).find(a => a.id === id);
    if (!env || !tr) return 0;
    const i = Math.round((t - tr.debut) * S.fps);
    return i >= 0 && i < env.length ? env[i] : 0;
  }
  function event(t0, type, label) {
    const e = { t: +t0.toFixed(3), type, label };
    if (!VK.events.some(x => x.t === e.t && x.type === type && x.label === label)) VK.events.push(e);
    return t0;
  }
  /** indice sonore calé sur l'image : le moteur de rendu le mixe (bibliothèque de sons générés) */
  function cue(t0, name, gain = 0) {
    const c = { t: +t0.toFixed(3), son: name, gain };
    if (!VK.cues.some(x => x.t === c.t && x.son === name)) VK.cues.push(c);
    return t0;
  }

  /** sous-titre calé sur les mots : la phrase (coupée aux ponctuations, ≤ maxWords mots) en cours à l'instant t */
  function caption(t, maxWords = 9, hold = 0.3) {
    for (const tr of S.audio || []) {
      const ws = (S.words || {})[tr.id];
      if (!ws || !ws.length) continue;
      if (t < tr.debut + ws[0].debut - 0.1 || t > tr.debut + ws[ws.length - 1].fin + hold) continue;
      let chunk = [], chunks = [];
      ws.forEach((w, i) => {
        chunk.push(w);
        if (/[.?!]$/.test(w.mot) || chunk.length >= maxWords || (/,$/.test(w.mot) && chunk.length >= 5) || i === ws.length - 1) { chunks.push(chunk); chunk = []; }
      });
      for (let k = 0; k < chunks.length; k++) {
        const c = chunks[k], next = chunks[k + 1];
        const a = tr.debut + c[0].debut - 0.1, b = next ? tr.debut + next[0].debut - 0.1 : tr.debut + c[c.length - 1].fin + hold;
        if (t >= a && t < b) return c.reduce((acc, w) => acc + (acc && !/^-/.test(w.mot) ? ' ' : '') + w.mot, '');
      }
    }
    return '';
  }

  // ---------------------------------------------------------------- transitions (deux plans composés)
  /* p = 0 → plan précédent seul, p = 1 → plan suivant seul. Chaque transition a un sens (changement d'échelle,
     lumière, encre, page) ; le choix revient au plan de réalisation. */
  const TRANS = {
    cut(c, A, B, p) { c.drawImage(p < 0.5 ? A : B, 0, 0); },
    crossfade(c, A, B, p) { c.drawImage(A, 0, 0); c.globalAlpha = E.inOutSine(p); c.drawImage(B, 0, 0); c.globalAlpha = 1; },
    iris(c, A, B, p, o) {
      c.drawImage(A, 0, 0);
      c.save(); c.beginPath(); c.arc(o.x === undefined ? W / 2 : o.x, o.y === undefined ? H / 2 : o.y, Math.hypot(W, H) * E.inOutCubic(p), 0, Math.PI * 2); c.clip();
      c.drawImage(B, 0, 0); c.restore();
    },
    /* plongée : on entre par un point du plan précédent (zoom ×6) ; le suivant s'ouvre en iris depuis ce point,
       avec un liseré lumineux (le passage d'un monde à l'autre se voit, sans bord dur) */
    plongee(c, A, B, p, o) {
      const x = o.x === undefined ? W / 2 : o.x, y = o.y === undefined ? H / 2 : o.y, q = E.inOutCubic(p);
      const z = Math.exp(q * Math.log(6));
      c.save(); c.translate(x, y); c.scale(z, z); c.translate(-x, -y); c.drawImage(A, 0, 0); c.restore();
      const r = Math.hypot(W, H) * E.inCubic(cl((p - 0.15) / 0.85));
      if (r <= 0) return;
      const s = mix(1.25, 1, E.outCubic(cl((p - 0.15) / 0.85)));
      c.save(); c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.clip();
      c.translate(x, y); c.scale(s, s); c.translate(-x, -y); c.drawImage(B, 0, 0); c.restore();
      c.save(); c.strokeStyle = o.liseret || 'rgba(255,214,120,0.9)'; c.lineWidth = 10 * (1 - p) + 2; c.globalAlpha = 1 - p;
      c.shadowColor = o.liseret || 'rgba(255,214,120,0.9)'; c.shadowBlur = 30;
      c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.stroke(); c.restore();
    },
    /* retour d'échelle : l'inverse (on ressort de la tête) */
    'retour-echelle'(c, A, B, p, o) { TRANS.plongee(c, B, A, 1 - p, o); },
    /* lumière qui balaie et révèle le plan suivant (bord lumineux) */
    'lumiere-en-page'(c, A, B, p) {
      const q = E.inOutCubic(p), x = mix(-W * 0.35, W * 1.35, q);
      c.drawImage(A, 0, 0);
      c.save(); c.beginPath(); c.moveTo(-10, -10); c.lineTo(x + 220, -10); c.lineTo(x - 220, H + 10); c.lineTo(-10, H + 10); c.closePath(); c.clip();
      c.drawImage(B, 0, 0); c.restore();
      const g = c.createLinearGradient(x - 260, 0, x + 260, 0);
      g.addColorStop(0, 'rgba(255,250,225,0)'); g.addColorStop(0.5, 'rgba(255,250,225,0.85)'); g.addColorStop(1, 'rgba(255,250,225,0)');
      c.save(); c.globalAlpha = Math.sin(p * Math.PI); c.fillStyle = g;
      c.beginPath(); c.moveTo(x, -10); c.lineTo(x + 240, -10); c.lineTo(x - 200, H + 10); c.lineTo(x - 440, H + 10); c.closePath(); c.fill(); c.restore();
    },
    /* encre : des taches (graine fixe) grandissent et révèlent le plan suivant */
    encre(c, A, B, p, o) {
      c.drawImage(A, 0, 0);
      const r = rng(o.seed || 7), q = E.inCubic(p) * 0.4 + E.inOutCubic(p) * 0.6;
      c.save(); c.beginPath();
      for (let i = 0; i < 26; i++) {
        const cx = r() * W, cy = r() * H, rr = (0.25 + r() * 0.75) * 520 * cl(q * 1.6 - r() * 0.6);
        if (rr > 0) { c.moveTo(cx + rr, cy); c.arc(cx, cy, rr, 0, Math.PI * 2); }
      }
      c.clip(); c.drawImage(B, 0, 0); c.restore();
    },
    'encre-vers-ombre'(c, A, B, p, o) { TRANS.encre(c, A, B, p, o); },
    /* page : le plan précédent glisse comme une feuille tournée, ombre portée */
    page(c, A, B, p, o) {
      const q = E.inOutCubic(p), dir = o.dir || -1;
      c.drawImage(B, 0, 0);
      c.save(); c.translate(dir * W * q, 0); c.drawImage(A, 0, 0);
      const g = c.createLinearGradient(dir < 0 ? W : 0, 0, dir < 0 ? W + 60 : -60, 0);
      g.addColorStop(0, 'rgba(0,0,0,0.25)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      c.fillStyle = g; c.fillRect(dir < 0 ? W : -60, 0, 60, H); c.restore();
    },
    'page-devient-scene'(c, A, B, p, o) { TRANS.page(c, A, B, p, o); },
    'objet-vers-croquis'(c, A, B, p, o) { TRANS.iris(c, A, B, p, o); }
  };
  TRANS.raccord = TRANS.cut;
  TRANS.coupe = TRANS.cut;

  function drawShot(c, sh, t) {
    _shotId = sh.id || null;
    c.save();
    c.fillStyle = sh.background || S.background || '#FFFFFF'; c.fillRect(0, 0, W, H);
    sh.draw(c, t - sh.start, api, t);
    c.restore();
  }
  function renderShots(t) {
    const sh = S.shots;
    let k = sh.findIndex(x => t < x.start + x.d);
    if (k < 0) k = sh.length - 1;
    const cur = sh[k], tr = cur.trans;
    if (k > 0 && tr && tr.type && tr.dur && t - cur.start < tr.dur) {
      const p = (t - cur.start) / tr.dur;
      event(cur.start, 'transition', `${tr.type}:${cur.id || k}`);
      if (tr.son) cue(cur.start + (tr.sonDecalage || 0), tr.son, tr.gain || 0);
      const [A, ax] = buffer(0), [B, bx] = buffer(1);
      _inTrans = true;
      drawShot(ax, sh[k - 1], t);
      drawShot(bx, cur, t);
      _inTrans = false;
      (TRANS[tr.type] || TRANS.crossfade)(ctx, A, B, p, tr);
    } else {
      drawShot(ctx, cur, t);
    }
    _shotId = 'overlay';
    if (S.overlay) { ctx.save(); S.overlay(ctx, t, api); ctx.restore(); }
  }

  const api = { E, tw, keys, mix, cl, rng, rrect, star, text, subtitle, camera, at, mouth, event, cue, W, H, FONT,
                SHOTS, shot, shotOn, frameCam, camPath, parallax, antic, pulse, gaze, act, ink, write, caption, mark, life };
  VK.api = api;
  VK.transitions = Object.keys(TRANS);

  VK.renderAt = function (t) {
    VK._subtitleBox = null; _shotId = null; _inTrans = false;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = S.background || '#FFFFFF'; ctx.fillRect(0, 0, W, H);
    ctx.save();
    if (S.shots) renderShots(t); else S.draw(ctx, t, api);
    ctx.restore();
  };
  VK.frame = function (i, fmt) {
    VK.renderAt(i / S.fps);
    return document.getElementById('vk-canvas').toDataURL(fmt || 'image/png');
  };
  /** pixels bruts RGBA de l'image i (pour un transfert sans encodage PNG) */
  VK.frameRGBA = function (i) {
    VK.renderAt(i / S.fps);
    return ctx.getImageData(0, 0, W, H).data;
  };
  VK.info = function () {
    VK.events = []; VK.cues = [];
    if (S.draw || S.shots) VK.renderAt(0);
    return { duration: S.duration, fps: S.fps, audio: S.audio || [], musique: S.music || null };
  };
})();
