// 처음 쓰는 사람을 위한 짧은 소개(3장)와 화면별 단계 안내 말풍선(각 1개).
// 상태는 localStorage nc.tour.v1 에 저장(try/catch). auth.js 의 KEEP(/^nc\./)에 걸려 데모 초기화에도 유지된다.
// 발표 시연 보호: ?tour=0, ?nologin, ?demo, 또는 시연 계정(데모) 자동 진입에서는 자동으로 뜨지 않는다.
// 메뉴의 "사용법 다시 보기"는 replay()로 언제든 다시 열 수 있다.
import { esc } from './format.js';
import { getAuth } from './auth.js';

export const TOUR_KEY = 'nc.tour.v1';
const NOLOGIN_SESSION_KEY = 'nc.tour.nologin';

const QR_SAMPLE = '<svg class="tour-qr-svg" viewBox="0 0 21 21" aria-hidden="true" shape-rendering="crispEdges"><rect width="21" height="21" fill="#fff"/><path fill="#191f28" d="M0 0h7v7H0zm1 1v5h5V1zm1 1h3v3H2zM14 0h7v7h-7zm1 1v5h5V1zm1 1h3v3h-3zM0 14h7v7H0zm1 1v5h5v-5zm1 1h3v3H2zM9 1h1v2H9zm2 0h2v1h-2zm-1 3h2v1h-2zm-1 2h1v2H9zm2 1h2v1h-2zM1 9h2v1H1zm3 0h2v2H4zm4 0h2v1H8zm3 0h2v2h-2zm4 0h2v1h-2zm3 0h3v1h-3zM2 11h1v2H2zm4 1h2v1H6zm3-1h2v2H9zm4 1h2v2h-2zm4-1h2v2h-2zm-8 3h2v1H9zm3 0h1v2h-1zm3 1h2v1h-2zm3-1h2v3h-2zM9 16h2v2H9zm3 1h2v1h-2zm4 0h1v2h-1zm-7 2h1v2H9zm3 0h3v2h-3zm5 1h4v1h-4z"/></svg>';

export const INTRO_SLIDES = [
  {
    id: 'ticket',
    title: '공연·경기가 끝난 밤, 한 장의 탑승권으로',
    body: '행사가 끝난 뒤 들를 2차 가게와 집으로 돌아가는 길까지 한 장의 탑승권으로 이어 드려요.',
    visual: `
      <div class="tour-vis tour-vis-pass" aria-hidden="true">
        <div class="tour-pass-top">
          <div class="tour-pass-head">
            <img src="assets/logo-ticket.svg" alt="" width="36" height="24">
            <strong>N차로 탑승권</strong>
          </div>
          <div class="tour-pass-route">
            <span class="tour-pass-city">잠실</span>
            <span class="tour-pass-line"><i></i><img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20"><i></i></span>
            <span class="tour-pass-city">마곡</span>
          </div>
        </div>
        <div class="tour-pass-stub">
          <span>공연 끝 <strong>22:10</strong></span>
          <span>경유 <strong>2곳</strong></span>
          <span>도착 <strong>00:30</strong></span>
        </div>
      </div>`,
  },
  {
    id: 'mix',
    title: '핫플과 숨은 핫플을 섞어서 더 싸게',
    body: '숨은 핫플을 함께 들르면 인기 있는 핫플까지 할인된 가격으로 이용할 수 있어요.',
    visual: `
      <div class="tour-vis tour-vis-map" aria-hidden="true">
        <svg class="tour-route-svg" viewBox="0 0 320 176" role="presentation">
          <path class="tour-grid" d="M0 44H320M0 104H320M0 152H320M64 0V176M160 0V176M256 0V176"/>
          <path class="tour-path-halo" d="M40 132 L116 62 L208 98 L280 42"/>
          <path class="tour-path" d="M40 132 L116 62 L208 98 L280 42"/>
          <circle class="tour-pt tour-pt-start" cx="40" cy="132" r="9"/>
          <circle class="tour-pt tour-pt-stop" cx="116" cy="62" r="13"/>
          <circle class="tour-pt tour-pt-stop" cx="208" cy="98" r="13"/>
          <circle class="tour-pt tour-pt-home" cx="280" cy="42" r="9"/>
          <text class="tour-pt-num" x="116" y="68" text-anchor="middle">1</text>
          <text class="tour-pt-num" x="208" y="104" text-anchor="middle">2</text>
          <text class="tour-map-lbl" x="40" y="162" text-anchor="middle">공연장</text>
          <text class="tour-map-lbl" x="116" y="36" text-anchor="middle">숨은 핫플</text>
          <text class="tour-map-lbl tour-map-lbl-accent" x="208" y="134" text-anchor="middle">핫플 할인</text>
          <text class="tour-map-lbl" x="280" y="22" text-anchor="middle">집</text>
        </svg>
      </div>`,
  },
  {
    id: 'qr',
    title: 'QR 탑승권으로 막차 전 귀가까지',
    body: '결제하면 QR 탑승권이 나와요. 가게에서 보여 주고, 막차 시간에 맞춰 집까지 안내받으세요.',
    visual: `
      <div class="tour-vis tour-vis-qr" aria-hidden="true">
        <div class="tour-qr-frame">${QR_SAMPLE}</div>
        <div class="tour-qr-copy">
          <strong>체크인 QR 탑승권</strong>
          <p>막차 23:52 · 출발 알림</p>
        </div>
      </div>`,
  },
];

