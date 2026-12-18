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

// ------------------------------------------------------------------ 순수 모션/배치 계산 도우미
/**
 * 카드 스와이프 드래그 중 시각적 오프셋(px)을 계산한다.
 * 첫/끝 카드 바깥쪽으로는 부드러운 저항(0.28배)을 적용한다.
 */
export function calcSwipeOffset(dx, index, total, width = 360) {
  const w = Math.max(1, Number(width) || 360);
  const atEdge = (index <= 0 && dx > 0) || (index >= total - 1 && dx < 0);
  if (atEdge) {
    const cap = w * 0.25;
    return Math.round(Math.max(-cap, Math.min(cap, dx * 0.28)) * 100) / 100;
  }
  return Math.max(-w, Math.min(w, dx));
}

/**
 * 스와이프 종료 시 이동 방향(-1: 이전, 0: 제자리, +1: 다음)을 판정한다.
 * 거리 임계값(max(44px, width*22%)) 또는 빠른 플릭(>=24px, 속도>=0.35px/ms)을 인정한다.
 */
export function resolveSwipe({ dx = 0, dy = 0, dtMs = 0, width = 360, index = 0, total = INTRO_SLIDES.length } = {}) {
  const absX = Math.abs(dx);
  const absY = Math.abs(dy);
  if (absX <= absY * 1.1) return 0;
  const w = Math.max(1, Number(width) || 360);
  const distThreshold = Math.max(44, w * 0.22);
  const velocity = dtMs > 0 ? absX / dtMs : 0;
  const committed = absX >= distThreshold || (absX >= 24 && velocity >= 0.35);
  if (!committed) return 0;
  const dir = dx < 0 ? 1 : -1;
  const next = index + dir;
  if (next < 0 || next >= total) return 0;
  return dir;
}

/** 드래그 진행도에 따른 현재/인접 카드 투명도를 계산한다. */
export function swipeOpacity(offset, width = 360) {
  const w = Math.max(1, Number(width) || 360);
  const progress = Math.min(1, Math.abs(offset) / w);
  return {
    current: Math.round((1 - progress * 0.6) * 1000) / 1000,
    neighbor: Math.round((0.25 + progress * 0.75) * 1000) / 1000,
  };
}

/** 대상이 안전한 뷰포트 영역 바깥에 있어 스크롤이 필요한지 판정한다. */
export function needsScrollIntoView(rect, viewport = { height: 844 }) {
  if (!rect) return false;
  const vh = Math.max(1, Number(viewport && viewport.height) || 844);
  const safeTop = Math.min(64, vh * 0.12);
  const safeBottom = Math.max(safeTop + 40, vh - Math.min(72, vh * 0.14));
  return rect.top < safeTop || rect.bottom > safeBottom;
}

/** 스포트라이트와 말풍선의 화면 내 좌표를 계산한다(대상 가림·화면 이탈 방지). */
export function computeTooltipLayout(targetRect, tipSize, viewport) {
  const vw = Math.max(1, Number(viewport && viewport.width) || 390);
  const vh = Math.max(1, Number(viewport && viewport.height) || 844);
  const padX = 6;
  const padY = 4;
  const sx = Math.max(4, Math.min(vw - 4, targetRect.left - padX));
  const sy = Math.max(4, Math.min(vh - 4, targetRect.top - padY));
  const sw = Math.max(0, Math.min(vw - sx - 4, targetRect.width + padX * 2));
  const sh = Math.max(0, Math.min(vh - sy - 4, targetRect.height + padY * 2));

  const margin = 12;
  const tw = (tipSize && tipSize.width) || Math.min(336, vw - margin * 2);
  const th = (tipSize && tipSize.height) || 136;

  const spaceBelow = vh - (sy + sh) - margin;
  const spaceAbove = sy - margin;
  const spaceLeft = sx - margin;
  const spaceRight = vw - (sx + sw) - margin;

  let left = sx + (sw - tw) / 2;
  let top = sy + sh + 14;
  let place = 'bottom';

  let placed = false;
  for (const gap of [14, 8]) {
    if (spaceBelow >= th + gap) {
      top = sy + sh + gap;
      left = sx + (sw - tw) / 2;
      place = 'bottom';
      placed = true;
      break;
    }
    if (spaceAbove >= th + gap) {
      top = sy - th - gap;
      left = sx + (sw - tw) / 2;
      place = 'top';
      placed = true;
      break;
    }
    if (spaceLeft >= tw + gap) {
      left = sx - tw - gap;
      top = sy + (sh - th) / 2;
      place = 'left';
      placed = true;
      break;
    }
    if (spaceRight >= tw + gap) {
      left = sx + sw + gap;
      top = sy + (sh - th) / 2;
      place = 'right';
      placed = true;
      break;
    }
  }

  if (!placed) {
    if (spaceAbove >= spaceBelow) {
      top = margin;
      place = 'top';
    } else {
      top = Math.max(margin, vh - th - margin);
      place = 'bottom';
    }
  }

  left = Math.max(margin, Math.min(vw - tw - margin, left));
  top = Math.max(margin, Math.min(vh - th - margin, top));

  return {
    spot: {
      left: Math.round(sx),
      top: Math.round(sy),
      width: Math.round(sw),
      height: Math.round(sh),
    },
    tip: {
      left: Math.round(left),
      top: Math.round(top),
      place,
    },
  };
}

