// Proposal 2: the whole field, now, moving towards the pit entry.
const peloton = {
  about: {
    title: 'Le peloton : sentir la vague arriver',
    text: "Chaque voiture monte vers l'entrée des stands quand sa chance d'arrêt augmente. Lance la lecture pour voir les groupes se former.",
    gain: "On voit d'un coup d'œil combien de voitures vont s'arrêter ensemble, et qui est isolé.",
    cost: "La position en piste devient secondaire. Il faut chercher sa voiture, et rien ne montre qui roule près de qui.",
  },
  key: null,

  draw(root, { race, lap, me, horizon, truth }, act) {
    const field = running(race, lap), cut = LEVELS[horizon];
    const key = race.id;
    if (this.key !== key || !root.querySelector('.pitlane')) {
      this.key = key;
      root.innerHTML = `<div class="pitlane"><h2></h2><div class="entry">Entrée des stands</div><div class="bands">${
        Array.from({ length: 10 }, (_, i) => 9 - i).map(b => `<div class="band" data-b="${b}"><span class="scale">${b * 10}${b === 9 ? '-100' : `-${b * 10 + 10}`} %</span><div class="chips"></div></div>`).join('')
      }</div><p class="detail" role="status"></p></div>`;
      for (const car of race.cars) {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'chip';
        chip.dataset.car = car.number;
        chip.onclick = () => act.follow(car);
        root.querySelector('.chips').append(chip);
      }
    }
    const chips = new Map([...root.querySelectorAll('.chip')].map(c => [c.dataset.car, c]));
    const before = new Map([...chips].map(([n, c]) => [n, c.hidden ? null : c.getBoundingClientRect()]));
    const focus = document.activeElement;
    for (const chip of chips.values()) chip.hidden = true;
    for (const { car, row } of [...field].sort((a, b) => b.row[horizon] - a.row[horizon])) {
      const chip = chips.get(car.number), band = Math.min(9, Math.floor(row[horizon] * 10)), up = trend(car, lap, horizon);
      chip.hidden = false;
      chip.className = `chip${flagged(row, horizon) ? ' hot' : ''}${car === me ? ' me' : ''}`;
      chip.setAttribute('aria-label', `${car.code}, position ${row.position}, ${pct(row[horizon])}`);
      const real = truth && row.nextStop && row.nextStop - lap <= horizon;
      chip.innerHTML = `${tyreIcon(row)}<span><b>${esc(car.code)}</b><small>P${row.position}${up >= 10 ? ` · +${up}` : ''}${real ? ' · arrêt' : ''}</small></span>`;
      root.querySelector(`[data-b="${band}"] .chips`).append(chip);
    }
    if (chips.has(focus?.dataset?.car)) focus.focus({ preventScroll: true });
    for (const band of root.querySelectorAll('.band')) {
      band.classList.toggle('empty', !band.querySelector('.chip:not([hidden])'));
      const isCut = +band.dataset.b === Math.round(cut.at * 10);
      band.classList.toggle('cut', isCut);
      band.dataset.label = isCut ? `« ${cut.name} » au-dessus de cette ligne` : '';
    }
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
      for (const [n, chip] of chips) {
        const a = before.get(n);
        if (!a || chip.hidden) continue;
        const b = chip.getBoundingClientRect(), dx = a.left - b.left, dy = a.top - b.top;
        if (dx || dy) chip.animate([{ transform: `translate(${dx}px,${dy}px)` }, { transform: 'none' }], { duration: 320, easing: 'ease-out' });
      }
    }
    const hot = field.filter(x => flagged(x.row, horizon)).length;
    root.querySelector('h2').textContent = hot
      ? `${plural(hot, 'voiture')} en arrêt ${cut.name} dans les ${horizon} tours`
      : `Aucun arrêt ${cut.name} dans les ${horizon} tours`;
    const r = me.laps.get(lap);
    root.querySelector('.detail').textContent = r
      ? `${me.code}, P${r.position}, ${tyreText(r)} : ${pct(r[3])} dans les 3 tours, ${pct(r[8])} dans les 8 tours, ${pct(r.none)} de ne plus s'arrêter.${truth ? ` En réalité, ${stopText(r)}.` : ''}`
      : `${me.code} n'a pas de prévision au tour ${lap}.`;
  },
};