export const TOUR_STEPS = {
  start: {
    key: 'start',
    selector: '[data-tour="home-ticket"]',
    text: '여기서 출발·집을 정하면 코스가 바로 나와요',
  },
  packages: {
    key: 'packages',
    selector: '[data-tour="packages-card"]',
    text: '마음에 드는 코스를 누르면 지도와 가격이 보여요',
  },
  detail: {
    key: 'detail',
    selector: '[data-tour="detail-ai"], [data-role="revise"], [data-tour="detail-price"]',
    text: '일부만 바꾸고 싶으면 AI에게 말해 보세요',
  },
  my: {
    key: 'my',
    selector: '[data-tour="my-qr"]',
    text: '가게에서 이 QR을 보여 주세요',
  },
};

const DEFAULT_STATE = () => ({ introDone: false, stopped: false, guided: false, steps: {} });

export function readState() {
  try {
    const raw = localStorage.getItem(TOUR_KEY);
    if (!raw) return DEFAULT_STATE();
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return DEFAULT_STATE();
    return {
      introDone: !!parsed.introDone,
      stopped: !!parsed.stopped,
      guided: !!parsed.guided,
      steps: parsed.steps && typeof parsed.steps === 'object' ? { ...parsed.steps } : {},
    };
  } catch (_) {
    return DEFAULT_STATE();
  }
}

export function writeState(next) {
  try {
    localStorage.setItem(TOUR_KEY, JSON.stringify(next));
  } catch (_) { /* private mode or storage blocked */ }
}

function patchState(patch) {
  const cur = readState();
  const next = {
    ...cur,
    ...patch,
    steps: patch.steps ? { ...cur.steps, ...patch.steps } : cur.steps,
  };
  writeState(next);
  return next;
}

