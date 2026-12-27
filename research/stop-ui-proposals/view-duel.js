// Proposal 1: one car and its direct rivals.
const duel = {
  about: {
    title: 'Ma voiture : décider face à un rival',
    text: 'Seulement ta voiture, les deux devant et les deux derrière. La plus grande menace est écrite en toutes lettres.',
    gain: 'Lisible en une seconde, même sur un téléphone. Le plus direct pour préparer un undercut ou se protéger.',
    cost: "Le reste du peloton est hors de vue : un arrêt en 12e position, qui crée du trafic, passe inaperçu.",
  },
  rival: null,

  draw(root, { race, lap, me, horizon, truth }, act) {
    const field = running(race, lap), i = field.findIndex(x => x.car === me);
    if (i < 0) {
      root.innerHTML = `<div class="duel"><h2>${esc(me.code)} n'a pas de prévision au tour ${lap}</h2><p>Choisis une autre voiture ou un autre tour.</p></div>`;
      return;
    }
    const near = field.slice(Math.max(0, i - 2), i + 3), mine = field[i].row;
    const rivals = near.filter(x => x.car !== me);
    const top = [...rivals].sort((a, b) => b.row[horizon] - a.row[horizon])[0];
    if (!rivals.some(x => x.car === this.rival)) this.rival = null;
    const shown = rivals.find(x => x.car === this.rival) || top;

    const row = ({ car, row: r }) => {
      const own = car === me, up = trend(car, lap, horizon);
      const gap = r.tyre && mine.tyre ? r.age - mine.age : null;
      const versus = own || gap === null ? '' : gap === 0 ? ', même âge que les tiens' : `, ${plural(Math.abs(gap), 'tour')} de ${gap > 0 ? 'plus' : 'moins'}`;
      const other = horizon === 3 ? 8 : 3;
      return `<button type="button" class="lane${own ? ' me' : ''}${flagged(r, horizon) ? ' hot' : ''}" data-car="${esc(car.number)}" ${own ? 'disabled' : `aria-pressed="${car === shown?.car}"`} style="--p:${r[horizon] * 100}%">
        <span class="pos">${r.position}</span>
        <span class="who"><b>${esc(car.code)}</b>${own ? ' <em>ma voiture</em>' : ''}<small>${tyreIcon(r)} ${tyreText(r)}${versus}</small>${truth ? `<small class="real">${stopText(r)}</small>` : ''}</span>
        <span class="num"><b>${pct(r[horizon])}</b><small>${Math.abs(up) >= 5 ? `${up > 0 ? '+' : '−'}${Math.abs(up)} pts en 3 tours` : `${pct(r[other])} à ${other} tours`}</small></span>
      </button>`;
    };
    let title = `Aucune voiture autour de ${esc(me.code)}`;
    if (top) {
      const place = top.row.position < mine.position ? 'devant' : 'derrière';
      title = top.row[horizon] < 0.2
        ? `Arrêt peu probable autour de ${esc(me.code)} dans les ${horizon} tours`
        : `${esc(top.car.code)}, ${place}, est le rival le plus près de s'arrêter`;
    }
    root.innerHTML = `<div class="duel"><div class="lanes"><h2>${title}</h2>${near.map(row).join('')}
      <p class="note">Le fond coloré donne la chance d'arrêt dans les ${horizon} tours. Touche un rival pour le comparer.</p></div>
      ${shown ? `<div class="compare"><h3>${esc(shown.car.code)} face à ${esc(me.code)}</h3><svg role="img" aria-label="Chances d'arrêt de ${esc(shown.car.code)} et ${esc(me.code)} sur les 20 derniers tours"></svg><p class="note">Chance d'arrêt dans les ${horizon} tours, sur les 20 derniers tours. Une chute nette suit un arrêt.</p></div>` : ''}</div>`;
    root.querySelector('.lanes').onclick = e => {
      const lane = e.target.closest('.lane:not(.me)');
      if (!lane) return;
      this.rival = race.cars.find(c => c.number === lane.dataset.car);
      act.redraw();
      root.querySelector(`[data-car="${CSS.escape(lane.dataset.car)}"]`)?.focus();
    };
    if (shown) this.chart(root.querySelector('svg'), shown.car, me, lap, horizon);
  },

  chart(svg, rival, me, lap, horizon) {
    const W = svg.clientWidth, H = svg.clientHeight, from = Math.max(1, lap - 19), to = Math.max(lap, from + 5);
    const x = l => 36 + (l - from) / (to - from) * (W - 84), y = p => 10 + (1 - p) * (H - 38);
    const path = car => {
      let d = '', last = null;
      for (let l = from; l <= lap; l++) {
        const r = car.laps.get(l);
        if (r) { d += `${last === l - 1 ? 'L' : 'M'}${x(l).toFixed(1)} ${y(r[horizon]).toFixed(1)}`; last = l; }
      }
      return d;
    };
    const a = y(rival.laps.get(lap)[horizon]), b = y(me.laps.get(lap)[horizon]);
    // Keep the two end labels apart when the lines meet.
    const push = Math.max(0, 18 - Math.abs(a - b)) / 2, side = a <= b ? -1 : 1;
    const end = (car, py, cls, dy) => `<circle class="${cls}" cx="${x(lap)}" cy="${py}" r="5"/><text class="end" x="${x(lap) + 10}" y="${Math.min(H - 30, Math.max(12, py + dy)) + 5}">${esc(car.code)}</text>`;
    const at = LEVELS[horizon].at;
    svg.innerHTML = [0, 0.5, 1].map(p => `<line class="grid" x1="36" x2="${W - 48}" y1="${y(p)}" y2="${y(p)}"/><text x="30" y="${y(p) + 5}" text-anchor="end">${p * 100}</text>`).join('')
      + `<line class="cut" x1="36" x2="${W - 48}" y1="${y(at)}" y2="${y(at)}"/>`
      + `<text x="${x(from)}" y="${H - 6}">tour ${from}</text>${lap - from > 4 ? `<text x="${x(lap)}" y="${H - 6}" text-anchor="end">tour ${lap}</text>` : ''}`
      + `<path class="mine" d="${path(me)}"/><path class="rival" d="${path(rival)}"/>`
      + end(me, b, 'mine', -side * push) + end(rival, a, 'rival', side * push);
  },
};
