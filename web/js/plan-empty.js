// 코스 고르기(#/packages)를 계획 없이 열었을 때의 빈 상태. 내 예약 빈 상태(my-night.js)와 같은 조각을 쓴다:
// 3단계 미리보기 줄, 곧 있는 공연 3개("코스 만들기"), 큰 단추. my.js 는 건드리지 않고 my-night.js 의 내보낸 함수만 가져다 쓴다.
import { tt } from './i18n.js';
import { esc } from './format.js';
import { api } from './api.js';
import { getState, setState } from './state.js';
import { soonEvents, soonRowsHTML } from './my-night.js';

export function planEmptyHTML() {
  const step = (k, v, last) => `<li class="mn-st${last ? ' is-last' : ''}"><i aria-hidden="true"></i><b>${esc(k)}</b><span>${esc(v)}</span></li>`;
  return `<div class="mn mn-empty pk-empty">
    <h1 class="mn-title" tabindex="-1" data-role="h1">${esc(tt('코스 고르기', 'Choose a route'))}</h1>
    <div class="mn-e-grid">
      <div class="mn-e-main">
        <h2 class="mn-e-h">${esc(tt('아직 만든 코스가 없어요', 'No route yet'))}</h2>
        <p class="mn-e-p">${esc(tt('공연을 고르면 끝난 뒤 들를 가게와 막차까지 한 번에 짜 드려요.', 'Pick a show and we plan the stops after it, up to the last train.'))}</p>
        <ol class="mn-steps" aria-label="${esc(tt('코스는 이렇게 만들어져요', 'How a route is made'))}">
          ${step(tt('공연 끝', 'Show ends'), tt('공연장 앞에서 출발', 'Leave from the venue'))}
          ${step(tt('1차·2차', 'Stops'), tt('자리 잡아 둘 가게', 'Seats we can hold'))}
          ${step(tt('막차까지', 'Last train'), tt('집까지 가는 길', 'The way home'), true)}
        </ol>
        <a class="btn btn-primary mn-btn mn-e-go" href="#/start">${esc(tt('공연 고르고 코스 만들기', 'Pick a show and plan'))}</a>
      </div>
      <section class="mn-soon" data-role="soon" aria-labelledby="mn-soon-h" hidden><h2 class="mn-h" id="mn-soon-h">${esc(tt('곧 있는 공연', 'Coming up'))}</h2><div class="mn-list" data-role="soon-list"></div></section>
    </div>
  </div>`;
}

/** 곧 있는 공연 3개를 채운다(없으면 칸을 숨긴 채로 둔다). 누르면 그 공연을 골라 홈으로. */
export function fillPlanSoon(root) {
  const box = root.querySelector('[data-role="soon"]');
  if (!box) return;
  api.events().then((evs) => {
    const items = soonEvents(evs);
    if (!box.isConnected || !items.length) return;
    box.querySelector('[data-role="soon-list"]').innerHTML = soonRowsHTML(items);
    box.hidden = false;
    root.querySelector('.mn-empty')?.classList.add('has-soon');
    box.querySelectorAll('[data-mn-event]').forEach((btn) => btn.addEventListener('click', () => {
      const e = items.find((x) => x.id === btn.dataset.mnEvent);
      if (!e) return;
      const form = { ...((getState() || {}).form || {}), mode: 'event', event_id: e.id, picked: true };
      if (e.area) form.area = e.area;
      setState({ form });
      location.hash = '#/start';
    }));
  }).catch(() => {});
}
