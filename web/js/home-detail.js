// 홈 "지금 뜨는 동선" 카드를 누르면 펼쳐지는 상세: 1인 합계·귀가·막차 여유 한 줄, 가게 순서(도착 시각·가게 이름·종류·1인 가격),
// 가게 사이 이동 분, 귀가. 값은 모두 /api/plan 패키지의 실제 필드(stops[].arrive·name·poi_kind·item, legs[].minutes, home_plan)다.
// 줄 모양은 코스 비교(packages.js)의 순서 목록(.st)과 같다.
import { tt, getLang } from './i18n.js';
import { esc, hm, won } from './format.js';
import { perPerson } from './routes-map.js';
import { homeLine } from './views/packages.js';

const KIND_WORD = { restaurant: ['식당', 'Restaurant'], food: ['식당', 'Restaurant'], meat: ['고기', 'BBQ'], bar: ['술집', 'Bar'], pub: ['술집', 'Pub'], izakaya: ['이자카야', 'Izakaya'], cafe: ['카페', 'Cafe'], dessert: ['디저트', 'Dessert'], bakery: ['빵집', 'Bakery'] };
const MODE_WORD = { walk: ['걷기', 'Walk'], bike: ['따릉이', 'Bike'], taxi_share: ['동승 택시', 'Shared taxi'], taxi: ['택시', 'Taxi'], bus: ['버스', 'Bus'], subway: ['지하철', 'Subway'] };
const ms = (x) => (x ? new Date(x).getTime() : NaN);
const shops = (p) => (p.stops || []).filter((s) => s.kind !== 'home');
const nameOf = (s) => (s.name_ko && getLang() !== 'en' ? s.name_ko : s.name) || '';
const kindOf = (s) => { const k = KIND_WORD[s.poi_kind]; return k ? tt(k[0], k[1]) : (getLang() === 'en' ? '' : s.biz || ''); };

function lastTrainOf(p) {
  const hp = p.home_plan || (p.ride_home && p.ride_home.home_plan) || null;
  return hp && hp.last_train && !p.after_last_train && hp.mode !== 'taxi_solo' && hp.mode !== 'night_bus' ? hp : null;
}
/** 막차 여유(분): 마지막 가게를 떠나 역까지 걸어가 닿는 때부터 막차까지. 막차가 없는 귀가(택시)는 분이 없다. */
function marginOf(p) {
  const hp = lastTrainOf(p);
  const last = shops(p).slice(-1)[0];
  if (hp && last) {
    const dep = ms(last.depart || last.arrive);
    let lt = ms(hp.detail && hp.detail.last_train_iso);
    const m = /^(\d{1,2}):(\d{2})$/.exec(hp.last_train || '');
    if (Number.isNaN(lt) && m && !Number.isNaN(dep)) {
      const kst = new Date(dep + 9 * 3600e3);
      lt = Date.UTC(kst.getUTCFullYear(), kst.getUTCMonth(), kst.getUTCDate(), Number(m[1]), Number(m[2])) - 9 * 3600e3;
      if (lt < dep - 3600e3) lt += 86400e3;
    }
    if (!Number.isNaN(lt) && !Number.isNaN(dep)) {
      const min = Math.round((lt - dep) / 60000 - (Number(hp.walk_min) || 0));
      return { min, text: min >= 0 ? tt(`${min}분`, `${min} min`) : tt('막차 뒤', 'After'), bad: min <= 5 };
    }
  }
  if (p.after_last_train) return { min: null, text: tt('막차 뒤', 'After'), bad: true };
  return { min: null, text: tt('택시', 'Taxi'), bad: false };
}
const homeAt = (p) => { const l = (p.stops || []).slice(-1)[0]; return l ? (l.kind === 'home' ? l.arrive : (l.depart || l.arrive)) : null; };

const mv = (text, warn = false) => `<li class="st st-mv on-foot${warn ? ' warn' : ''}"><span class="st-t"></span><span class="st-ln" aria-hidden="true"></span><span class="st-tx">${esc(text)}</span></li>`;

