// AI 대화 화면(Figma 확인 5, #282): 전체 화면 대화 + 진행 "n / 6" + 아래 입력칸.
// POST /api/concierge {messages, area, lang, event_id, mode?} -> {reply, ask?, cards?, suggestions?, packages?, request?, plan_id?, ...}.
// - 빈 대화로 들어오면 서버를 부르지 않고 말랑이가 먼저 말을 건다(고른 공연·집으로 맞춘 첫 말 + 제안 줄). 홈에서 보낸 말(pendingAsk)이 있으면 그 말로 시작.
// - cards: tonight · places · sources · last_train · weather · plan 만 그리고, 모르는 type 은 조용히 건너뛴다(빠진 카드는 그리지 않는다).
// - 질문(ask)에는 알약 빠른 답을 단다. 서버가 options 를 주면 그것을, 없으면 조건별 기본 답을 쓴다. 추천 하나는 연한 파랑.
// - 조건이 다 모여 request·packages 가 오면 확인 카드("이대로 코스 보기")를 띄우고, 누르면 #/packages 로 간다(예약 확정이 아니다).
// - /api/concierge 자체가 실패하면(네트워크·25초 초과) 지금까지의 말을 /api/parse 로 읽어 같은 질문을 이어 간다.
// 홈의 "AI와 오늘 밤 정하기"는 location.hash = '#/concierge'(또는 '#/chat')로 연다. 첫 말을 넘기려면 setState({ pendingAsk: '…' }).
import { t, tt, getLang } from '../i18n.js';
import { api, hasEndpoint } from '../api.js';
import { getState, setState, HOMES } from '../state.js';
import { venueNowForRequest, fillWhenReady } from '../venue-now.js';
import { esc, won, wonHTML, fmtDur, priceHTML } from '../format.js';
import { useMapMode } from '../map-mode.js';
import { errorBlock, ensureLibs, ICON, rideSummary, spanText, toast } from '../ui.js';
import { shortTitle } from './packages.js';
import { createMap, fit } from '../map.js';
import { stages, enter } from '../motion.js';
import { wave, HOLD } from '../wave.js';
import { traceHTML, onTraceClick } from '../ai-trace.js';
import { streamConcierge, createLive, liveHTML } from '../ai-live.js';
import { DEFAULT_FORM, conditionRows, dailyStart, eventArea, evTitle, formFromRequest, homeName, isConfirmPhrase, isNoShow, openConditions, requestFromForm, showIntent } from '../conditions.js';
import { mdLines } from '../md.js';
import { agesOf, hasMinor } from '../party.js';
import { savedHome } from './onboard.js';
import { itinHTML, itinText, openPlace, openRoute, shareText, drawItinMaps } from './concierge-itin.js';
import { calcReplyScrollTop, scrollBehavior, slicePackages, moreCoursesLabel, reviewToggleLabel, compactReplyLines, foldCardSummary } from '../concierge-compact.js';
import { myBookings } from '../booking.js';
import { requestBookingConcierge, modesCardHTML, bookingPlanCardHTML } from '../my-move-ai.js';
import { PRE_TRIP_ASKS, shouldUsePosition, pickActiveBooking, bookingBannerSummary, conciergeTripBarHTML, ensureTripChatStyle } from '../trip-chat.js';

// 말랑이(마스코트) 40px 원형 아바타. 모자가 원 위로 살짝 나온다. 장식이라 alt를 비운다. 답을 만드는 동안에는 생각 중 얼굴로 바꾼다.
const MALANG_AVA = '<span class="ac-ava" aria-hidden="true"><img src="assets/mascot/malang-base.svg" alt="" width="48" height="48"></span>';
const AI_TIMEOUT_MS = 25000;
const STEPS = 6; // show · party · budget · time · home · prefs
const A = 'assets/chat/';
const img = (name, size, cls = '') => `<img class="ac-ico${cls ? ` ${cls}` : ''}" src="${A}${name}.svg" alt="" width="${size}" height="${size}">`;

/** 라우터가 한가할 때 미리 부른다: 첫 화면에 쓰이는 그림을 받아 두어, 들어올 때 아바타·화살표가 뒤늦게 뜨지 않게 한다. */
export function prewarm() {
  ['malang-base', 'malang-thinking'].forEach((n) => { const i = new Image(); i.src = `assets/mascot/${n}.svg`; });
  ['chev-gray', 'chev-blue', 'send'].forEach((n) => { const i = new Image(); i.src = `${A}${n}.svg`; });
  api.events().catch(() => {}); // 공연 목록을 미리 받아 두면 첫 말이 공연 이름으로 바로 그려진다
}

// 서버가 답하지 못할 때 화면이 직접 묻는 질문(server/slots.py QUESTIONS와 같은 문장, 같은 순서)
const ASK_ORDER = ['show', 'party', 'budget', 'time', 'home', 'prefs'];
const ASK_Q = {
  show: ["오늘 공연이나 경기를 보고 나서 노시나요, 아니면 공연 없이 노시나요? '잠실 콘서트 끝나고', '야구 보고 나서', '공연 없이 퇴근 후'처럼 말씀해 주세요.",
    "Are you going out after a show or game tonight, or with no show? For example 'after the concert in Jamsil', 'after the baseball game' or 'no show, after work'."],
  party: ["몇 분이서 가시나요? '혼자', '둘이', '4명'처럼 알려 주세요.", "How many of you are going? For example 'just me', 'two of us' or '4 people'."],
  budget: ["1인 예산은 어느 정도로 잡을까요? '3만 원', '5만 원', '10만 원'처럼 알려 주세요.",
    "What budget per person should I plan for? For example '30,000 won', '50,000 won' or '100,000 won'."],
  time: ["몇 시에 시작해서 얼마나 노실 건가요? '8시부터 3시간', '10시부터 2시간', '9시 반부터 4시간'처럼 알려 주세요.",
    "When do you want to start, and for how long? For example 'from 8 for 3 hours', 'from 10 for 2 hours' or 'from 9:30 for 4 hours'."],
  home: ['끝나고 어디로, 어떻게 돌아가시나요? 막차 시간을 맞추는 데 필요해요. 돌아가는 동네 이름과 대중교통, 택시, 자차 중 하나를 알려 주세요.',
    "Where are you heading home afterwards, and how? I need it to time the last train. Tell me the neighborhood and whether it's subway or bus, taxi or your own car."],
  prefs: ["마지막으로 취향을 알려 주세요. 먹고 싶은 것, 분위기, 못 먹는 것을 '고기에 술 한잔', '조용한 카페', '매운 건 못 먹어요'처럼 말씀해 주세요.",
    "Last one: what are you in the mood for? Food, atmosphere or anything you can't eat, for example 'barbecue and a drink', 'a quiet cafe' or 'nothing spicy'."],
};

// 조건별 기본 빠른 답 [한국어, 영어]. rec = 추천(연한 파랑) 위치
const QUICK = {
  show: { rec: 0, ko: ['공연 보고 나서요', '공연 없이 놀아요'], en: ['After the show', 'No show tonight'] },
  party: { rec: 1, ko: ['혼자', '둘이', '서너 명', '다섯 명 이상'], en: ['Just me', 'Two of us', 'Three or four', 'Five or more'] },
  budget: { rec: 1, ko: ['3만 원', '5만 원', '10만 원'], en: ['30,000 won', '50,000 won', '100,000 won'] },
  time: { rec: 1, ko: ['2시간', '3시간', '4시간'], en: ['2 hours', '3 hours', '4 hours'] },
  timeDaily: { rec: 0, ko: ['지금부터 3시간', '10시부터 2시간', '11시 전에 집에 가요'], en: ['From now for 3 hours', 'From 10 for 2 hours', 'Home before 11'] },
  home: { rec: 0, ko: ['대중교통으로 가요', '택시로 가요', '자차예요'], en: ['By subway or bus', 'By taxi', 'I drove'] },
  prefs: { rec: 0, ko: ['고기에 술 한잔', '조용한 술집', '디저트 카페'], en: ['Barbecue and a drink', 'A quiet bar', 'Dessert cafe'] },
};
// 첫 턴 제안이 서버에서 오지 않았을 때(서버 실패로 화면이 직접 물을 때만) 쓰는 기본 제안
// 지하철 노선 색(서울 표준). 없으면 파랑
const LINE_COLOR = { 1: '#0052a4', 2: '#00a84d', 3: '#ef7c1c', 4: '#00a5de', 5: '#996cac', 6: '#cd7c2f', 7: '#747f00', 8: '#e6186c', 9: '#bdb092' };

