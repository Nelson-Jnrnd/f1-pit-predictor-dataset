// Pieces of the page as HTML text, made from one picture of the race.
import { TRACK, TYRES, blind, likely, place, plural } from './alerts.js';

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
export const pct = p => (p < 0.01 ? '<1' : p > 0.99 ? '>99' : Math.round(p * 100)) + ' %';
export const team = c => /^[0-9a-f]{6}$/i.test(c.color) ? '#' + c.color : '#888';
export const tyre = name => { const t = TYRES[name]; return t ? `<span class="tyre" style="--t:${t[1]}">${t[0]}</span>` : '<span class="tyre">?</span>'; };
export const units = g => g.replace(/\d+\.\d+/, x => (+x).toFixed(1)).replace('.', ',').replace(/(\d+) ?L(AP)?S?$/i, (_, n) => plural(+n, 'tour'));
const gap = c => c.pos === 1 || /^LAP/i.test(c.gap) ? 'leader' : units(c.ahead || '–');

const stints = c => c.sets.filter(s => s[1] <= Math.max(c.lap, 1));

function strip(c, laps) {
  const sets = stints(c);
  return sets.map(([name, from], i) => {
    const to = sets[i + 1] ? sets[i + 1][1] : Math.max(c.lap, from) + 1, t = TYRES[name];
    return `<span style="width:${(to - from) / laps * 100}%;${t ? `--t:${t[1]}` : ''}">${t && (to - from) / laps > .05 ? t[0] : ''}</span>`;
  }).join('');
}

// ---- the stops: laps from left to right, one line per car

export function stops(race, followed) {
  const hide = blind(race);
  const laps = race.laps || Math.max(race.lap, 1), at = lap => `${lap / laps * 100}%`, now = Math.max(race.lap - 1, 0);
  const pink = v => `color-mix(in srgb,var(--hot) ${Math.round(v)}%,transparent)`;
  const rows = race.cars.filter(c => !c.out).map(c => {
    const stops = stints(c).slice(1).map(s => s[1] - 1);
    // Colour changes lap by lap, as hard steps of one gradient: far fewer boxes than one per lap.
    const past = (c.past || []).slice(0, c.lap);
    const steps = past.map((v, i) => `${v == null ? 'transparent' : pink(v)} ${at(i)} ${at(i + 1)}`);
    const next = c.p3 == null || c.pit || hide ? '' : [[0, 3, c.p3], [3, 8, c.p8 - c.p3]].map(([a, b, p]) => {
      const from = Math.min(c.lap + a, laps), to = Math.min(c.lap + b, laps);
      return to > from ? `<span class="next" style="left:${at(from)};width:${(to - from) / laps * 100}%;background:${pink(p * 100)}"></span>` : '';
    }).join('');
    return `<button class="lane${followed.has(c.num) ? ' mine' : ''}" type="button" data-car="${c.num}"><b>${esc(c.code)}</b>
      <span class="line"><span class="past" style="${steps.length ? `background:linear-gradient(90deg,${steps.join()},transparent ${at(past.length)})` : ''}"></span>${next}
      <span class="sets">${strip(c, laps)}</span>${stops.map(l => `<span class="stop" style="left:${at(l)}"></span>`).join('')}</span>
      <em class="${!hide && likely(c.p8, 8) ? 'hot' : ''}">${c.pit ? 'stand' : c.p8 == null ? '–' : hide ? '?' : pct(c.p8)}</em></button>`;
  }).join('');
  const marks = []; for (let l = 10; l < laps - 3; l += 10) if (Math.abs(l - race.lap) > 4) marks.push(`<span style="left:${at(l)}">${l}</span>`);
  const shade = (race.neutral || []).map(([k, a, b]) => `<span class="neutral ${k}" style="left:${at(a - 1)};width:${Math.max((b ?? race.lap) - a + 1, 1) / laps * 100}%"></span>`).join('');
  return `<ul class="key"><li><span class="k past"></span>chance passée, à 8 tours</li><li><span class="k next"></span>prévision : 3 tours, puis 5 de plus</li><li><span class="k stop"></span>arrêt</li>${(race.neutral || []).length ? '<li><span class="k neutral"></span>course neutralisée</li>' : ''}</ul>
    <div class="axis"><span class="inner">${marks.join('')}<b style="left:${at(now)}">${race.lap}</b></span><small>8 tours</small></div>
    <div class="lanes">${rows}<div class="over"><span class="inner">${shade}<span class="now" style="left:${at(now)}"></span></span></div></div>`;
}