/** 경로 문자열을 투어 키('login' | 'start' | 'packages' | 'detail' | 'my' | '')로 바꾼다. */
export function normalizeRoute(route) {
  const s = String(route || '').replace(/^#/, '').trim();
  if (!s || s === '/' || s === 'start' || s === 'home' || s === '/start') return 'start';
  if (s === 'login' || s === '/login') return 'login';
  if (s === 'packages' || s === '/packages') return 'packages';
  if (s === 'detail' || /^\/?package\//.test(s)) return 'detail';
  if (s === 'my' || /^\/?my(?:\/|$)/.test(s)) return 'my';
  return '';
}

function queryParams() {
  try {
    return new URLSearchParams((typeof location !== 'undefined' && location.search) || '');
  } catch (_) {
    return new URLSearchParams();
  }
}

function isForcedOffByQuery() {
  const q = queryParams();
  const v = q.get('tour');
  if (v === '0' || v === 'false' || v === 'off') return true;
  if (q.has('nologin')) {
    try { sessionStorage.setItem(NOLOGIN_SESSION_KEY, '1'); } catch (_) { /* ignore */ }
    return true;
  }
  if (q.has('demo')) return true;
  try {
    if (sessionStorage.getItem(NOLOGIN_SESSION_KEY) === '1' && q.get('tour') !== '1') return true;
  } catch (_) { /* ignore */ }
  return false;
}

function isForcedOnByQuery() {
  return queryParams().get('tour') === '1';
}

function isDemoAccount() {
  try {
    const auth = getAuth();
    return !!(auth && (auth.kind === 'demo' || auth.kind === 'presenter' || auth.demo === true));
  } catch (_) {
    return false;
  }
}

function prefersReducedMotion() {
  try {
    return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch (_) {
    return false;
  }
}

/** 홈 첫 소개를 막는가: 발표용 주소 플래그 또는 발표자 계정. */
function introOff() {
  if (isForcedOnByQuery()) return false;
  if (isForcedOffByQuery()) return true;
  try { const a = getAuth(); return !!(a && a.kind === 'presenter'); } catch (_) { return false; }
}

/** 자동 표시를 막아야 하는지 판정한다(시연 계정, ?tour=0, ?nologin, ?demo). */
export function isSuppressed({ state = readState(), force = false } = {}) {
  if (force) return false;
  if (isForcedOffByQuery()) return true;
  if (isForcedOnByQuery()) return false;
  // 시연 계정(데모)으로 이미 들어온 경우: 사용자가 소개에서 "시작하기" 또는 "사용법 다시 보기"를 누른 세션(guided)이 아니면 방해하지 않는다.
  if (isDemoAccount() && !state.guided) return true;
  return false;
}

function isVisible(el) {
  if (!el || el.hidden) return false;
  if (typeof el.getBoundingClientRect !== 'function') return true;
  const r = el.getBoundingClientRect();
  if (!r || r.width <= 0 || r.height <= 0) return false;
  if (typeof getComputedStyle === 'function') {
    const cs = getComputedStyle(el);
    if (cs && (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0')) return false;
  }
  return true;
}

export function findTarget(selector, root = document) {
  if (!root || !selector || typeof root.querySelectorAll !== 'function') return null;
  const parts = selector.split(',').map((x) => x.trim()).filter(Boolean);
  for (const sel of parts) {
    const list = root.querySelectorAll(sel);
    for (const el of list) {
      if (isVisible(el)) return el;
    }
  }
  return null;
}

function hasBlockingDialog(ignoreEl) {
  if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') return false;
  const open = document.querySelectorAll('dialog[open]');
  for (const d of open) {
    if (d !== ignoreEl) return true;
  }
  return false;
}

// ------------------------------------------------------------------ 활성 UI 관리
let activeIntro = null;
let activeTip = null;

export function dismissTip() {
  if (!activeTip) return;
  const cur = activeTip;
  activeTip = null;
  cur.cleanup();
}

export function dismissIntro() {
  if (!activeIntro) return;
  const cur = activeIntro;
  activeIntro = null;
  cur.close({ markSeen: false });
}

export function dismissAll() {
  dismissTip();
  dismissIntro();
}

function focusablesIn(container) {
  if (!container || typeof container.querySelectorAll !== 'function') return [];
  const all = container.querySelectorAll('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])');
  return [...all].filter((el) => !el.hidden && isVisible(el));
}

// ------------------------------------------------------------------ 첫 방문 소개 (3장 dialog)
export function openIntro({ onStart, onSkip } = {}) {
  if (typeof document === 'undefined' || !document.body) return null;
  dismissAll();

  const opener = document.activeElement;
  const dlg = document.createElement('dialog');
  dlg.className = 'tour-intro';
  dlg.setAttribute('aria-modal', 'true');
  dlg.setAttribute('aria-labelledby', 'tour-intro-title-0');

  let index = 0;
  let closed = false;
  let pointerStart = null;

  dlg.innerHTML = `
    <div class="tour-intro-shell">
      <header class="tour-intro-top">
        <span class="tour-intro-count num" data-role="count">1 / ${INTRO_SLIDES.length}</span>
        <button type="button" class="tour-intro-skip" data-role="skip">건너뛰기</button>
      </header>
      <div class="tour-intro-stage" data-role="stage">
        <div class="tour-intro-track" data-role="track">
          ${INTRO_SLIDES.map((s, i) => `
            <section class="tour-slide" data-slide="${i}" aria-hidden="${i === 0 ? 'false' : 'true'}">
              ${s.visual}
              <h2 id="tour-intro-title-${i}" class="tour-slide-title" tabindex="-1">${esc(s.title)}</h2>
              <p class="tour-slide-body">${esc(s.body)}</p>
            </section>`).join('')}
        </div>
      </div>
      <footer class="tour-intro-foot">
        <div class="tour-dots" role="tablist" aria-label="소개 순서">
          ${INTRO_SLIDES.map((_, i) => `<button type="button" class="tour-dot${i === 0 ? ' is-on' : ''}" role="tab" aria-selected="${i === 0 ? 'true' : 'false'}" aria-label="${i + 1}번째 소개" data-dot="${i}"></button>`).join('')}
        </div>
        <div class="tour-intro-btns">
          <button type="button" class="btn btn-secondary tour-btn-prev" data-role="prev" hidden>이전</button>
          <button type="button" class="btn btn-primary tour-btn-next" data-role="next">다음</button>
        </div>
      </footer>
    </div>`;

  const track = dlg.querySelector('[data-role="track"]');
  const stage = dlg.querySelector('[data-role="stage"]');
  const countEl = dlg.querySelector('[data-role="count"]');
  const prevBtn = dlg.querySelector('[data-role="prev"]');
  const nextBtn = dlg.querySelector('[data-role="next"]');
  const skipBtn = dlg.querySelector('[data-role="skip"]');
  const slides = [...dlg.querySelectorAll('.tour-slide')];
  const dots = [...dlg.querySelectorAll('[data-dot]')];

  function go(nextIdx) {
    index = Math.max(0, Math.min(INTRO_SLIDES.length - 1, nextIdx));
    const isLast = index === INTRO_SLIDES.length - 1;
    if (track) track.style.transform = `translate3d(-${index * 100}%, 0, 0)`;
    if (countEl) countEl.textContent = `${index + 1} / ${INTRO_SLIDES.length}`;
    dlg.setAttribute('aria-labelledby', `tour-intro-title-${index}`);
    slides.forEach((el, i) => el.setAttribute('aria-hidden', i === index ? 'false' : 'true'));
    dots.forEach((d, i) => {
      d.classList.toggle('is-on', i === index);
      d.setAttribute('aria-selected', i === index ? 'true' : 'false');
    });
    if (prevBtn) prevBtn.hidden = index === 0;
    if (nextBtn) nextBtn.textContent = isLast ? '시작하기' : '다음';
  }

  function finish({ started = false, markSeen = true } = {}) {
    if (closed) return;
    closed = true;
    if (activeIntro && activeIntro.el === dlg) activeIntro = null;
    if (markSeen) {
      patchState(started ? { introDone: true, guided: true, stopped: false } : { introDone: true, stopped: true });
    }
    const finalize = () => {
      if (dlg.open && typeof dlg.close === 'function') dlg.close();
      if (typeof dlg.remove === 'function') dlg.remove();
      if (document.documentElement && document.documentElement.style && !document.querySelector('dialog[open]')) {
        document.documentElement.style.overflow = '';
      }
      if (opener && opener.isConnected && typeof opener.focus === 'function') {
        opener.focus({ preventScroll: true });
      }
      if (started && typeof onStart === 'function') onStart();
      else if (!started && markSeen && typeof onSkip === 'function') onSkip();
    };
    if (prefersReducedMotion() || !markSeen) {
      finalize();
    } else {
      dlg.classList.add('is-closing');
      setTimeout(finalize, 200);
    }
  }

  skipBtn?.addEventListener('click', () => finish({ started: false, markSeen: true }));
  prevBtn?.addEventListener('click', () => go(index - 1));
  nextBtn?.addEventListener('click', () => {
    if (index < INTRO_SLIDES.length - 1) go(index + 1);
    else finish({ started: true, markSeen: true });
  });
  dots.forEach((d) => d.addEventListener('click', () => go(Number(d.dataset.dot))));

  dlg.addEventListener('cancel', (e) => {
    e.preventDefault();
    finish({ started: false, markSeen: true });
  });

  dlg.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      finish({ started: false, markSeen: true });
      return;
    }
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      go(index + 1);
      return;
    }
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      go(index - 1);
      return;
    }
    if (e.key === 'Tab') {
      const items = focusablesIn(dlg);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });

  if (stage) {
    stage.addEventListener('pointerdown', (e) => {
      pointerStart = { x: e.clientX, y: e.clientY };
    });
    stage.addEventListener('pointerup', (e) => {
      if (!pointerStart) return;
      const dx = e.clientX - pointerStart.x;
      const dy = e.clientY - pointerStart.y;
      pointerStart = null;
      if (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) * 1.2) {
        if (dx < 0) go(index + 1);
        else go(index - 1);
      }
    });
    stage.addEventListener('pointercancel', () => { pointerStart = null; });
  }

  document.body.appendChild(dlg);
  if (document.documentElement && document.documentElement.style) {
    document.documentElement.style.overflow = 'hidden';
  }
  if (typeof dlg.showModal === 'function') dlg.showModal();
  else dlg.setAttribute('open', '');
  dlg.querySelector('#tour-intro-title-0')?.focus?.({ preventScroll: true });

  activeIntro = { el: dlg, go, close: finish };
  return activeIntro;
}