const noVirtual = (s) => String(s ?? '').replace(/\s*[(（]가상[)）]/g, '').replace(/가상\s*/g, '');
const isHttp = (u) => typeof u === 'string' && /^https?:\/\//i.test(u) && u.length <= 500;
const hhmm = (v) => { const s = String(v || ''); const m = s.match(/(\d{1,2}):(\d{2})/); return m ? `${m[1].padStart(2, '0')}:${m[2]}` : null; };
const toMin = (v) => { const s = hhmm(v); if (!s) return null; const [h, m] = s.split(':').map(Number); return (h < 5 ? h + 24 : h) * 60 + m; };
function spanKo(min) {
  if (min == null || min < 0) return null;
  return fmtDur(min);
}
const nowMin = () => { const d = new Date(); const h = d.getHours(); return (h < 5 ? h + 24 : h) * 60 + d.getMinutes(); };
const label = (o) => (typeof o === 'string' ? o : (o && (o.label || o.text || o.title || o.value)) || '');
const sendText = (o) => (typeof o === 'string' ? o : (o && (o.text || o.value || o.label || o.title)) || '');

function pkgCard(p, msgIndex, cardKey = `${msgIndex}-${p.id || 0}`, revOpen = false) {
  const price = p && p.price ? p.price : {};
  return `<li class="ac-pkg-card"><a class="ac-pkg" href="#/package/${encodeURIComponent(p.id)}" data-open="${esc(p.id)}" data-msg="${msgIndex}">
      <span class="ac-pkg-top"><span class="ac-pkg-t">${esc(noVirtual(shortTitle(p)))}</span>${img('chev-gray', 18)}</span>
      <span class="ac-pkg-price">${priceHTML({ list: price.list_total, pay: price.package_total, per: tt('1인', 'each'), big: false, off: false })}</span>
      <span class="ac-pkg-sub">${esc(noVirtual([spanText(p), rideSummary(p.ride_home)].filter(Boolean).join(' · ')))}</span>
    </a></li>`;   // 카드 밑 '가게 리뷰 보기' 단추는 뺐다(12-18 사장님): 리뷰는 코스 상세에서
}

