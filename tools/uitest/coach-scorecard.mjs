// Offline driver for tests/test_coach_scorecard.py. No HTTP server or script resources.
import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';

const web = new URL('../../vodcoach/web/', import.meta.url);
const read = name => readFileSync(new URL(name, web), 'utf8');
const { report, reply, invalid } = JSON.parse(readFileSync(0, 'utf8'));
const dom = new JSDOM(read('index.html'), { url: 'http://localhost/', runScripts: 'outside-only' });
const w = dom.window, q = s => w.document.querySelector(s);
w.fetch = async () => ({ ok: true, json: async () => [] });
w.scrollTo = w.HTMLElement.prototype.scrollIntoView = () => {};
let calls = 0, response;
w.fixture = async url => {
  if (url !== '/api/explain-demo') return [];
  calls++;
  return response;
};
w.eval(q('script:not([src])').textContent + '\n' + read('tactical.js') + `
  api=window.fixture;
  window.loadFixture=r=>{
    installReport(r,r.match_id,r.steamid);
    snapshotsByRound=Map.groupBy(r.map_snapshots,p=>p.round);
  };
`);
function cards() {
  return [...w.document.querySelectorAll('#coachOutput .coach-picks section')].map(card => ({
    facts: [...card.children].slice(0, 3).map(el => el.textContent.trim()),
    subject: card.querySelector('small').textContent,
    links: [...card.querySelectorAll('.ti-row button')].map(b => [b.textContent,Number(b.dataset.anchor)]),
    text: card.textContent,
    fact: card.querySelector('.trade-fact')?.textContent,
    balance: card.querySelector('.trade-score')?.textContent,
    decision: card.querySelector('.trade-action')?.textContent,
    drill: card.querySelector('.trade-drill')?.textContent,
    manual: !!card.querySelector('select')
  }));
}
async function request(data) {
  const before = calls;
  response = data;
  q('#coachBtn').click();
  await new Promise(resolve => setImmediate(resolve));
  if (calls !== before + 1) throw Error('Expected one fixture request');
  return { cards: cards(), state: q('#coachState').textContent, text: q('#coachOutput').textContent };
}
try {
  w.loadFixture(report);
  q('#coachLocal').click();
  const local = cards();
  const other = [...w.document.querySelectorAll('.coach-links article')].map(row=>({
    label:row.querySelector('b').textContent, links:[...row.querySelectorAll('button')].map(b=>[b.textContent,Number(b.dataset.anchor)])
  }));
  if (calls) throw Error('Offline view requested AI');
  const fixed = await request(reply);
  const rejected = [];
  for (const patch of invalid) {
    const result = await request({ ...reply, ...patch });
    rejected.push(!result.cards.length && (patch.episodes
      ? q('#coachOutput').textContent.includes('Недостаточно данных')
      : result.state === 'Ошибка AI'));
  }
  w.loadFixture({ ...report, map_snapshots: [] });
  const missing = await request(reply);
  process.stdout.write(JSON.stringify({ local, other, fixed, rejected, missing }));
} finally {
  w.close();
}