// ------------------------------------------------------------------ 단계별 안내 말풍선 (화면당 1개)
function positionTooltip(target, spotEl, tipEl) {
  if (!target || typeof target.getBoundingClientRect !== 'function') return;
  const r = target.getBoundingClientRect();
  const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 390;
  const vh = typeof window !== 'undefined' && window.innerHeight ? window.innerHeight : 844;
  const padX = 6;
  const padY = 4;
  const sx = Math.max(4, r.left - padX);
  const sy = Math.max(4, r.top - padY);
  const sw = Math.min(vw - sx - 4, r.width + padX * 2);
  const sh = Math.min(vh - sy - 4, r.height + padY * 2);

  spotEl.style.left = `${Math.round(sx)}px`;
  spotEl.style.top = `${Math.round(sy)}px`;
  spotEl.style.width = `${Math.round(Math.max(0, sw))}px`;
  spotEl.style.height = `${Math.round(Math.max(0, sh))}px`;

  const margin = 12;
  const gap = 14;
  const tipRect = typeof tipEl.getBoundingClientRect === 'function'
    ? tipEl.getBoundingClientRect()
    : { width: Math.min(340, vw - margin * 2), height: 136 };
  const tw = tipRect.width || Math.min(340, vw - margin * 2);
  const th = tipRect.height || 136;

  let top = sy + sh + gap;
  let left = sx + (sw - tw) / 2;
  let place = 'bottom';

  const spaceBelow = vh - (sy + sh) - margin;
  const spaceAbove = sy - margin;
  const spaceLeft = sx - margin;
  const spaceRight = vw - (sx + sw) - margin;

  if (spaceBelow >= th + gap) {
    top = sy + sh + gap;
    place = 'bottom';
  } else if (spaceAbove >= th + gap) {
    top = sy - th - gap;
    place = 'top';
  } else if (vw >= 900 && spaceLeft >= tw + gap) {
    left = sx - tw - gap;
    top = sy + (sh - th) / 2;
    place = 'left';
  } else if (vw >= 900 && spaceRight >= tw + gap) {
    left = sx + sw + gap;
    top = sy + (sh - th) / 2;
    place = 'right';
  } else {
    top = Math.max(margin, vh - th - margin);
    place = 'bottom';
  }

  left = Math.max(margin, Math.min(vw - tw - margin, left));
  top = Math.max(margin, Math.min(vh - th - margin, top));

  tipEl.dataset.place = place;
  tipEl.style.left = `${Math.round(left)}px`;
  tipEl.style.top = `${Math.round(top)}px`;
}