/** 한 동선의 상세 HTML. route.pkg(서버 패키지 원본)가 없으면 빈 문자열. */
export function trendDetailHTML(route) {
  const p = route && route.pkg;
  if (!p) return '';
  const rows = [];
  const list = shops(p);
  list.forEach((s, i) => {
    if (i > 0) {
      const prev = list[i - 1];
      const l = (p.legs || []).find((x) => x.from === prev.order && x.to === s.order);
      const mode = (l && l.mode) || 'walk';
      const w = MODE_WORD[mode] || [mode, mode];
      const mins = Math.max(1, Math.round(l && typeof l.minutes === 'number' ? l.minutes : (ms(s.arrive) - ms(prev.depart || prev.arrive)) / 60000));
      rows.push(mv(`${tt(w[0], w[1])} ${tt(`${mins}분`, `${mins} min`)}`));
    }
    const first = i === 0;
    const it = s.item;
    const price = !first && it && typeof it.package === 'number'
      ? `<span class="st-val st-pr num">${typeof it.list === 'number' && it.list > it.package ? `<s>${esc(won(it.list))}</s>` : ''}<b>${esc(won(it.package))}</b></span>` : '';
    rows.push(`<li class="st st-stop"><b class="st-t num">${esc(hm(first ? (s.depart || s.arrive) : s.arrive))}</b>
      <span class="st-mk"><img src="assets/icons/${first ? 'step-start' : 'step-stop'}.svg" alt="" width="${first ? 22 : 24}" height="${first ? 22 : 24}"></span>
      <span class="st-nm"><b class="st-name">${esc(nameOf(s))}</b><span class="st-kind">${esc(first ? tt('출발', 'Start') : kindOf(s))}</span></span>${price}</li>`);
  });
  const hp = lastTrainOf(p);
  const last = list[list.length - 1];
  const mg = marginOf(p);
  if (hp && last) {
    const walk = Math.round(Number(hp.walk_min) || 0);
    const at = ms(last.depart || last.arrive) + (Number(hp.walk_min) || 0) * 60000;
    if (walk >= 1) rows.push(mv(tt(`걷기 ${walk}분`, `Walk ${walk} min`)));
    rows.push(`<li class="st st-stop st-stn"><b class="st-t num">${esc(hm(new Date(at).toISOString()))}</b>
      <span class="st-mk"><span class="st-stn-mk" aria-hidden="true">${esc(tt('역', 'M'))}</span></span>
      <span class="st-nm"><b class="st-name">${esc(tt(`${hp.station}역`, `${hp.station} Stn`))}</b><span class="st-kind">${esc(hp.direction ? tt(`${hp.direction} 방면`, `to ${hp.direction}`) : '')}</span></span>
      <span class="st-val st-last num${mg.bad ? ' bad' : ''}">${esc(tt(`막차 ${hp.last_train}`, `Last ${hp.last_train}`))}</span></li>`);
  } else {
    const hl = homeLine(p);
    if (hl) rows.push(mv(hl.text, hl.warn));
  }
  const per = perPerson(p, 2);
  const keys = [
    per != null ? `<span>${esc(tt('1인', 'Each'))} <b>${esc(won(per))}</b></span>` : '',
    homeAt(p) ? `<span>${esc(tt('귀가', 'Home'))} <b class="at">${esc(hm(homeAt(p)))}</b></span>` : '',
    mg.min == null
      ? `<span><b${mg.bad ? ' class="bad"' : ''}>${esc(p.after_last_train ? tt('막차 이후 귀가', 'After the last train') : tt('택시로 귀가', 'Home by taxi'))}</b></span>`
      : `<span>${esc(tt('막차 여유', 'Margin'))} <b${mg.bad ? ' class="bad"' : ''}>${esc(mg.text)}</b></span>`,
  ].join('');
  return `<p class="trd-keys num">${keys}</p><ol class="ps-steps trd-steps" aria-label="${esc(tt('동선 순서', 'Route order'))}">${rows.join('')}</ol>
    <a class="btn btn-primary btn-block trd-open" href="#/package/${encodeURIComponent(p.id)}" data-open="${esc(p.id)}">${esc(tt('이 동선 자세히 보기', 'See route details'))}</a>`;
}