// ---- the story of the race, latest first

export function story(race, all) {
  const lines = [];
  race.cars.forEach(c => c.sets.slice(1).forEach(([name, , lap, t0], i) => {
    const before = TYRES[c.sets[i][0]], t = TYRES[name];
    lines.push([lap, t0 ?? 0, `<b style="--team:${team(c)}">${esc(c.code)}</b> s'arrête : ${before ? before[2] : '?'} → ${t ? t[2] : 'pneu pas encore annoncé'}`, c.num]);
  }));
  (race.neutral || []).forEach(([k, a, b, t0, t1]) => { lines.push([a, t0, `<strong>${TRACK[k]}</strong>`]); if (t1 != null) lines.push([b, t1, 'Piste libre']); });
  if (all) race.messages.forEach((m, i) => lines.push([m.lap || 0, 1e6 - i, `<span class="soft" lang="en">${esc(m.text)}</span>`]));
  lines.sort((a, b) => b[0] - a[0] || b[1] - a[1]);
  return lines.map(([lap, , html, num]) => { const tag = num ? 'button' : 'div'; return `<li><${tag}${num ? ` type="button" data-car="${num}"` : ''}><small>${lap ? 'Tour ' + lap : ''}</small><span>${html}</span></${tag}></li>`; }).join('')
    || '<li><span>Rien encore. Les arrêts et les safety cars arrivent ici.</span></li>';
}

// ---- one car

export function sheet(c, race, followed) {
  const hide = blind(race), running = race.cars.filter(x => !x.out), i = running.indexOf(c);
  const near = (x, side, between) => x ? `<button type="button" class="near" data-car="${x.num}"><span class="soft">${side}</span><b style="--team:${team(x)}">${esc(x.code)}</b><span class="set">${tyre(x.tyre)}${x.age ?? ''}</span><span class="gap">${esc(gap(between))}</span><em>${x.p3 == null ? '–' : hide ? '?' : pct(x.p3)}</em></button>` : '';
  const big = (p, text, laps) => `<div class="big${laps && likely(p, laps) ? ' hot' : ''}"><b>${pct(p)}</b><span>${text}</span></div>`;
  const chances = c.p3 != null && !c.pit && !hide ? `<div class="bigs">${big(c.p3, 'arrêt d\'ici 3 tours', 3)}${big(c.p8, 'arrêt d\'ici 8 tours', 8)}${big(c.none, 'plus aucun arrêt')}</div>`
    : `<p class="soft">${c.out ? 'Abandon.' : c.pit ? 'Au stand en ce moment.' : race.finished ? 'Course terminée.' : hide ? 'Pas de chances fiables tant que la course est neutralisée : beaucoup de voitures peuvent s\'arrêter d\'un coup.' : 'Pas encore de prévision pour cette voiture.'}</p>`;
  const t = TYRES[c.tyre], stops = stints(c).slice(1).map(s => s[1] - 1);
  return `<div class="grip"><h2>${c.out ? '' : place(c.pos) + ' '}<b style="--team:${team(c)}">${esc(c.code)}</b> <small>${esc(c.team)}</small></h2>
      <button type="button" id="follow" aria-pressed="${followed}">${followed ? '★ Suivi' : '☆ Suivre'}</button><button type="button" id="close" aria-label="Fermer">✕</button></div>
    ${chances}
    <h3>Pneus</h3><div class="sets" role="img" aria-label="Pneus utilisés">${strip(c, race.laps || Math.max(c.lap, 1))}</div>
    <p>${t ? `Pneus ${t[2]}, ${plural(c.age ?? 0, 'tour')}` : 'Pneu pas encore annoncé'}. ${stops.length ? `${plural(stops.length, 'arrêt')} : tour ${stops.join(', ')}` : 'Aucun arrêt'}.</p>
    ${c.out || race.finished || i < 0 ? '' : `<h3>Autour <small>écart, puis arrêt d'ici 3 tours</small></h3>${near(running[i - 1], 'Devant', c)}${near(running[i + 1], 'Derrière', running[i + 1])}`}`;
}