// ------------------------------------------------------------------ 활성 UI 관리
let activeIntro = null;
let activeTip = null;
let pendingStep = null;
const closingTips = new Set();

function cancelPendingStep() {
  if (!pendingStep) return;
  const cur = pendingStep;
  pendingStep = null;
  cur.cancel();
}

export function dismissTip({ immediate = false } = {}) {
  cancelPendingStep();
  if (immediate && closingTips.size) {
    for (const c of [...closingTips]) c.finishNow();
    closingTips.clear();
  }
  if (!activeTip) return;
  const cur = activeTip;
  activeTip = null;
  if (immediate || prefersReducedMotion() || typeof cur.close !== 'function') {
    cur.cleanup();
  } else {
    cur.close();
  }
}

export function dismissIntro() {
  if (!activeIntro) return;
  const cur = activeIntro;
  activeIntro = null;
  cur.close({ markSeen: false });
}

export function dismissAll() {
  dismissTip({ immediate: true });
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

  dlg.innerHTML = `
    <div class="tour-intro-shell">
      <header class="tour-intro-top">
        <span class="tour-intro-count num" data-role="count">1 / ${INTRO_SLIDES.length}</span>
        <button type="button" class="tour-intro-skip" data-role="skip">건너뛰기</button>
      </header>
      <div class="tour-intro-stage" data-role="stage">
        <div class="tour-intro-track" data-role="track">
          ${INTRO_SLIDES.map((s, i) => `
            <section class="tour-slide${i === 0 ? ' is-active' : ''}" data-slide="${i}" aria-hidden="${i === 0 ? 'false' : 'true'}">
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
    if (track) {
      track.classList.remove('is-dragging');
      track.style.transform = `translate3d(-${index * 100}%, 0, 0)`;
    }
    if (countEl) countEl.textContent = `${index + 1} / ${INTRO_SLIDES.length}`;
    dlg.setAttribute('aria-labelledby', `tour-intro-title-${index}`);
    slides.forEach((el, i) => {
      el.style.opacity = '';
      el.classList.toggle('is-active', i === index);
      el.setAttribute('aria-hidden', i === index ? 'false' : 'true');
    });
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
      if (started && typeof onStart === 'function') {
        const opened = onStart();
        if (!opened && opener && opener.isConnected && typeof opener.focus === 'function') {
          opener.focus({ preventScroll: true });
        }
      } else {
        if (opener && opener.isConnected && typeof opener.focus === 'function') {
          opener.focus({ preventScroll: true });
        }
        if (!started && markSeen && typeof onSkip === 'function') onSkip();
      }
    };
    if (prefersReducedMotion() || !markSeen) {
      finalize();
    } else {
      dlg.classList.add('is-closing');
      setTimeout(finalize, 180);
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
    let drag = null;
    const clearDragStyles = () => {
      track?.classList.remove('is-dragging');
      slides.forEach((s) => { s.style.opacity = ''; });
    };
    const endDrag = (e, cancelled = false) => {
      if (!drag) return;
      const d = drag;
      drag = null;
      if (d.captured && typeof stage.releasePointerCapture === 'function') {
        try { stage.releasePointerCapture(d.pointerId); } catch (_) { /* ignore */ }
      }
      clearDragStyles();
      if (cancelled || !e) {
        go(index);
        return;
      }
      const dx = e.clientX - d.x;
      const dy = e.clientY - d.y;
      const dtMs = Date.now() - d.t;
      const step = resolveSwipe({ dx, dy, dtMs, width: d.width, index, total: INTRO_SLIDES.length });
      go(index + step);
    };

    stage.addEventListener('pointerdown', (e) => {
      if (e.button && e.button !== 0) return;
      const rect = typeof stage.getBoundingClientRect === 'function' ? stage.getBoundingClientRect() : null;
      drag = {
        pointerId: e.pointerId,
        x: e.clientX,
        y: e.clientY,
        t: Date.now(),
        width: (rect && rect.width) || 360,
        locked: false,
        captured: false,
      };
    });

    stage.addEventListener('pointermove', (e) => {
      if (!drag || (drag.pointerId !== undefined && e.pointerId !== undefined && e.pointerId !== drag.pointerId)) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      if (!drag.locked) {
        if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) {
          drag = null;
          return;
        }
        if (Math.abs(dx) < 8) return;
        drag.locked = true;
        if (!prefersReducedMotion()) track?.classList.add('is-dragging');
        if (e.pointerId !== undefined && typeof stage.setPointerCapture === 'function') {
          try { stage.setPointerCapture(e.pointerId); drag.captured = true; } catch (_) { /* ignore */ }
        }
      }
      if (prefersReducedMotion()) return;
      const offset = calcSwipeOffset(dx, index, INTRO_SLIDES.length, drag.width);
      if (track) track.style.transform = `translate3d(${-index * drag.width + offset}px, 0, 0)`;
      const { current, neighbor } = swipeOpacity(offset, drag.width);
      const neighborIdx = offset < 0 ? index + 1 : index - 1;
      slides.forEach((s, i) => {
        if (i === index) s.style.opacity = String(current);
        else if (i === neighborIdx) s.style.opacity = String(neighbor);
        else s.style.opacity = '0';
      });
    });

    stage.addEventListener('pointerup', (e) => endDrag(e, false));
    stage.addEventListener('pointercancel', (e) => endDrag(e, true));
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
function positionTooltip(target, spotEl, tipEl, lastKey) {
  if (!target || typeof target.getBoundingClientRect !== 'function') return lastKey;
  const r = target.getBoundingClientRect();
  const vw = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 390;
  const vh = typeof window !== 'undefined' && window.innerHeight ? window.innerHeight : 844;
  const tipRect = typeof tipEl.getBoundingClientRect === 'function'
    ? tipEl.getBoundingClientRect()
    : { width: Math.min(336, vw - 24), height: 136 };
  const layout = computeTooltipLayout(r, tipRect, { width: vw, height: vh });
  const key = `${layout.spot.left},${layout.spot.top},${layout.spot.width},${layout.spot.height},${layout.tip.left},${layout.tip.top},${layout.tip.place}`;
  if (key === lastKey) return lastKey;

  spotEl.style.left = `${layout.spot.left}px`;
  spotEl.style.top = `${layout.spot.top}px`;
  spotEl.style.width = `${layout.spot.width}px`;
  spotEl.style.height = `${layout.spot.height}px`;

  tipEl.dataset.place = layout.tip.place;
  tipEl.style.left = `${layout.tip.left}px`;
  tipEl.style.top = `${layout.tip.top}px`;
  return key;
}

