// Proposal 3: every car over the whole race, past on the left, forecast on the right.
const course = {
  about: {
    title: "La course : lire toute l'histoire",
    text: 'Une ligne par voiture. À gauche du tour actuel, ce qui est arrivé. À droite, les prévisions à 3 et 8 tours. Glisse le doigt sur la carte pour changer de tour.',
    gain: 'On compare les relais et les stratégies de tout le monde, et on voit la prévision se placer dans la course.',
    cost: "C'est la plus dense des trois. Elle demande un grand écran ou un peu d'habitude, et sert mieux à analyser qu'à réagir.",
  },

  draw(root, { race, lap, me, horizon, truth }, act) {
    const field = running(race, lap), inRace = new Set(field.map(x => x.car));
    const order = [...field.map(x => x.car), ...race.cars.filter(c => !inRace.has(c)).sort((a, b) => b.last - a.last)];
    if (!root.querySelector('.map')) root.innerHTML = '<div class="map"><h2></h2><div class="key"></div><svg role="img"></svg><p class="detail" role="status"></p></div>';
    const svg = root.querySelector('svg'), W = svg.clientWidth, wide = W > 700, RH = wide ? 32 : 28;
    const L = 46, R = 50, T = 24, H = T + order.length * RH + 8, unit = (W - L - R) / race.laps;
    const x = l => L + (l - 1) * unit;
    svg.style.height = `${H}px`;
    const block = (l, n, p, y) => {
      const end = Math.min(race.laps, l + n - 1);
      return end < l ? '' : `<rect class="next" x="${x(l)}" y="${y + 4}" width="${(end - l + 1) * unit}" height="${RH - 8}" style="fill-opacity:${(p * 0.95).toFixed(2)}"/>`;
    };
    let h = '';
    for (let l = 10; l < race.laps; l += 10) if (Math.abs(l - lap) * unit > 34) h += `<text x="${x(l + 0.5)}" y="15" text-anchor="middle">${l}</text>`;
    order.forEach((car, i) => {
      const y = T + i * RH, now = car.laps.get(lap);
      if (car === me) h += `<rect class="own" x="0" y="${y}" width="${W}" height="${RH}"/>`;
      h += `<text class="code${now ? '' : ' out'}" x="6" y="${y + RH / 2 + 5}">${esc(car.code)}</text>`;
      let run = null, stops = 0;
      const flush = () => { if (run) h += `<rect class="stint" x="${x(run.from)}" y="${y + RH - 10}" width="${(run.to - run.from + 1) * unit}" height="6" fill="${run.tyre.color}"/>`; run = null; };
      for (let l = 1; l <= lap; l++) {
        const r = car.laps.get(l);
        if (!r) { flush(); continue; }
        if (r[horizon] >= 0.05) h += `<rect class="heat" x="${x(l).toFixed(1)}" y="${y + 4}" width="${(unit + 0.3).toFixed(1)}" height="${RH - 15}" style="fill-opacity:${r[horizon].toFixed(2)}"/>`;
        if (r.stops > stops) { flush(); h += `<rect class="stop" x="${x(l) - 1}" y="${y + 3}" width="3" height="${RH - 6}"/>`; stops = r.stops; }
        if (r.tyre && run?.tyre === r.tyre) run.to = l;
        else { flush(); if (r.tyre) run = { tyre: r.tyre, from: l, to: l }; }
      }
      flush();
      if (now) {
        // Chance per lap window: laps 1-3, then the extra chance added by laps 4-8.
        h += block(lap + 1, 3, now[3], y) + block(lap + 4, 5, Math.max(0, now[8] - now[3]), y);
        h += `<text class="p${flagged(now, horizon) ? ' hot' : ''}" x="${W - 4}" y="${y + RH / 2 + 5}" text-anchor="end">${pct(now[horizon])}</text>`;
        if (truth) for (const l of new Set([...car.laps.values()].filter(r => r.lap >= lap && r.nextStop).map(r => r.nextStop))) h += `<path class="true" d="M${x(l) + unit / 2} ${y + 6}l5 ${RH / 2 - 6}l-5 ${RH / 2 - 6}l-5 ${6 - RH / 2}z"/>`;
      } else h += `<text class="out" x="${W - 4}" y="${y + RH / 2 + 5}" text-anchor="end">–</text>`;
    });
    h += `<line class="now" x1="${x(lap + 1)}" x2="${x(lap + 1)}" y1="20" y2="${H - 8}"/><text class="nowt" x="${Math.min(W - 60, Math.max(70, x(lap + 1)))}" y="15" text-anchor="middle">tour ${lap}</text>`;
    svg.innerHTML = h;
    svg.setAttribute('aria-label', `Carte de la course au tour ${lap}, ${order.length} voitures. Le détail de ${me.code} est écrit dessous.`);
    const late = field.filter(x => x.row.mustChange).length;
    root.querySelector('h2').textContent = late
      ? `${late} voiture${late > 1 ? 's doivent' : ' doit'} encore changer de type de pneu`
      : 'Plus aucun changement de type de pneu obligatoire';
    root.querySelector('.key').innerHTML = `<span><i class="k-heat"></i>chance passée à ${horizon} tours</span><span><i class="k-next"></i>prévision, tours 1 à 3 puis 4 à 8</span><span><i class="k-stop"></i>arrêt fait</span>${truth ? '<span><i class="k-true"></i>vrai arrêt à venir</span>' : ''}<span class="tyres">${Object.values(TYRES).map(t => `<i class="tyre" style="--t:${t.color}">${t.letter}</i>${t.name}`).join(' ')}</span>`;
    const r = me.laps.get(lap);
    root.querySelector('.detail').textContent = r
      ? `${me.code}, P${r.position}, ${tyreText(r)}, ${plural(r.stops, 'arrêt')} : ${pct(r[3])} dans les 3 tours, ${pct(r[8])} dans les 8 tours, ${pct(r.none)} de ne plus s'arrêter.${truth ? ` En réalité, ${stopText(r)}.` : ''}`
      : `${me.code} n'a pas de prévision au tour ${lap}.`;

    const lapAt = e => Math.round((e.clientX - svg.getBoundingClientRect().left - L) / unit);
    let start = null;
    svg.onpointerdown = e => {
      // Capture on the svg: its children are replaced during the drag, which would end a touch.
      svg.setPointerCapture(e.pointerId);
      this.dragged = false;
      start = e.clientX;
    };
    svg.onpointermove = e => {
      if (!(e.buttons & 1) || (start !== null && Math.abs(e.clientX - start) < 6)) return;
      this.dragged = true;
      act.goto(lapAt(e));
    };
    svg.onpointerup = e => {
      if (this.dragged) return;
      const car = order[Math.floor((e.clientY - svg.getBoundingClientRect().top - T) / RH)];
      if (car) act.follow(car);
    };
  },
};