/** 정류장 중 review_url(카카오 place_url)이 있는 곳: 카드 안 "가게 리뷰 보기" 한 줄로 접고 누르면 펼친다. */
function reviewLinks(stops, cardKey = '0', open = false) {
  const rows = (Array.isArray(stops) ? stops : []).filter((s) => s && isHttp(s.review_url)).slice(0, 4);
  if (!rows.length) return '';
  const en = getLang() === 'en';
  return `<div class="ac-pkg-rev">
    <button type="button" class="ac-rev-btn" data-rev="${esc(cardKey)}" data-rev-count="${rows.length}" aria-expanded="${open ? 'true' : 'false'}" aria-controls="rev-${esc(cardKey)}">
      <span>${esc(reviewToggleLabel(rows.length, open, en))}</span>${ICON.chevD}
    </button>
    <ul class="ac-revs" id="rev-${esc(cardKey)}"${open ? '' : ' hidden'}>${rows.map((s) => `<li><span>${esc(noVirtual(s.name || ''))}</span><a class="ac-link" href="${esc(s.review_url)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵 리뷰 보기', 'Kakao Map reviews'))}</a></li>`).join('')}</ul>
  </div>`;
}

function foldWrap(key, summary, bodyHTML, open = false, ariaLabel = summary) {
  if (!summary || !bodyHTML) return '';
  return `<section class="ac-fold" aria-label="${esc(noVirtual(ariaLabel))}">
    <div class="ac-fold-head">
      <span class="ac-fold-t">${esc(noVirtual(summary))}</span>
      <button type="button" class="ac-fold-btn" data-fold="${esc(key)}" aria-expanded="${open ? 'true' : 'false'}" aria-controls="fold-${esc(key)}">${esc(open ? tt('접기', 'Hide') : tt('보기', 'Show'))}</button>
    </div>
    <div class="ac-fold-body" id="fold-${esc(key)}"${open ? '' : ' hidden'}>${bodyHTML}</div>
  </section>`;
}

// ------------------------------------------------------------------ cards
function weatherText(w) {
  if (!w || typeof w !== 'object') return null;
  if (w.summary || w.label || w.text) return w.summary || w.label || w.text;
  if (Array.isArray(w.reasons) && w.reasons[0]) return w.reasons[0];
  const f = w.flags || {};
  const temp = typeof w.temp_c === 'number' ? tt(`${Math.round(w.temp_c)}도`, `${Math.round(w.temp_c)}°C`) : null;
  if (f.rain || f.snow) return [f.snow ? tt('눈 예보', 'Snow expected') : tt('비 예보', 'Rain expected'), tt('실내가 좋아요', 'indoors is better')].join(', ');
  if (f.severe_cold || f.cold) return [temp, tt('추워요, 실내가 좋아요', 'cold, indoors is better')].filter(Boolean).join(', ');
  return temp ? tt(`${temp}, 걷기 괜찮아요`, `${temp}, fine for walking`) : null;
}
function trainText(lt, endMin) {
  if (!lt || typeof lt !== 'object') return null;
  const time = hhmm(lt.time);
  if (!time) return lt.seconds != null ? tt(`${lt.station || ''} 막차 ${fmtDur(Math.max(1, Math.round(lt.seconds / 60)))} 뒤`, `Last train in ${fmtDur(Math.max(1, Math.round(lt.seconds / 60)))}`).trim() : null;
  const where = lt.direction ? tt(`${lt.direction}행`, `to ${lt.direction}`) : (lt.station || '');
  const left = endMin != null ? toMin(time) - endMin : null;
  const spare = left != null && left > 0 ? tt(`, ${spanKo(left)} 여유`, `, ${spanKo(left)} to spare`) : '';
  return `${where} ${time}${spare}`.trim();
}
function rowHTML(icon, k, v) {
  return `<div class="ac-tn-row">${img(icon, 20)}<span class="ac-tn-k">${esc(k)}</span><span class="ac-tn-v">${esc(noVirtual(v))}</span></div>`;
}
function tonightCard(c) {
  const ev = c.event && typeof c.event === 'object' ? c.event : {};
  const end = hhmm(ev.end);
  const from = [noVirtual(ev.name || ''), end ? tt(`${end} 끝`, `ends ${end}`) : ''].filter(Boolean).join(' ');
  const home = (c.home && (c.home.name || c.home.label)) || c.home_name || homeName({ ...DEFAULT_FORM, ...(getState().form || {}) });
  const to = home ? tt(`${noVirtual(home)} 집`, `home in ${noVirtual(home)}`) : '';
  const rows = [];
  const w = weatherText(c.weather);
  if (w) rows.push(rowHTML('rain', tt('날씨', 'Weather'), w));
  const lt = trainText(c.last_train, end ? toMin(end) : null);
  if (lt) rows.push(rowHTML('train', tt('막차', 'Last train'), lt));
  const crowd = c.crowd && (c.crowd.label || c.crowd.level);
  if (crowd) rows.push(rowHTML('people', tt('근처', 'Nearby'), crowd));
  if (!from && !rows.length) return '';
  return `<section class="ac-card ac-tonight" aria-label="${esc(tt('오늘 밤 상황', 'Tonight at a glance'))}">
    ${from ? `<p class="ac-tn-route"><span>${esc(from)}</span>${to ? `${img('chev-blue', 18)}<span>${esc(to)}</span>` : ''}</p>` : ''}
    ${from && rows.length ? '<hr class="ac-tn-hr">' : ''}
    ${rows.join('')}
  </section>`;
}
function weatherCard(c) {
  const w = weatherText(c);
  return w ? `<section class="ac-card ac-tonight" aria-label="${esc(tt('날씨', 'Weather'))}">${rowHTML('rain', tt('날씨', 'Weather'), w)}</section>` : '';
}
function placesCard(c, key, open = false) {
  const items = (Array.isArray(c.items) ? c.items : []).filter((x) => x && typeof x === 'object').slice(0, 5);
  if (!items.length) return '';
  const hasMap = items.some((x) => typeof x.lat === 'number' && typeof x.lng === 'number');
  const body = `<div class="ac-places-in">
    ${hasMap ? `<div class="ac-minimap" data-minimap="${esc(key)}" aria-hidden="true"></div>` : ''}
    <ol class="ac-pl-list">${items.map((x, i) => {
      const sub = [x.walk_min ? tt(`도보 ${fmtDur(x.walk_min)}`, `${fmtDur(x.walk_min)} walk`) : null, x.hours, x.category, x.summary || x.note || x.desc]
        .filter((s) => typeof s === 'string' ? s.trim() : s).map(noVirtual).join(' · ');
      const review = isHttp(x.review_url) ? x.review_url : null;
      return `<li class="ac-pl"><span class="ac-pl-n num">${i + 1}</span><span class="ac-pl-b">
        <span class="ac-pl-line"><span class="ac-pl-t">${esc(noVirtual(x.name || tt('이름 없는 곳', 'Unnamed place')))}</span>${sub ? `<span class="ac-pl-s">${esc(sub)}</span>` : ''}</span>
        ${review ? `<a class="ac-link" href="${esc(review)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵 리뷰 보기', 'Kakao Map reviews'))}</a>` : ''}
      </span></li>`;
    }).join('')}</ol>
  </div>`;
  return foldWrap(`pl-${key}`, foldCardSummary(c, getLang() === 'en'), body, open, tt('찾은 곳', 'Places found'));
}
function sourcesCard(c, key, open = false) {
  const items = (Array.isArray(c.items) ? c.items : []).filter((x) => x && isHttp(x.url));
  if (!items.length) return '';
  const names = items.map((x) => { try { return x.title || new URL(x.url).hostname; } catch (_) { return x.title || x.url; } });
  const body = `<ul class="ac-src-list">${items.map((x, i) => `<li><a class="ac-link" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(names[i])}</a></li>`).join('')}</ul>`;
  return foldWrap(`src-${key}`, foldCardSummary(c, getLang() === 'en'), body, open, tt('출처', 'Sources'));
}
function lastTrainCard(c) {
  const time = hhmm(c.time);
  const lineNo = String(c.line || '').match(/\d/);
  const color = (lineNo && LINE_COLOR[lineNo[0]]) || '#1f5bff';
  const lineName = c.line ? (/^\d+$/.test(String(c.line)) ? tt(`${c.line}호선`, `Line ${c.line}`) : String(c.line)) : null;
  const title = [tt(`${c.station || ''} 막차 ${time || ''}`.replace(/\s+/g, ' ').trim(), `Last train ${c.station ? `at ${c.station} ` : ''}${time || ''}`.trim()), lineName].filter(Boolean).join(' · ');
  let left = null;
  if (time) { const d = toMin(time) - nowMin(); if (d > 0 && d < 12 * 60) left = tt(`${spanKo(d)} 남음`, `${spanKo(d)} left`); }
  else if (c.seconds != null) left = tt(`${fmtDur(Math.max(1, Math.round(c.seconds / 60)))} 뒤 도착`, `arrives in ${fmtDur(Math.max(1, Math.round(c.seconds / 60)))}`);
  const dir = c.direction ? tt(`${c.direction} 방면`, `towards ${c.direction}`) : null;
  if (!time && !left) return '';
  return `<section class="ac-card ac-train" aria-label="${esc(tt('막차', 'Last train'))}">
    <span class="ac-train-dot num" style="background:${color}" aria-hidden="true">${esc(lineNo ? lineNo[0] : '')}</span>
    <span class="ac-train-b"><span class="ac-train-t">${esc(title)}</span>
      ${left || dir ? `<span class="ac-train-s">${left ? `<b>${esc(left)}</b>` : ''}${left && dir ? ' · ' : ''}${dir ? esc(dir) : ''}</span>` : ''}</span>
  </section>`;
}
function planCard(c, key, open = false) {
  const stops = (Array.isArray(c.stops) ? c.stops : []).filter((s) => s && s.name);
  if (!stops.length && !c.title) return '';
  const body = `<ol class="ac-pl-list">${stops.map((s, i) => `<li class="ac-pl"><span class="ac-pl-n num">${i + 1}</span><span class="ac-pl-b">
    <span class="ac-pl-line"><span class="ac-pl-t">${esc(noVirtual(s.name))}</span>${s.time ? `<span class="ac-pl-s">${esc(hhmm(s.time) || s.time)}</span>` : ''}</span>
    ${isHttp(s.review_url) ? `<a class="ac-link" href="${esc(s.review_url)}" target="_blank" rel="noopener noreferrer">${esc(tt('카카오맵 리뷰 보기', 'Kakao Map reviews'))}</a>` : ''}</span></li>`).join('')}</ol>`;
  return foldWrap(`plan-${key}`, foldCardSummary(c, getLang() === 'en'), body, open, tt('동선', 'Plan'));
}
/** 카드 하나 → HTML. 모르는 type 이나 모양이 깨진 카드는 빈 문자열(그리지 않음). */
function cardHTML(c, key, hasPkgs, openFolds = {}) {
  if (!c || typeof c !== 'object') return '';
  const en = getLang() === 'en';
  try {
    switch (c.type) {
      case 'tonight': {
        const html = tonightCard(c);
        return hasPkgs && html ? foldWrap(`tn-${key}`, foldCardSummary(c, en), html, !!openFolds[`tn-${key}`], tt('오늘 밤 상황', 'Tonight at a glance')) : html;
      }
      case 'weather': {
        const html = weatherCard(c);
        return hasPkgs && html ? foldWrap(`w-${key}`, foldCardSummary(c, en), html, !!openFolds[`w-${key}`], tt('날씨', 'Weather')) : html;
      }
      case 'places': return placesCard(c, key, !!openFolds[`pl-${key}`]);
      case 'sources': return sourcesCard(c, key, !!openFolds[`src-${key}`]);
      case 'last_train': {
        const html = lastTrainCard(c);
        return hasPkgs && html ? foldWrap(`lt-${key}`, foldCardSummary(c, en), html, !!openFolds[`lt-${key}`], tt('막차', 'Last train')) : html;
      }
      case 'plan': return hasPkgs ? '' : planCard(c, key, !!openFolds[`plan-${key}`]); // 패키지 목록이 같이 오면 그쪽이 더 자세하다
      case 'modes': return Array.isArray(c.items) && c.items.length ? modesCardHTML(c) : '';
      case 'replan': return Array.isArray(c.options) && c.options.length ? c.options.map((_, oi) => bookingPlanCardHTML(c, oi)).join('') : '';
      default: return '';
    }
  } catch (e) { console.warn('card skipped', c.type, e); return ''; }
}

/** 응답 → 첫 턴 제안 줄(문장 또는 {label,text,recommended}). */
function suggestionsOf(res) {
  if (Array.isArray(res.suggestions) && res.suggestions.length) return res.suggestions;
  const tn = (res.cards || []).find((c) => c && c.type === 'tonight');
  if (tn && Array.isArray(tn.suggestions) && tn.suggestions.length) return tn.suggestions;
  const a = res.ask;
  if (a && Array.isArray(a.suggestions) && a.suggestions.length) return a.suggestions;
  return null;
}

/** 질문 → 알약 빠른 답 [{label, text, rec}]. */
function quickReplies(ask, en) {
  if (!ask) return [];
  if (Array.isArray(ask.options) && !ask.options.length && ask.slot === 'home') return [];   // 동네를 직접 쓰는 질문(서버가 빈 목록으로 알림)
  let opts = Array.isArray(ask.options) && ask.options.length ? ask.options : null;
  // 서버는 다른 빠른 답이 없을 때 시작 제안을 options 에도 넣는다(#284). 제안은 위 줄로 그리니 알약은 조건별 기본 답으로
  const sg = Array.isArray(ask.suggestions) ? ask.suggestions.map(label) : [];
  if (opts && sg.length && opts.every((o) => sg.includes(label(o)))) opts = null;
  let rec = -1;
  if (opts) {
    rec = opts.findIndex((o) => o && typeof o === 'object' && o.recommended);
    if (rec < 0 && ask.recommended != null) rec = typeof ask.recommended === 'number' ? ask.recommended : opts.findIndex((o) => label(o) === ask.recommended);
    if (rec < 0) rec = 0;
  } else {
    let key = ask.slot;
    if (key === 'time' && /몇 시|start/i.test(ask.question || '')) key = 'timeDaily';
    const q = QUICK[key];
    if (!q) return [];
    opts = en ? q.en : q.ko;
    rec = q.rec;
    if (key === 'timeDaily') { opts = futureOpts(opts, en); rec = Math.min(rec, opts.length - 1); } // 지난 시각 빼기(#756)
    // 귀가지를 이미 알면(홈 탑승권·온보딩) 그 이름으로 묻는다. 지어낸 동네(마곡·홍대)를 알약으로 내지 않는다(#649)
    const known = key === 'home' ? knownHomeName() : null;
    if (known) opts = en ? [`${known}, by subway or bus`, `${known}, by taxi`, 'I drove', 'A different place'] : [`${known}, 대중교통`, `${known}, 택시`, '자차예요', '다른 곳이에요'];
  }
  return opts.slice(0, 6).map((o, i) => ({ label: label(o), text: sendText(o), rec: i === rec })).filter((o) => o.label);
}

/** 밤 기준 시각이 든 빠른 답 중 이미 지난 것을 뺀다(#756, N02: 밤 11시 40분에 '10시부터 2시간'). 미래 날짜를 골랐으면 그대로. */
function futureOpts(opts, en) {
  const f = getState().form || {};
  const st = isNoShow(f) ? dailyStart(f) : undefined;
  const now = new Date();
  if (st && new Date(st).getTime() - now.getTime() > 6 * 3600 * 1000) return opts;
  const [h0, m0] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(now).split(':').map(Number);
  const nowm = h0 * 60 + m0 + (h0 < 6 ? 1440 : 0);
  const out = opts.filter((o) => {
    if (/지금|now/i.test(o)) return true;
    const m = /(?<!\d)(\d{1,2})(?!\d|\s*(?:시간|hours?))/.exec(o);
    if (!m) return true;
    let h = Number(m[1]);
    h = h < 6 ? h + 24 : h < 12 ? h + 12 : h;
    return h * 60 - (/전에|before/i.test(o) ? 60 : 0) > nowm;
  });
  const now2 = en ? 'From now for 2 hours' : '지금부터 2시간';
  return out.length < opts.length && !out.includes(now2) ? [...out, now2] : out;
}

/** 사용자가 이미 알려 준 귀가지 이름: 홈 탑승권에서 고른 곳, 없으면 온보딩에 저장한 곳. 없으면 null. */
function knownHomeName() {
  const f = getState().form || {};
  const fromForm = f.home ? (f.home === 'custom' ? f.customHome && f.customHome.name : homeName(f)) : null;
  const s = savedHome();
  const name = fromForm || (s && s.name) || null;
  return name ? noVirtual(name) : null;
}

/** 홈 탑승권이 이미 아는 값(#284): 귀가지 좌표·이름, 도착 희망 시각. 홈에서 고른 값이 있을 때만 보낸다(없으면 서버가 묻는다). */
function ticketContext(f) {
  const out = {};
  if (f && f.home) {
    const h = f.home === 'custom' ? f.customHome : HOMES.find((x) => x.id === f.home);
    if (h && typeof h.lat === 'number' && typeof h.lng === 'number') {
      out.home = { lat: h.lat, lng: h.lng };
      const name = f.home === 'custom' ? h.name : homeName(f);
      if (name) out.home_name = name;
    }
  } else {   // 홈 탑승권에 없으면 온보딩에 저장한 귀가지를 보낸다: 이미 말한 집을 다시 묻지 않게(#649)
    const s = savedHome();
    if (s && typeof s.lat === 'number' && typeof s.lng === 'number') {
      out.home = { lat: s.lat, lng: s.lng };
      if (s.name) out.home_name = s.name;
    }
  }
  // 청소년·어린이가 있으면 연령 구성을 알려 준다(#379): 서버가 인원을 다시 묻지 않고 술집·늦은 귀가를 피한다. 어른만이면 지금처럼 묻는다
  if (f && f.party_ages && hasMinor(f.party_ages)) out.party_ages = agesOf(f);
  const ab = (f && (f.arrive_by || f.arriveBy)) || getState().arrive_by;
  if (typeof ab === 'string' && ab) out.arrive_by = ab;
  // 홈에서 고른 날짜·시작 시각(#756, N01): 공연 없이 이용일 때 보낸다. 오늘·시각 미선택이면 비워 둔다(서버가 지금으로)
  const st = f && isNoShow(f) ? dailyStart(f) : undefined;
  if (st) out.start = st;
  return out;
}

/** 후보를 눌러 상세로 갈 때 쓸 요청. 인원·연령이 빠진 요청이면 그 답에서 확인한 조건(form)으로 채워, 상세·결제가 상담과 같은 인원·1인 가격을 쓴다(#649). */
function openRequest(m) {
  const r = (m && m.meta && m.meta.request) || getState().request;
  const f = m && m.meta && m.meta.form;
  if (!r || !f || (r.party_size && r.party_ages)) return r;
  const a = agesOf(f);
  const total = a.adult + a.teen + a.child;
  if (r.party_size && r.party_size !== total) return r;   // 요청이 이미 인원을 정했고 form 과 다르면 요청을 믿는다
  return { ...r, party_size: total, party_ages: r.party_ages || a };
}

const withTimeout = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(Object.assign(new Error('timeout'), { kind: 'timeout' })), ms))]);