function nextAsyncFrame(fn) {
  if (typeof requestAnimationFrame !== 'function') return { id: 0, sync: true };
  let inCall = true;
  let sync = false;
  const id = requestAnimationFrame(() => {
    if (inCall) { sync = true; return; }
    fn();
  });
  inCall = false;
  return { id: sync ? 0 : id, sync };
}

/** 스크롤 완료까지 scrollend + rAF 안정성 검사(+ 타임아웃)로 기다린다. */
function waitForScrollEnd(target, onDone, { timeoutMs = 650 } = {}) {
  let done = false;
  let raf = 0;
  let frames = 0;
  let stable = 0;
  let moved = false;
  let ended = false;
  let lastY = typeof window !== 'undefined' ? (window.scrollY || 0) : 0;
  let lastTop = target && typeof target.getBoundingClientRect === 'function' ? target.getBoundingClientRect().top : 0;

  const cleanup = () => {
    if (raf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(raf);
    clearTimeout(timer);
    if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('scrollend', onScrollEnd, { capture: true });
    }
  };
  const finish = () => {
    if (done) return;
    done = true;
    cleanup();
    onDone();
  };
  const onScrollEnd = () => { ended = true; if (frames >= 2) finish(); };

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('scrollend', onScrollEnd, { passive: true, capture: true });
  }
  const timer = setTimeout(finish, timeoutMs);

  const tick = () => {
    if (done) return;
    frames += 1;
    const curY = typeof window !== 'undefined' ? (window.scrollY || 0) : 0;
    const curTop = target && typeof target.getBoundingClientRect === 'function' ? target.getBoundingClientRect().top : lastTop;
    if (Math.abs(curY - lastY) + Math.abs(curTop - lastTop) >= 0.5) {
      moved = true;
      stable = 0;
    } else {
      stable += 1;
    }
    lastY = curY;
    lastTop = curTop;
    if ((ended && stable >= 1) || (moved && stable >= 3) || (!moved && frames >= 6)) {
      finish();
      return;
    }
    const next = nextAsyncFrame(tick);
    raf = next.id;
    if (next.sync) finish();
  };

  const first = nextAsyncFrame(tick);
  raf = first.id;
  if (first.sync) finish();

  return { cancel() { if (!done) { done = true; cleanup(); } } };
}

