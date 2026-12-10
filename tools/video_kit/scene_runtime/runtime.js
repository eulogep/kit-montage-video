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
    outBack: x => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); },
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
  }
  /** caméra : transforme le monde (x, y = point visé, zoom) ; tout ce qui est dessiné ensuite la suit */
  function camera(ctx, c) {
    ctx.translate(W / 2, H / 2); ctx.scale(c.zoom || 1, c.zoom || 1); ctx.translate(-(c.x === undefined ? W / 2 : c.x), -(c.y === undefined ? H / 2 : c.y));
  }

  // ---------------------------------------------------------------- scène
  let S = null, ctx = null;
  VK.scene = function (spec) {
    S = spec;
    S.fps = S.fps || 30;
    const cv = document.getElementById('vk-canvas');
    cv.width = W; cv.height = H;
    ctx = cv.getContext('2d');
    VK.events = [];
  };
  /** instant absolu d'un mot : at('01', 'five') = début de la réplique 01 + début du mot */
  function at(line, word, which = 'debut') {
    const tr = (S.audio || []).find(a => a.id === line);
    const ws = (S.words || {})[line] || [];
    const w = ws.find(x => x.mot.toLowerCase().replace(/[^a-z0-9'à-ü-]/g, '').startsWith(word.toLowerCase()));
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
  const api = { E, tw, keys, mix, cl, rng, rrect, star, text, subtitle, camera, at, mouth, event, W, H, FONT };
  VK.api = api;

  VK.renderAt = function (t) {
    VK._subtitleBox = null;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = S.background || '#FFFFFF'; ctx.fillRect(0, 0, W, H);
    ctx.save(); S.draw(ctx, t, api); ctx.restore();
  };
  VK.frame = function (i) { VK.renderAt(i / S.fps); return document.getElementById('vk-canvas').toDataURL('image/png'); };
  VK.info = function () { VK.events = []; S.draw && VK.renderAt(0); return { duration: S.duration, fps: S.fps, audio: S.audio || [] }; };
})();