export function showStep(step, target) {
  if (!step || !target || typeof document === 'undefined' || !document.body) return false;
  dismissTip();

  if (typeof target.scrollIntoView === 'function' && typeof target.getBoundingClientRect === 'function') {
    const r = target.getBoundingClientRect();
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 844;
    if (r.top < 0 || r.bottom > vh) {
      try { target.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch (_) { /* ignore */ }
    }
  }

  const opener = document.activeElement;
  const layer = document.createElement('div');
  layer.className = 'tour-layer';
  layer.dataset.tourStep = step.key;
  layer.innerHTML = `
    <div class="tour-spot" data-role="spot" aria-hidden="true"></div>
    <div class="tour-tip" data-role="tip" role="region" aria-label="사용 안내" aria-live="polite" aria-atomic="true" tabindex="-1">
      <p class="tour-tip-msg">${esc(step.text)}</p>
      <div class="tour-tip-acts">
        <button type="button" class="tour-tip-stop" data-role="stop">그만 보기</button>
        <button type="button" class="btn btn-primary tour-tip-next" data-role="next">다음</button>
      </div>
    </div>`;

  document.body.appendChild(layer);
  const spotEl = layer.querySelector('[data-role="spot"]');
  const tipEl = layer.querySelector('[data-role="tip"]');
  const nextBtn = layer.querySelector('[data-role="next"]');
  const stopBtn = layer.querySelector('[data-role="stop"]');

  let raf = 0;
  const sync = () => {
    raf = 0;
    if (!layer.isConnected || !target.isConnected) {
      dismissTip();
      return;
    }
    positionTooltip(target, spotEl, tipEl);
  };
  const scheduleSync = () => {
    if (raf || typeof requestAnimationFrame !== 'function') return;
    raf = requestAnimationFrame(sync);
  };

  sync();

  const onKey = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      finishStep(false);
    }
  };
  const onBackdrop = (e) => {
    if (e.target === layer) finishStep(false);
  };

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('resize', scheduleSync, { passive: true });
    window.addEventListener('scroll', scheduleSync, { passive: true, capture: true });
  }
  if (typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', onKey);
  }
  layer.addEventListener('click', onBackdrop);

  function cleanup() {
    if (raf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(raf);
    if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('resize', scheduleSync);
      window.removeEventListener('scroll', scheduleSync, { capture: true });
    }
    if (typeof document.removeEventListener === 'function') {
      document.removeEventListener('keydown', onKey);
    }
    if (typeof layer.remove === 'function') layer.remove();
    if (opener && opener.isConnected && typeof opener.focus === 'function') {
      opener.focus({ preventScroll: true });
    }
  }

  function finishStep(stopAll) {
    if (stopAll) patchState({ stopped: true, steps: { [step.key]: true } });
    else patchState({ steps: { [step.key]: true } });
    dismissTip();
  }

  nextBtn?.addEventListener('click', () => finishStep(false));
  stopBtn?.addEventListener('click', () => finishStep(true));

  tipEl?.focus?.({ preventScroll: true });
  activeTip = { el: layer, key: step.key, cleanup, sync };
  return true;
}