function mountStep(step, target, opener) {
  if (!target.isConnected || hasBlockingDialog(null)) return false;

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
  let closeTimer = 0;
  let closed = false;
  let lastKey = '';
  let ro = null;

  // 화면이 다시 그려져 가리키던 요소가 바뀌면(내 예약 탑승권 새로 받기 등) 같은 자리를 다시 찾아 붙는다.
  // 말풍선은 사용자가 '다음'·'그만 보기'·Esc 로만 닫는다(12-19: 저절로 사라지지 않게). 3초 동안 못 찾을 때만 닫는다.
  let lostAt = 0;
  const sync = () => {
    if (!layer.isConnected) {
      dismissTip({ immediate: true });
      return;
    }
    if (!target.isConnected) {
      const again = [...document.querySelectorAll(step.selector)].find((el) => el.isConnected && el.getClientRects().length);
      if (again) {
        target = again;
        lostAt = 0;
        if (ro) { try { ro.disconnect(); ro.observe(target); } catch (_) { /* ignore */ } }
      } else {
        if (!lostAt) lostAt = Date.now();
        if (Date.now() - lostAt > 3000) dismissTip({ immediate: true });
        return;
      }
    }
    lastKey = positionTooltip(target, spotEl, tipEl, lastKey);
  };
  const trackFrame = () => {
    if (closed) return;
    const next = nextAsyncFrame(() => {
      raf = 0;
      if (closed) return;
      sync();
      trackFrame();
    });
    raf = next.id;
  };

  sync();
  trackFrame();
  if (typeof ResizeObserver === 'function') {
    try { ro = new ResizeObserver(sync); ro.observe(target); } catch (_) { ro = null; }
  }

  const onKey = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      finishStep(false);
    }
  };
  const onBackdrop = () => { /* 바깥을 눌러도 닫지 않는다: '다음'을 눌러야 닫힌다(12-19) */ };

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('resize', sync, { passive: true });
    window.addEventListener('scroll', sync, { passive: true, capture: true });
  }
  if (typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', onKey);
  }
  layer.addEventListener('click', onBackdrop);

  function detachInput() {
    if (typeof document.removeEventListener === 'function') document.removeEventListener('keydown', onKey);
    layer.removeEventListener('click', onBackdrop);
  }

  function cleanup() {
    if (closed && !layer.isConnected) return;
    closed = true;
    if (closeTimer) { clearTimeout(closeTimer); closeTimer = 0; }
    if (raf && typeof cancelAnimationFrame === 'function') { cancelAnimationFrame(raf); raf = 0; }
    if (ro) { try { ro.disconnect(); } catch (_) { /* ignore */ } ro = null; }
    if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('resize', sync);
      window.removeEventListener('scroll', sync, { capture: true });
    }
    detachInput();
    if (typeof layer.remove === 'function') layer.remove();
    if (opener && opener.isConnected && typeof opener.focus === 'function') {
      opener.focus({ preventScroll: true });
    }
  }

  function close() {
    if (closed) return;
    detachInput();
    layer.classList.add('is-closing');
    const handle = { finishNow() { closingTips.delete(handle); cleanup(); } };
    closingTips.add(handle);
    closeTimer = setTimeout(() => { closingTips.delete(handle); cleanup(); }, 160);
  }

  function finishStep(stopAll) {
    if (stopAll) patchState({ stopped: true, steps: { [step.key]: true } });
    else patchState({ steps: { [step.key]: true } });
    dismissTip();
  }

  nextBtn?.addEventListener('click', () => finishStep(false));
  stopBtn?.addEventListener('click', () => finishStep(true));

  tipEl?.focus?.({ preventScroll: true });
  activeTip = { el: layer, key: step.key, cleanup, close, sync };
  return true;
}