export async function render(root) {
  const en = getLang() === 'en';
  const st = getState();
  let chat = Array.isArray(st.chat) ? st.chat.slice() : [];
  let busy = false;
  let events = [];
  const maps = [];
  let eventsLoaded = false;
  let gone = false;
  let availBooking = null; // 오늘 또는 다가오는 활성 예약
  let tripBooking = null;  // 예약 일정 상담 모드일 때 현재 예약
  let savedPlanChat = null;
  ensureTripChatStyle();
  const eventsReady = api.events().then((xs) => { events = xs || []; }).catch(() => { events = []; }).then(() => { eventsLoaded = true; });
  // 지도(leaflet)는 답에 지도가 있을 때만 필요하다. 화면을 먼저 보이고 뒤에서 받는다(입장을 막지 않는다)
  // (카카오 또는 Leaflet 고르기도 여기서 뒤에서 한다: 다른 화면은 라우터가 입장 전에 하지만 이 화면은 입장을 막지 않는다)
  let mapsOk = false;
  const mapsLib = ensureLibs(['leaflet']).then(() => useMapMode()).catch(() => {}).then(() => { mapsOk = true; });

  const kbd = !window.matchMedia || matchMedia('(hover: hover) and (pointer: fine)').matches;
  root.innerHTML = `
    <div class="ac">
      <header class="ac-head">
        <div class="ac-head-in">
          <button type="button" class="ac-x" data-role="close" aria-label="${esc(tt('대화 닫기', 'Close chat'))}">${ICON.close}</button>
          <h1 class="ac-title" data-role="title">${esc(tt('오늘 밤 정하기', 'Plan tonight'))}</h1>
          <p class="ac-step num" data-role="step" aria-live="polite"></p>
        </div>
        <div class="ac-bar" data-role="bar-wrap" aria-hidden="true"><span data-role="bar"></span></div>
      </header>
      <div class="ac-trip-bar" data-role="trip-bar" hidden></div>
      <ol class="ac-log" data-role="log" aria-label="${esc(tt('대화', 'Conversation'))}"></ol>
      <p class="sr-only" data-role="live" aria-live="polite"></p>
      <div class="ac-err" data-role="err" aria-live="assertive"></div>
      <div class="ac-dock">
        <form class="ac-input" data-role="form" novalidate>
          <label class="sr-only" for="chat-in">${esc(t('chat.inputLabel'))}</label>
          <textarea id="chat-in" rows="1" maxlength="600" placeholder="${esc(tt('직접 말해도 돼요', 'Or just type here'))}" enterkeyhint="send"${kbd ? ' aria-describedby="chat-hint"' : ''}></textarea>
          <button type="submit" class="ac-send" data-role="send" aria-label="${esc(t('chat.send'))}">${img('send', 20)}</button>
          ${kbd ? `<p class="sr-only" id="chat-hint">${esc(tt('Enter로 보내고 Shift+Enter로 줄을 바꿔요.', 'Enter sends, Shift+Enter adds a line.'))}</p>` : ''}
        </form>
      </div>
    </div>`;

  const $ = (s) => root.querySelector(s);
  const log = $('[data-role="log"]');
  const input = $('#chat-in');
  const errEl = $('[data-role="err"]');
  const live = (s) => { const el = $('[data-role="live"]'); if (el) el.textContent = s; };

  const confirmIdx = () => { for (let i = chat.length - 1; i >= 0; i -= 1) if (chat[i].role === 'assistant' && chat[i].meta && chat[i].meta.form) return i; return -1; };
  const lastAI = () => { for (let i = chat.length - 1; i >= 0; i -= 1) if (chat[i].role === 'assistant') return i; return -1; };
  const userText = () => chat.filter((m) => m.role === 'user' && !m.hidden && !isConfirmPhrase(m.content)).map((m) => m.content).join('\n');

  /** 진행: 마지막 질문의 남은 조건 수로 "n / 6". 조건이 다 모이면 6 / 6. */
  function step() {
    for (let i = chat.length - 1; i >= 0; i -= 1) {
      const meta = chat[i].role === 'assistant' && chat[i].meta;
      if (!meta) continue;
      if (meta.form || (meta.packages && meta.packages.length)) return STEPS;
      if (meta.ask && Array.isArray(meta.ask.missing)) return Math.max(1, Math.min(STEPS, STEPS - meta.ask.missing.length + 1));
      if (meta.ask && meta.ask.slot && ASK_ORDER.includes(meta.ask.slot)) return ASK_ORDER.indexOf(meta.ask.slot) + 1;
    }
    return 1;
  }
  function drawStep() {
    const stepEl = $('[data-role="step"]');
    const barWrap = $('[data-role="bar-wrap"]');
    if (tripBooking) {
      if (stepEl) stepEl.hidden = true;
      if (barWrap) barWrap.hidden = true;
      return;
    }
    if (stepEl) stepEl.hidden = false;
    if (barWrap) barWrap.hidden = false;
    const n = step();
    stepEl.innerHTML = `<span class="sr-only">${esc(tt('진행', 'Progress'))} </span>${n} / ${STEPS}`;
    $('[data-role="bar"]').style.width = `${(n / STEPS) * 100}%`;
  }

  function drawTripBar() {
    const bar = $('[data-role="trip-bar"]');
    const titleEl = $('[data-role="title"]');
    if (titleEl) titleEl.textContent = tripBooking ? '내 일정 묻기' : tt('오늘 밤 정하기', 'Plan tonight');
    if (input) input.placeholder = tripBooking ? '예약한 일정에 대해 물어보세요' : tt('직접 말해도 돼요', 'Or just type here');
    if (!bar) return;
    const target = tripBooking || availBooking;
    if (!target) { bar.hidden = true; bar.innerHTML = ''; return; }
    bar.hidden = false;
    bar.innerHTML = conciergeTripBarHTML(target, { activeMode: !!tripBooking });
  }

  function tripGreeting(b) {
    const summary = bookingBannerSummary(b);
    const content = summary
      ? `${summary} 예약 일정에 대해 궁금한 점을 물어보세요.`
      : '예약한 일정에 대해 궁금한 점을 물어보세요.';
    return { role: 'assistant', content, meta: { local: true, cards: [], tripAsks: true } };
  }

  function enterTripMode() {
    if (!availBooking || busy) return;
    savedPlanChat = chat.slice();
    tripBooking = availBooking;
    chat = [tripGreeting(tripBooking)];
    errEl.innerHTML = '';
    drawTripBar();
    draw();
    window.scrollTo({ top: 0 });
  }

  function exitTripMode() {
    if (!tripBooking || busy) return;
    tripBooking = null;
    chat = Array.isArray(savedPlanChat) && savedPlanChat.length ? savedPlanChat.slice() : [];
    savedPlanChat = null;
    errEl.innerHTML = '';
    drawTripBar();
    if (!chat.length) start();
    else draw();
    window.scrollTo({ top: 0 });
  }

  function confirmHTML(m, i) {
    const meta = m.meta;
    const rows = conditionRows(meta.form, meta.request, { events, packages: canReuse(meta) ? meta.packages : null });
    return `<li class="ac-turn ac-confirm"><section class="ac-card" aria-labelledby="cf-h-${i}">
      <h3 class="ac-cf-h" id="cf-h-${i}">${esc(tt('말씀하신 조건을 이렇게 읽었어요', 'Here is what I understood'))}</h3>
      <dl class="ac-cf-rows">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(noVirtual(v))}</dd></div>`).join('')}</dl>
      <div class="ac-cf-acts">
        <button type="button" class="ac-btn ac-btn-primary" data-confirm="${i}">${esc(tt('이대로 코스 보기', 'See courses'))}</button>
        <button type="button" class="ac-btn ac-btn-gray" data-edit="${i}" aria-haspopup="dialog">${esc(tt('조건 고치기', 'Edit details'))}</button>
      </div>
      <p class="ac-cf-status" role="status" aria-live="polite" data-cf-status="${i}"></p>
    </section></li>`;
  }

  /** 마지막 추천 답 위에 공연장 주변 지하철 카드(#403): 부가 정보라 한 줄 요약으로 접어 두고 누르면 펼친다. */
  function fillVenueNow() {
    const el = log.querySelector('[data-vn]');
    const m = el && chat[Number(el.dataset.vn)];
    const req = m && m.meta && m.meta.request;
    if (!req) return;
    const i = el.dataset.vn;
    fillWhenReady(() => null, venueNowForRequest(req).then((h) => {
      const target = log.querySelector(`[data-vn="${i}"]`);
      if (!target || !h) return '';
      const tmp = document.createElement('div');
      tmp.innerHTML = h;
      const head = tmp.querySelector('.vn-h');
      const summary = (head && head.textContent.trim()) || tt('공연장 오늘 밤 상황', 'Tonight around the venue');
      const open = !!(m.meta && m.meta.openFolds && m.meta.openFolds[`vn-${i}`]);
      target.innerHTML = foldWrap(`vn-${i}`, summary, h, open, summary);
      return '';
    }));
  }
  function pkgsBlock(items, msgIndex, { expanded = false, initial = 2, labelText = '', openRevs = {} } = {}) {
    // '코스 N개 더 보기' 회색 단추는 뺐다(12-18 사장님): 코스는 많아야 3개라 모두 보인다
    const { visible } = slicePackages(items, { expanded: true, initial });
    if (!visible.length) return '';
    const listHTML = `<ol class="ac-pkgs${visible.length >= 2 ? ' is-multi' : ''}" aria-label="${esc(labelText)}">${visible.map((p, idx) => {
      const k = `${msgIndex}-${idx}`;
      return pkgCard(p, msgIndex, k, !!openRevs[k]);
    }).join('')}</ol>`;
    return listHTML;
  }
  /** 모델이 질문을 살짝 바꿔 말한 줄('내려가는데, 실내 위주로 짤까요?' vs '내려가요. 실내 위주로 짤까요?')도 같은 질문으로 본다.
   *  끝의 물음 문장이 같고 앞부분(글자·숫자만 12자)이 같으면 카드 아래 질문 한 번만 남긴다. */
  function sameQuestion(line, qMain) {
    const norm = (x) => String(x || '').replace(/[^\p{L}\p{N}]/gu, '');
    const tail = (x) => { const t = String(x || '').trim(); const m = /([^.,!?。]*\?)\s*$/u.exec(t); return m ? norm(m[1]) : ''; };
    const a = tail(line);
    if (!a || a.length < 5 || a !== tail(qMain)) return false;
    return norm(line).slice(0, 12) === norm(qMain).slice(0, 12);
  }
  function aiHTML(m, i, isLast) {
    const meta = m.meta || {};
    const pkgs = meta.packages || [];
    const ask = meta.ask || null;
    const sugg = isLast && Array.isArray(meta.suggestions) ? meta.suggestions : [];
    const suggTitle = meta.suggestionsTitle || tt('오늘 같은 밤엔 이렇게 많이 가요.', 'On nights like this, people usually go for');
    const q = ask && ask.question ? String(ask.question).trim() : '';
    // 들여쓰기는 목록 중첩에 쓰이니 남기고, 비교는 trim 한 값으로 한다
    const T = (x) => x.trim();
    let lines = String(m.content || '').split('\n').filter((x) => T(x)).map((x) => x.replace(/\s+$/, ''));
    // 질문과 제안 제목은 카드 아래 제자리에 한 번만(예시 답·안내 문구가 덧붙은 중복도 떼어 낸다)
    if (q) {
      const stripHint = (s) => s
        .replace(/\s*정하기 어려우면\s*'알아서'라고 하셔도 돼요\.?\s*$/u, '')
        .replace(/\s*If you're not sure,\s*just say 'up to you'\.?\s*$/i, '')
        .trim();
      const qMain = stripHint(q);
      const qMark = qMain.indexOf('?');
      const qStem = qMark >= 9 ? qMain.slice(0, qMark + 1).trim() : '';
      const dropFrom = (x, needle) => {
        const idx = x.indexOf(needle);
        if (idx < 0) return x;
        const before = x.slice(0, idx).replace(/\s+$/, '');
        const after = x.slice(idx + needle.length).trim()
          .replace(/^'[^']*'(?:\s*,\s*'[^']*')*\s*처럼[^.]*\.?\s*/u, '')
          .replace(/^(?:For example|Answer)\s+'.*$/i, '')
          .replace(/^정하기 어려우면\s*'알아서'라고 하셔도 돼요\.?\s*/u, '')
          .replace(/^If you're not sure,\s*just say 'up to you'\.?\s*/i, '')
          .trim();
        return [before, after].filter(Boolean).join(' ').replace(/\s+$/, '');
      };
      lines = lines
        .map((x) => {
          let cur = x;
          for (const needle of [q, qMain, qStem]) {
            if (needle && needle.length >= 10 && cur.includes(needle)) cur = dropFrom(cur, needle);
          }
          return cur;
        })
        .filter((x) => T(x) && T(x) !== q && T(x) !== qMain && !q.includes(T(x)) && !sameQuestion(x, qMain));
    }
    if (sugg.length) lines = lines.filter((x) => T(x) !== suggTitle);
    if (pkgs.length) lines = compactReplyLines(lines, pkgs);
    const openFolds = meta.openFolds || {};
    const openRevs = meta.openRevs || {};
    const cards = (Array.isArray(meta.cards) ? meta.cards : []).map((c, k) => cardHTML(c, `${i}-${k}`, pkgs.length > 0, openFolds)).filter(Boolean);
    const quick = isLast ? quickReplies(ask, en) : [];
    const trace = meta.local ? '' : traceHTML(meta, { key: String(i), open: !!meta.traceOpen }); // AI가 한 일 줄(확인 15): 답 바로 위, 대화 폭 전체
    // 첫 코스는 답 아래 자세한 일정(확인 13 A안, #394)으로, 나머지 코스는 처음 1개(전체 2코스)만 보이고 나머지는 "코스 N개 더 보기"로 펼친다
    const others = pkgs.slice(1);
    const othersHTML = others.length ? `<p class="ci-alt">${esc(tt(`다른 코스도 ${others.length}개 있어요`, `${others.length} more plans`))}</p>
      ${pkgsBlock(others, i, { expanded: !!meta.pkgsExpanded, initial: 1, labelText: tt('다른 코스', 'Other plans'), openRevs })}` : '';
    const itin = pkgs.length ? itinHTML(pkgs[0], i, { party: partyAt(i), sources: (meta.tool_calls || []).filter((c) => c && c.ok !== false).length, more: othersHTML }) : '';
    return `${trace ? `<li class="ac-turn ac-trace">${trace}</li>` : ''}<li class="ac-turn ac-ai" data-ai-turn="${i}">${MALANG_AVA}<div class="ac-body">
      <p class="sr-only">${esc(tt('AI 답변', 'AI reply'))}</p>
      ${mdLines(lines, { map: noVirtual })}
      ${cards.join('')}
      ${pkgs.length && isLast ? `<div class="ac-vn" data-vn="${i}"></div>` : ''}
      ${pkgs.length && !itin ? pkgsBlock(pkgs, i, { expanded: !!meta.pkgsExpanded, initial: 2, labelText: tt('추천 패키지', 'Suggested packages'), openRevs }) : ''}
      ${meta.tripAsks && isLast ? `<ul class="ai-asks">${PRE_TRIP_ASKS.map(([, labelText]) => `<li><button type="button" data-say="${esc(labelText)}">${esc(labelText)}${ICON.chevR}</button></li>`).join('')}</ul>` : ''}
      ${sugg.length ? `<p class="ac-say">${esc(suggTitle)}</p>
        <ul class="ac-sugg" aria-label="${esc(tt('먼저 제안하는 코스', 'Suggested plans'))}">${sugg.slice(0, 3).map((s, k) => {
          const rec = (s && typeof s === 'object' && s.recommended) || (k === 0 && !sugg.some((x) => x && typeof x === 'object' && x.recommended));
          return `<li><button type="button" class="ac-row${rec ? ' is-rec' : ''}" data-say="${esc(sendText(s))}"><span>${esc(noVirtual(label(s)))}</span>${img(rec ? 'chev-blue' : 'chev-gray', 18)}</button></li>`;
        }).join('')}</ul>` : ''}
      ${q ? `<p class="ac-say">${esc(noVirtual(q))}</p>` : ''}
      ${quick.length ? `<div class="ac-pills" role="group" aria-label="${esc(tt('빠른 답', 'Quick replies'))}">
        ${quick.map((o) => `<button type="button" class="ac-pill${o.rec ? ' is-rec' : ''}" data-say="${esc(o.text)}">${esc(noVirtual(o.label))}</button>`).join('')}
        <button type="button" class="ac-pill is-out" data-role="type">${esc(tt('+ 직접 입력', '+ Type my own'))}</button>
      </div>` : ''}
    </div></li>${itin ? `<li class="ac-turn ac-itin">${itin}</li>` : ''}`;
  }

  function userHTML(m) {
    return `<li class="ac-turn ac-me"><p class="sr-only">${esc(tt('내 메시지', 'You said'))}</p><p class="ac-mine">${esc(m.content)}</p></li>`;
  }

  function partyAt(k) { const m = chat[Number(k)]; const r = (m && m.meta && m.meta.request) || {}; return Number(r.party_size) || null; }

  function drawMaps() {
    if (!mapsOk && log.querySelector('[data-minimap], [data-itin-map]')) { mapsLib.then(() => { if (!gone) drawMaps(); }); return; }
    while (maps.length) { try { maps.pop().remove(); } catch (_) { /* gone */ } }
    log.querySelectorAll('[data-minimap]').forEach((el) => {
      if (el.closest('[hidden]')) return;
      const [i, k] = el.dataset.minimap.split('-').map(Number);
      const c = chat[i] && chat[i].meta && chat[i].meta.cards && chat[i].meta.cards[k];
      if (!c || !window.L) { el.remove(); return; }
      const pts = (c.items || []).slice(0, 5).map((x, n) => (typeof x.lat === 'number' && typeof x.lng === 'number' ? { n: n + 1, ll: [x.lat, x.lng] } : null)).filter(Boolean);
      const map = createMap(el, { center: pts[0].ll, zoom: 15, interactive: false, label: tt('찾은 곳 지도', 'Map of places') });
      if (!map) { el.remove(); return; }
      const L = window.L;
      pts.forEach((p) => L.marker(p.ll, { icon: L.divIcon({ className: 'ac-pin', html: `<span>${p.n}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] }), keyboard: false, interactive: false }).addTo(map));
      if (pts.length > 1) fit(map, L.latLngBounds(pts.map((p) => p.ll)), { padding: [20, 20], maxZoom: 16 });
      maps.push(map);
    });
    maps.push(...drawItinMaps(log, (k) => { const m = chat[k]; return m && m.meta && Array.isArray(m.meta.packages) ? m.meta.packages[0] : null; }));
  }

  function draw() {
    const ci = confirmIdx();
    const li = lastAI();
    const out = [];
    chat.forEach((m, i) => {
      if (m.hidden) return;
      out.push(m.role === 'user' ? userHTML(m) : aiHTML(m, i, i === li && !busy));
      if (i === ci) out.push(confirmHTML(m, i));
    });
    if (chat.filter((m) => m.role === 'user' && !m.hidden).length >= 2) {
      out.push(`<li class="ac-turn ac-reset"><button type="button" class="ac-textbtn" data-role="reset">${esc(tt('처음부터 다시', 'Start over'))}</button></li>`);
    }
    log.innerHTML = out.join('');
    fillVenueNow();
    drawStep();
    drawMaps();
  }
  eventsReady.then(() => { if (confirmIdx() >= 0) draw(); });

  function persist() {
    if (tripBooking) return;
    const chatPackages = {};
    chat.forEach((m, i) => { if (m.meta && m.meta.packages) chatPackages[i] = m.meta.packages; });
    setState({ chat, chatPackages });
  }

  function scrollEnd() {
    const behavior = scrollBehavior(matchMedia('(prefers-reduced-motion: reduce)').matches);
    requestAnimationFrame(() => {
      window.scrollTo({ top: document.documentElement.scrollHeight, behavior });
    });
  }

  function scrollToReply(msgIndex) {
    const behavior = scrollBehavior(matchMedia('(prefers-reduced-motion: reduce)').matches);
    requestAnimationFrame(() => {
      const el = log.querySelector(`[data-ai-turn="${msgIndex}"]`) || log.querySelector('.ac-ai:last-of-type');
      const head = root.querySelector('.ac-head');
      const headHeight = head ? Math.max(0, head.getBoundingClientRect().bottom) : 0;
      const replyTop = el ? el.getBoundingClientRect().top + window.scrollY : null;
      const top = calcReplyScrollTop({
        replyTop,
        scrollHeight: document.documentElement.scrollHeight,
        viewportHeight: window.innerHeight,
        headHeight,
        gap: 12,
      });
      window.scrollTo({ top, behavior });
    });
  }

  function resolveForm(req) {
    const home = { ...DEFAULT_FORM, ...(getState().form || {}) };
    const form = formFromRequest(req, home);
    let said = null;
    chat.forEach((m) => { if (m.role === 'user') said = showIntent(m.content) || said; });
    form.mode = said || (req && req.mode === 'foreign' ? req.mode : home.mode);
    if (form.mode === 'event') form.event_id = home.event_id || (req && req.event_id) || null;
    else form.event_id = null;
    if (said && said !== home.mode) setState({ form: { ...home, mode: form.mode, event_id: form.mode === 'event' ? form.event_id : home.event_id } });
    return form;
  }

  /** onEvent 가 있으면 스트림(#378)으로 진행을 받는다. 스트림을 못 쓰면 같은 요청을 /api/concierge 로(남은 시간 안에서). */
  async function askAI(onEvent) {
    if (!(await hasEndpoint('/api/concierge'))) return null;
    const messages = chat.map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content })).slice(-12);
    while (messages.length && messages[0].role !== 'user') messages.shift();
    if (tripBooking) {
      return requestBookingConcierge(tripBooking, messages, { ruleOnly: false, onEvent, usePosition: shouldUsePosition(tripBooking) });
    }
    const f = getState().form || {};
    let said = null;
    chat.forEach((m) => { if (m.role === 'user') said = showIntent(m.content) || said; });
    const daily = (said || f.mode) === 'daily';
    const sp = f.startPlace; // 공연 없이 고른 출발지(전국, #375)
    const at = daily ? (sp && typeof sp.lat === 'number' ? { area: 'auto', center: { lat: sp.lat, lng: sp.lng, ...(sp.name ? { name: sp.name } : {}) } } : null) : eventArea(events.find((e) => e.id === f.event_id));
    const body = { messages, area: (at && at.area) || 'jamsil', ...(at && at.center ? { center: at.center } : {}), lang: getLang(), event_id: !daily && f.event_id ? f.event_id : null, ...ticketContext(f) };
    const t0 = Date.now();
    if (onEvent) {
      try { return await streamConcierge(body, onEvent, { timeout: AI_TIMEOUT_MS }); } catch (e) { if (!e || !e.stream) throw e; }
    }
    return withTimeout(api.post('/api/concierge', body), Math.max(3000, AI_TIMEOUT_MS - (Date.now() - t0)));
  }

  function localAsk(parsed) {
    const m = (parsed && parsed.parsed && parsed.parsed.matched) || {};
    const f = getState().form || {};
    let said = null;
    chat.forEach((c) => { if (c.role === 'user') said = showIntent(c.content) || said; });
    const answered = new Set();
    chat.forEach((c, i) => {
      const s = c.role === 'assistant' && c.meta && c.meta.ask && c.meta.ask.slot;
      if (s && chat[i + 1] && chat[i + 1].role === 'user') answered.add(s);
    });
    const event = said === 'event' || m.mode === 'event' || (!said && f.mode === 'event' && !!f.event_id);
    const has = {
      show: !!(said || m.mode || (f.mode === 'event' && f.event_id)), party: !!m.party_size, budget: !!m.budget_per_person,
      time: !!m.duration_min && (!!m.time || event), home: !!m.home, prefs: !!m.prefs,
    };
    const missing = ASK_ORDER.filter((k) => !has[k] && !answered.has(k));
    const slot = missing[0];
    return slot ? { slot, question: tt(...ASK_Q[slot]), missing } : null;
  }

  async function send(text, { hidden = false } = {}) {
    const content = String(text || '').trim();
    if (!content || busy) return;
    errEl.innerHTML = '';
    const ci = confirmIdx();
    if (ci >= 0 && isConfirmPhrase(content)) {
      chat.push({ role: 'user', content });
      persist();
      draw();
      confirm(ci);
      return;
    }
    busy = true;
    chat.push({ role: 'user', content, ...(hidden ? { hidden: true } : {}) });
    draw();
    const pending = document.createElement('li');
    pending.className = 'ac-turn ac-ai ac-pending';
    pending.innerHTML = `${MALANG_AVA.replace('malang-base', 'malang-thinking')}<div class="ac-body" data-role="live-box"></div>`;
    log.appendChild(pending);
    // 답을 기다리는 동안 전체 화면 로딩 대신 이 자리에 AI가 하는 일을 한 줄씩(#378). 답이 오면 'AI가 한 일' 줄로 접힌다
    const box = pending.querySelector('[data-role="live-box"]');
    const liveSteps = createLive((st) => { box.innerHTML = liveHTML(st); if (st.fresh) scrollEnd(); }, { first: hidden ? '오늘 밤을 살펴보는 중' : '질문을 읽고 생각하는 중' });
    box.innerHTML = liveHTML(liveSteps.state);
    scrollEnd();
    const sendBtn = $('[data-role="send"]');
    sendBtn.disabled = true;
    live(t('chat.sending'));
    try {
      const msg = await (async () => {
      let res = null;
      try { res = await askAI((ev) => liveSteps.push(ev)); } catch (_) { res = null; }
      if (!res && tripBooking) {
        const messages = chat.map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content })).slice(-12);
        while (messages.length && messages[0].role !== 'user') messages.shift();
        try { res = await requestBookingConcierge(tripBooking, messages, { ruleOnly: true, usePosition: shouldUsePosition(tripBooking) }); } catch (_) { res = null; }
      }
      let msg;
      if (res && res.reply) {
        const planned = !tripBooking && !res.ask && !!(res.request || (res.packages && res.packages.length));
        const req = planned ? (res.request || {}) : null;
        msg = { role: 'assistant', content: res.reply, meta: {
          packages: planned ? res.packages || null : null, plan_id: res.plan_id || null, tool_calls: res.tool_calls || [], model: res.model || null,
          fallback: !!res.fallback, request: req, ask: tripBooking ? null : (res.ask || null), form: req ? resolveForm(req) : null,
          cards: Array.isArray(res.cards) ? res.cards : [], suggestions: tripBooking ? null : suggestionsOf(res), suggestionsTitle: res.suggestions_title || null,
        } };
      } else if (tripBooking) {
        msg = { role: 'assistant', content: '지금은 AI가 답하지 못했어요. 잠시 뒤 다시 물어봐 주세요.', meta: { packages: null, tool_calls: [], model: null, fallback: true, request: null, ask: null, form: null, cards: [] } };
      } else {
        const parsed = await api.post('/api/parse', { text: userText() || content });
        const ask = localAsk(parsed);
        msg = ask ? { role: 'assistant', content: ask.question, meta: { packages: null, tool_calls: [], model: null, fallback: true, request: null, ask, form: null, cards: [] } }
          : { role: 'assistant',
            content: tt('말씀하신 내용을 바로 읽었어요. 맞으면 코스를 보여 드릴게요.', 'I read your message directly. If it looks right, I will show courses.'),
            meta: { packages: null, tool_calls: [], model: null, fallback: true, request: parsed || {}, form: resolveForm(parsed || {}), cards: [] } };
      }
      return msg;
      })();
      await liveSteps.finish(); // 쌓인 단계를 다 보여 준 뒤 답으로 바꾼다
      pending.remove();
      chat.push(msg);
      persist();
      busy = false;
      await Promise.race([eventsReady, new Promise((ok) => setTimeout(ok, 1500))]);
      draw();
      scrollToReply(chat.length - 1);
      const card = log.querySelector('.ac-confirm');
      if (card && msg.meta.form) enter(card);
      live(`${tt('AI 답변', 'AI reply')}: ${String(msg.content || '').split('\n')[0].slice(0, 200)}${msg.meta.form ? tt(' 확인할 조건이 아래에 있어요.', ' Details to confirm are below.') : ''}`);
    } catch (err) {
      pending.remove();
      chat.pop();
      busy = false;
      if (!hidden) input.value = content;
      draw();
      errorBlock(errEl, err, () => { input.value = ''; send(content, { hidden }); });
    } finally {
      busy = false;
      sendBtn.disabled = false;
    }
  }

  function canReuse(meta) {
    const r = meta.request || {};
    return !meta.edited && (meta.packages || []).length > 0 && !!meta.plan_id && r.mode === meta.form.mode
      && (meta.form.mode !== 'event' || !r.event_id || !meta.form.event_id || r.event_id === meta.form.event_id);
  }

  async function confirm(i) {
    const m = chat[i];
    if (!m || !m.meta || !m.meta.form || busy) return;
    busy = true;
    const meta = m.meta;
    const statusEl = log.querySelector(`[data-cf-status="${i}"]`);
    const btns = log.querySelectorAll(`[data-confirm="${i}"], [data-edit="${i}"]`);
    btns.forEach((b) => { b.disabled = true; });
    const stop = stages(statusEl, [tt('고른 조건으로 동선을 짜고 있어요', 'Planning with your choices')]);
    try {
      let packages;
      let request;
      if (canReuse(meta)) {
        packages = meta.packages.map((p) => ({ ...p, plan_id: p.plan_id || meta.plan_id }));
        request = meta.request;
        await wave(() => Promise.resolve(), 'plan', HOLD); // 이미 받은 동선이라 요청은 없지만, 확정 순간에는 파도를 보여 준다
      } else {
        await eventsReady;
        const req = requestFromForm(meta.form, events, meta.request || {});
        const res = await wave(() => api.post('/api/plan', req), 'plan', HOLD);
        packages = (res && res.packages) || [];
        request = (res && res.request) || req;
      }
      setState({ request, packages, text: userText().replace(/\n/g, ' '), form: { ...meta.form }, gender: meta.form.gender || null });
      location.hash = '#/packages';
    } catch (err) {
      if (statusEl) statusEl.textContent = '';
      errorBlock(errEl, err, () => confirm(i));
    } finally {
      stop();
      busy = false;
      btns.forEach((b) => { if (b.isConnected) b.disabled = false; });
    }
  }

  /** 빈 대화의 첫 말: 서버를 부르지 않고 바로 그린다. 고른 공연·저장한 집이 있으면 그걸로 말을 건다.
   *  role은 assistant라 askAI가 앞쪽 assistant 줄을 떼어 서버에는 가지 않는다(사용자 말로도 보내지 않음). */
  function greeting() {
    const f = { ...DEFAULT_FORM, ...(getState().form || {}) };
    const ev = !isNoShow(f) && f.event_id ? events.find((e) => e.id === f.event_id) : null;
    let show = ev ? evTitle(ev) : '';
    if (show.length > 16) show = ev.hall || ev.venue_name ? tt(`${ev.hall || ev.venue_name} 공연`, `the show at ${ev.hall || ev.venue_name}`) : '';
    const saved = savedHome();
    const raw = getState().form || {}; // 기본값(magok)이 아니라 손님이 고른 집만 말한다
    const home = (saved && saved.name) || (raw.home && !raw.homeLater ? homeName(f) : '') || '';
    const ask = tt('먹고 싶은 거나 예산을 말해 주세요.', 'Tell me what you feel like eating or your budget.');
    const content = show && home ? tt(`${show} 끝나고 ${home}까지 가는 길에 어디 들를지 같이 정해요. ${ask}`, `Let's plan where to stop after ${show} on your way to ${home}. ${ask}`)
      : show ? tt(`${show} 끝나고 어디 들를지 같이 정해요. ${ask}`, `Let's plan where to stop after ${show}. ${ask}`)
        : home ? tt(`오늘 밤 ${home}까지 가는 길에 어디 들를지 같이 정해요. ${ask}`, `Let's plan where to stop tonight on your way to ${home}. ${ask}`)
          : tt('오늘 밤 어디서 놀고 어떻게 들어갈지 같이 정해요. 보는 공연이나 동네, 먹고 싶은 거나 예산을 말해 주세요.', "Let's plan tonight and your way home. Tell me the show or area, what you feel like, or your budget.");
    const suggestions = show
      ? [tt('가볍게 한잔하고 막차 타기', 'A quick drink, then the last train'), tt('1인 3만 원으로 맛있는 저녁', 'A good dinner for 30,000 won each'), tt('조용한 카페 들렀다 가기', 'A quiet cafe on the way')]
      : [tt('잠실에서 공연 보고 한잔', 'A drink after a show in Jamsil'), tt('공연 없이 홍대에서 저녁', 'Dinner in Hongdae, no show'), tt('1인 3만 원으로 2차까지', 'Two stops for 30,000 won each')];
    return { role: 'assistant', content, meta: { local: true, cards: [], suggestions, suggestionsTitle: tt('이렇게 시작해도 돼요', 'You could start with') } };
  }

  function start() {
    const first = getState().pendingAsk;
    if (first) { setState({ pendingAsk: null }); send(first); return; }
    if (!chat.length) {
      chat.push(greeting());
      draw();
      // 공연 목록이 늦게 오면 첫 말을 공연 이름으로 다시 쓴다(아직 아무 말도 안 했을 때만). 보통은 start()가 목록을 기다린 뒤라 여기서 바뀌지 않는다
      eventsReady.then(() => { if (!gone && chat.length === 1 && chat[0].meta && chat[0].meta.local && chat[0].content !== greeting().content) { chat[0] = greeting(); draw(); } });
    }
  }

  log.addEventListener('click', async (e) => {
    // AI가 한 일 줄(확인 15): 그 자리에서 펼치고, 다시 그려도 펼친 채로 두게 기억한다
    if (onTraceClick(e, (k, open) => { const m = chat[Number(k)]; if (m && m.meta) { m.meta.traceOpen = open; persist(); } })) return;
    // 답 속 일정(#394): 가게 → 장소 패널, 길 전체 보기 → 단계 목록, 공유·복사·다시 답하기
    const itinPkg = (k) => { const m = chat[Number(k)]; return m && m.meta && Array.isArray(m.meta.packages) ? m.meta.packages[0] : null; };
    const pick = (msgI) => (pkg) => {
      const m = chat[msgI];
      if (m && m.meta && m.meta.packages) setState({ packages: m.meta.packages.map((p) => ({ ...p, plan_id: p.plan_id || m.meta.plan_id || null })), request: openRequest(m) });
      location.hash = `#/package/${encodeURIComponent(pkg.id)}`;
    };
    const pl = e.target.closest('[data-itin-place]');
    if (pl) {
      const [k, order] = pl.dataset.itinPlace.split(':').map(Number);
      const pkg = itinPkg(k);
      if (pkg) openPlace(pkg, order, { onAlt: (txt) => send(txt), onPick: pick(k), party: partyAt(k) });
      return;
    }
    const rt = e.target.closest('[data-itin-route]');
    if (rt) { const k = Number(rt.dataset.itinRoute); const pkg = itinPkg(k); if (pkg) openRoute(pkg, { onPick: pick(k), party: partyAt(k) }); return; }
    const act = e.target.closest('[data-itin-act]');
    if (act) {
      const [what, k] = act.dataset.itinAct.split(':');
      const pkg = itinPkg(k);
      if (!pkg) return;
      if (what === 'redo') {
        let q = null;
        for (let j = Number(k) - 1; j >= 0; j -= 1) if (chat[j].role === 'user') { q = chat[j].content; break; }
        if (q) send(q);
      } else if (what === 'copy') {
        try { await navigator.clipboard.writeText(itinText(pkg)); toast(tt('일정을 복사했어요', 'Plan copied')); } catch (_) { toast(tt('복사하지 못했어요', 'Could not copy')); }
      } else shareText(itinText(pkg), tt('N차로 오늘 밤 일정', 'Tonight on N차로'));
      return;
    }
    const say = e.target.closest('[data-say]');
    if (say) { send(say.dataset.say); return; }
    if (e.target.closest('[data-role="type"]')) { input.focus(); return; }
    if (e.target.closest('[data-role="reset"]')) {
      if (tripBooking) { chat = [tripGreeting(tripBooking)]; draw(); return; }
      chat = []; persist(); draw(); start(); return;
    }
    const moreBtn = e.target.closest('[data-pkgs-more]');
    if (moreBtn) {
      const idx = Number(moreBtn.dataset.pkgsMore);
      const m = chat[idx];
      if (m && m.meta) {
        m.meta.pkgsExpanded = !m.meta.pkgsExpanded;
        persist();
        draw();
      }
      return;
    }
    const revBtn = e.target.closest('[data-rev]');
    if (revBtn) {
      const key = revBtn.dataset.rev;
      const list = root.querySelector(`#rev-${CSS.escape(key)}`);
      if (list) {
        const open = list.hidden;
        list.hidden = !open;
        revBtn.setAttribute('aria-expanded', String(open));
        const span = revBtn.querySelector('span');
        if (span) span.textContent = reviewToggleLabel(Number(revBtn.dataset.revCount) || 0, open, en);
        const idx = Number(String(key).split('-')[0]);
        const m = chat[idx];
        if (m && m.meta) {
          m.meta.openRevs = { ...(m.meta.openRevs || {}), [key]: open };
          persist();
        }
      }
      return;
    }
    const foldBtn = e.target.closest('[data-fold]');
    if (foldBtn) {
      const key = foldBtn.dataset.fold;
      const body = root.querySelector(`#fold-${CSS.escape(key)}`);
      if (body) {
        const open = body.hidden;
        body.hidden = !open;
        foldBtn.setAttribute('aria-expanded', String(open));
        foldBtn.textContent = open ? tt('접기', 'Hide') : tt('보기', 'Show');
        const idxMatch = String(key).match(/-(\d+)/);
        const m = idxMatch ? chat[Number(idxMatch[1])] : null;
        if (m && m.meta) {
          m.meta.openFolds = { ...(m.meta.openFolds || {}), [key]: open };
          persist();
        }
        if (open && body.querySelector('[data-minimap]')) drawMaps();
      }
      return;
    }
    const src = e.target.closest('[data-src]');
    if (src) {
      const list = root.querySelector(`#src-${CSS.escape(src.dataset.src)}`);
      if (list) { list.hidden = !list.hidden; src.setAttribute('aria-expanded', String(!list.hidden)); src.textContent = list.hidden ? tt('보기', 'Show') : tt('접기', 'Hide'); }
      return;
    }
    const c = e.target.closest('[data-confirm]');
    if (c) { confirm(Number(c.dataset.confirm)); return; }
    const ed = e.target.closest('[data-edit]');
    if (ed) {
      const i = Number(ed.dataset.edit);
      const meta = chat[i] && chat[i].meta;
      if (!meta || !meta.form) return;
      await eventsReady;
      const form = { ...meta.form, prefs: [...(meta.form.prefs || [])] };
      openConditions({ form, events, onClose: (f) => {
        meta.form = f; meta.edited = true;
        persist(); draw();
        log.querySelector(`[data-confirm="${i}"]`)?.focus({ preventScroll: true });
      } });
      return;
    }
    const a = e.target.closest('[data-open]');
    if (!a) return;
    const m = chat[Number(a.dataset.msg)];
    if (m && m.meta && m.meta.packages) setState({ packages: m.meta.packages.map((p) => ({ ...p, plan_id: p.plan_id || m.meta.plan_id || null })), request: openRequest(m) });
  });

  $('[data-role="close"]').addEventListener('click', () => { location.hash = '#/start'; });
  $('[data-role="trip-bar"]').addEventListener('click', (e) => {
    if (e.target.closest('[data-role="trip-enter"]')) enterTripMode();
    else if (e.target.closest('[data-role="trip-exit"]')) exitTripMode();
  });
  myBookings().then((res) => {
    if (gone) return;
    availBooking = pickActiveBooking(res && res.bookings);
    drawTripBar();
  }).catch(() => {});
  $('[data-role="form"]').addEventListener('submit', (e) => {
    e.preventDefault();
    const v = input.value;
    input.value = '';
    autoSize();
    send(v);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('[data-role="form"]').requestSubmit(); }
  });
  const autoSize = () => { input.style.height = 'auto'; input.style.height = `${Math.min(160, input.scrollHeight)}px`; };
  input.addEventListener('input', autoSize);

  draw();
  if (chat.length) {
    const li = lastAI();
    if (li === chat.length - 1) scrollToReply(li);
    else scrollEnd();
  }
  // 첫 말이 공연 이름을 쓰는데 목록이 아직 안 왔으면 잠깐(0.35초) 기다렸다 한 번에 그린다: 일반 말을 그렸다가 바꾸면 글이 튄다.
  // 그 사이에도 위 막대·입력칸은 이미 떠 있고, 말 자리는 비워 둔 채 높이만 잡힌다(.ac-log flex:1)
  const f0 = getState().form || {};
  if (!chat.length && !getState().pendingAsk && !eventsLoaded && f0.event_id && f0.mode !== 'daily') {
    Promise.race([eventsReady, new Promise((ok) => setTimeout(ok, 350))]).then(() => { if (!gone) start(); });
  } else start();

  return () => { gone = true; while (maps.length) { try { maps.pop().remove(); } catch (_) { /* gone */ } } };
}
