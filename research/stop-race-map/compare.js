// The panel for the chosen cars: forecasts, gaps in seconds, undercut and overcut.
const compare = {
  reliability: null,

  draw(root, { race, lap, chosen, horizon, truth }) {
    const present = chosen.filter(c => c.laps.has(lap)).sort((a, b) => a.laps.get(lap).position - b.laps.get(lap).position);
    const colour = car => `var(--c${chosen.indexOf(car)})`;
    if (!chosen.length) {
      root.innerHTML = '<h2>Choisis une ou plusieurs voitures</h2><p>Touche une ligne de la carte. Avec deux voitures ou plus, tu vois leur écart en secondes.</p>';
      return;
    }
    const absent = chosen.filter(c => !present.includes(c)).map(c => c.code);
    const row = car => {
      const r = car.laps.get(lap);
      return `<tr><th scope="row" style="--c:${colour(car)}">${esc(car.code)}<small>P${r.position}, ${plural(r.stops, 'arrêt')}</small></th>
        <td class="ty">${tyreIcon(r)}<small>${r.tyre ? plural(r.age, 'tour') : 'au stand'}</small></td>
        <td class="${flagged(r, 3) ? 'hot' : ''}">${pct(r[3])}</td><td class="${flagged(r, 8) ? 'hot' : ''}">${pct(r[8])}</td><td>${pct(r.none)}</td></tr>
        ${truth ? `<tr class="truth"><td colspan="5">En réalité, ${esc(car.code)} ${stopText(r)}.</td></tr>` : ''}`;
    };
    // One car: compare it with the cars just ahead and just behind on track.
    let line = present;
    if (present.length === 1) {
      const field = running(race, lap).map(x => x.car), i = field.indexOf(present[0]);
      line = field.slice(Math.max(0, i - 1), i + 2);
    }
    const pairs = line.slice(1).map((behind, i) => this.pair(race, lap, behind, line[i]));
    root.innerHTML = `<h2>${present.length === 1 ? esc(present[0].code) : present.length ? 'Voitures choisies' : 'Aucune prévision à ce tour'}</h2>
      ${absent.length ? `<p class="note">Pas de prévision au tour ${lap} pour ${esc(absent.join(', '))}.</p>` : ''}
      ${present.length ? `<table><thead><tr><th>Voiture</th><th>Pneus</th><th>3 tours</th><th>8 tours</th><th>Plus d'arrêt</th></tr></thead><tbody>${present.map(row).join('')}</tbody></table>` : ''}
      ${present.length > 1 ? `<h3>Écart avec ${esc(present[0].code)}</h3><svg id="gaps" role="img" aria-label="Écart en secondes avec ${esc(present[0].code)}, sur les 20 derniers tours"></svg>` : ''}
      ${pairs.length ? `<h3>Undercut et overcut</h3>
        <p class="note">Chance que la voiture de derrière soit devant après les deux arrêts, si la première s'arrête au prochain tour et que l'autre répond dans les 5 tours. Undercut : celle de derrière s'arrête en premier. Overcut : celle de devant s'arrête en premier.</p>
        ${pairs.join('')}${truth && race.pitLoss !== null ? `<p>Temps perdu par arrêt : ${seconds(race.pitLoss / 10)}, mesuré sur toute la course, donc connu seulement après coup.</p>` : ''}${this.trust()}` : ''}`;
    if (present.length > 1) this.chart(root.querySelector('#gaps'), present, lap, colour);
  },

  pair(race, lap, behind, ahead) {
    const g = gap(behind, ahead, lap), a = behind.laps.get(lap), b = ahead.laps.get(lap), age = a.age - b.age;
    const tyres = !a.tyre || !b.tyre ? 'une des deux est au stand' : age === 0 ? 'pneus du même âge' : `pneus ${plural(Math.abs(age), 'tour')} plus ${age > 0 ? 'vieux' : 'récents'}`;
    const found = race.pairs.get(`${lap}-${behind.number}-${ahead.number}`);
    const signed = v => `${v > 0 ? '+' : v < 0 ? '−' : ''}${seconds(v / 10)}`;
    const value = kind => {
      const e = found?.[kind];
      if (!e) return `<span class="none">${!UNDERCUT_SEASONS.includes(race.season) ? `pas encore calculé pour ${race.season}` : g !== null && Math.abs(g) >= 8 ? "pas d'estimation à 8 s ou plus" : "pas d'estimation à ce tour"}</span>`;
      const gain = kind !== 'undercut' || e.gain === null ? '' : `<small>gain attendu ${signed(e.gain)}${e.low === null || e.high === null ? '' : `, 8 fois sur 10 entre ${signed(e.low)} et ${signed(e.high)}`}</small>`;
      return `<b>${pct(e.chance)}</b>${gain}${kind === 'overcut' ? "<small>d'après l'écart seul</small>" : ''}`;
    };
    return `<div class="pair"><p><b>${esc(behind.code)} derrière ${esc(ahead.code)}</b> ${g === null ? 'écart inconnu' : `à ${seconds(g)}`}, ${tyres}</p>
      <dl><div><dt>Undercut</dt><dd>${value('undercut')}</dd></div><div class="minor"><dt>Overcut</dt><dd>${value('overcut')}</dd></div></dl></div>`;
  },

  // Always show the score next to the score of saying "no" every time, which is already high.
  trust() {
    if (!this.reliability) return '';
    const { period, undercut: u, overcut: o } = this.reliability, p = v => `${Math.round(v * 100)}\u00a0%`;
    return `<p class="trust"><b>Fiabilité en ${period}.</b> Undercut : juste ${p(u.right)} du temps, contre ${p(u.right_always_no)} en répondant toujours « non ».${u.yes_said ? ` Quand il annonce plus de 50\u00a0%, l'undercut passe ${p(u.yes_right)} du temps (${u.yes_said} cas).` : ''} Overcut : juste ${p(o.right)} du temps, contre ${p(o.right_always_no)} en répondant toujours « non ». Seuls ${p(o.succeeded)} des overcuts sont passés.</p>`;
  },

  chart(svg, cars, lap, colour) {
    const W = svg.clientWidth, H = svg.clientHeight, from = Math.max(1, lap - 19), to = Math.max(lap, from + 5), lead = cars[0];
    const lines = cars.map(car => {
      const points = [];
      for (let l = from; l <= lap; l++) { const g = gap(car, lead, l); if (g !== null) points.push([l, g]); }
      return { car, points };
    });
    const all = lines.flatMap(l => l.points.map(p => p[1])), low = Math.min(0, ...all), high = Math.max(2, ...all);
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(s => (high - low) / s <= 5) || 2000;
    const min = Math.floor(low / step) * step, max = Math.ceil(high / step) * step;
    // The lead car is at the top, as on track.
    const x = l => 40 + (l - from) / (to - from) * (W - 88), y = s => 10 + (s - min) / (max - min) * (H - 40);
    let h = '';
    for (let s = min; s <= max; s += step) h += `<line class="grid" x1="40" x2="${W - 48}" y1="${y(s)}" y2="${y(s)}"/><text x="34" y="${y(s) + 5}" text-anchor="end">${s > 0 ? '+' : s < 0 ? '−' : ''}${Math.abs(s)}</text>`;
    h += `<text x="${x(from)}" y="${H - 6}">tour ${from}</text>${lap - from > 4 ? `<text x="${x(lap)}" y="${H - 6}" text-anchor="end">tour ${lap}</text>` : ''}`;
    let floor = -Infinity;
    const ends = lines.filter(l => l.points.at(-1)?.[0] === lap).sort((a, b) => a.points.at(-1)[1] - b.points.at(-1)[1]);
    for (const { car, points } of lines) {
      let d = '', last = null;
      for (const [l, s] of points) { d += `${last === l - 1 ? 'L' : 'M'}${x(l).toFixed(1)} ${y(s).toFixed(1)}`; last = l; }
      h += `<path class="line" d="${d}" style="stroke:${colour(car)}"/>`;
    }
    // Push labels apart, then back up if they would leave the chart.
    const spots = ends.map(l => (floor = Math.max(floor + 16, y(l.points.at(-1)[1]))));
    const over = Math.max(0, (spots.at(-1) || 0) - (H - 26));
    ends.forEach((l, i) => { h += `<circle cx="${x(lap)}" cy="${y(l.points.at(-1)[1])}" r="4" style="fill:${colour(l.car)}"/><text class="end" x="${x(lap) + 9}" y="${spots[i] - over + 5}">${esc(l.car.code)}</text>`; });
    svg.innerHTML = h;
  },
};