export function showStep(step, target) {
  if (!step || !target || typeof document === 'undefined' || !document.body) return false;
  dismissTip({ immediate: true });

  const opener = document.activeElement;
  const reduced = prefersReducedMotion();
  if (typeof target.scrollIntoView === 'function' && typeof target.getBoundingClientRect === 'function') {
    const r = target.getBoundingClientRect();
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 844;
    if (needsScrollIntoView(r, { height: vh })) {
      try {
        target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center', inline: 'nearest' });
      } catch (_) {
        try { target.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (__) { /* ignore */ }
      }
      if (!reduced && typeof requestAnimationFrame === 'function') {
        pendingStep = waitForScrollEnd(target, () => {
          pendingStep = null;
          mountStep(step, target, opener);
        });
        return true;
      }
    }
  }
  return mountStep(step, target, opener);
}

// ------------------------------------------------------------------ 공개 진입점
/**
 * 라우트 변경 뒤 호출: 첫 방문이면 소개(3장), 해당 화면 첫 진입이면 말풍선(1개)을 띄운다.
 * 대상 요소가 없거나 이미 보았거나 ?tour=0 / 시연 계정이면 조용히 건너뛴다.
 */
export function maybeShow(route, { force = false, root = (typeof document !== 'undefined' ? document : null) } = {}) {
  dismissTip({ immediate: true });
  const key = normalizeRoute(route);
  if (!key) return false;

  const state = readState();
  // 로그인 화면에는 소개를 띄우지 않는다: 왼쪽 동선 애니메이션을 가리지 않게(12-18 사장님). 소개는 들어온 뒤 홈에서.
  if (key === 'login') return false;
  if (hasBlockingDialog(null)) return false;

  // 홈 첫 방문: 소개(3장). 데모로 둘러보기로 들어온 손님에게도 보인다. 발표용 주소(?tour=0·?demo·?nologin)와 발표자 계정만 막는다.
  // 첫 방문에 소개를 저절로 띄우지 않는다(사용성 시험 N13: 40명 중 38명이 바로 건너뜀, 2명은 소개 중 떠남).
  // 건너뛴 것과 같게 기록하고 바로 홈을 쓰게 한다. 소개는 메뉴 '사용법 다시 보기'(replay)로 연다.
  if (key === 'start' && !force && !state.introDone) {
    patchState({ introDone: true, stopped: true });
    return false;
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
    onStart: () => (key && key !== 'login' ? maybeShow(key, { force: true }) : false),
  });
}

export function resetTour() {
  try { localStorage.removeItem(TOUR_KEY); } catch (_) { /* ignore */ }
  try { sessionStorage.removeItem(NOLOGIN_SESSION_KEY); } catch (_) { /* ignore */ }
  dismissAll();
}
