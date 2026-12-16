// 홈 ①·② 맨 위 줄(Figma 79:463): 티켓 로고 + 메뉴. 휴대폰에서만 보이고, 넓은 화면은 위쪽 공통 바를 그대로 쓴다.
import { tt } from './i18n.js';
import { esc } from './format.js';

export function homeBarHTML() {
  return `<div class="home-bar">
    <a class="hb-brand" href="#/start" aria-label="${esc(tt('N차로 홈', 'N-cha-ro home'))}"><img src="assets/logo-ticket.svg" alt="" width="36" height="24"><span>N차로</span></a>
    <button type="button" class="hb-menu" data-role="open-menu" aria-label="${esc(tt('메뉴', 'Menu'))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 7h15M4.5 12h15M4.5 17h15"/></svg></button>
  </div>`;
}

export function bindHomeBar(root) {
  root.querySelector('[data-role="open-menu"]')?.addEventListener('click', () => document.querySelector('.topbar [data-role="menu"]')?.click());
}