// ------------------------------------------------------------------ 공개 진입점
/**
 * 라우트 변경 뒤 호출: 첫 방문이면 소개(3장), 해당 화면 첫 진입이면 말풍선(1개)을 띄운다.
 * 대상 요소가 없거나 이미 보았거나 ?tour=0 / 시연 계정이면 조용히 건너뛴다.
 */
export function maybeShow(route, { force = false, root = (typeof document !== 'undefined' ? document : null) } = {}) {
  dismissTip();
  const key = normalizeRoute(route);
  if (!key) return false;

  const state = readState();
  // 로그인 화면에는 소개를 띄우지 않는다: 왼쪽 동선 애니메이션을 가리지 않게(12-18 사장님). 소개는 들어온 뒤 홈에서.
  if (key === 'login') return false;
  if (hasBlockingDialog(null)) return false;

  // 홈 첫 방문: 소개(3장). 데모로 둘러보기로 들어온 손님에게도 보인다. 발표용 주소(?tour=0·?demo·?nologin)와 발표자 계정만 막는다.
  if (key === 'start' && !force && !state.introDone) {
    if (introOff()) return false;
    return !!openIntro({ onStart: () => maybeShow('start') });
  }
  if (isSuppressed({ state, force })) return false;

  // 그 외 화면: 소개를 아직 안 봤고 강제 중단도 아니면 먼저 소개를 보여 주지 않고,
  // (로그인 전 첫 방문에서 이미 봤거나 건너뜀) 해당 화면 단계 말풍선만 확인한다.
  if (!force && state.stopped) return false;
  const step = TOUR_STEPS[key];
  if (!step) return false;
  if (!force && state.steps[step.key]) return false;

  const target = findTarget(step.selector, root);
  if (!target) return false;
  return showStep(step, target);
}

/** 메뉴 "사용법 다시 보기": 기록을 초기화하고 소개 3장을 띄운 뒤, 시작하기를 누르면 현재 화면 말풍선으로 이어진다. */
export function replay(route = (typeof location !== 'undefined' ? location.hash : '')) {
  writeState({ introDone: false, stopped: false, guided: true, steps: {} });
  const key = normalizeRoute(route);
  return openIntro({
    onStart: () => {
      if (key && key !== 'login') maybeShow(key, { force: true });
    },
  });
}

export function resetTour() {
  try { localStorage.removeItem(TOUR_KEY); } catch (_) { /* ignore */ }
  try { sessionStorage.removeItem(NOLOGIN_SESSION_KEY); } catch (_) { /* ignore */ }
  dismissAll();
}
