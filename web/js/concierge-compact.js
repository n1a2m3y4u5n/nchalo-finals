// AI 상담 긴 답 줄이기·스크롤 위치 계산 도우미(concierge.js 전용).
// 브라우저 DOM 없이 Node 테스트에서도 바로 검증할 수 있게 순수 함수로 둔다.

/**
 * AI 답이 도착했을 때 목표 scrollTop을 계산한다.
 * - 답이 화면보다 길면 그 답의 첫 줄(replyTop)이 고정 머리말 아래(headHeight + gap)에 오도록 맞춘다.
 * - 답이 화면보다 짧아 맨 아래로 내려도 첫 줄이 머리말 아래에 있으면 맨 아래(maxScroll)로 내린다.
 */
export function calcReplyScrollTop({ replyTop, scrollHeight, viewportHeight, headHeight = 0, gap = 12 } = {}) {
  const maxScroll = Math.max(0, Math.round((Number(scrollHeight) || 0) - (Number(viewportHeight) || 0)));
  if (replyTop == null || !Number.isFinite(Number(replyTop))) return maxScroll;
  const offset = Math.max(0, Number(headHeight) || 0) + Math.max(0, Number(gap) || 0);
  const topTarget = Math.max(0, Math.round(Number(replyTop) - offset));
  return Math.min(maxScroll, topTarget);
}

/** prefers-reduced-motion 이면 애니메이션 없이 바로 이동한다. */
export function scrollBehavior(reducedMotion) {
  return reducedMotion ? 'auto' : 'smooth';
}

/**
 * 패키지 목록에서 처음 보여 줄 묶음과 접힌 개수를 계산한다.
 * - expanded가 true이거나 개수가 initial 이하이면 전부 보인다.
 */
export function slicePackages(items, { expanded = false, initial = 2 } = {}) {
  const list = Array.isArray(items) ? items : [];
  const limit = Math.max(1, Math.floor(Number(initial) || 2));
  if (expanded || list.length <= limit) {
    return { visible: list, hiddenCount: 0, total: list.length, expanded: !!expanded && list.length > limit };
  }
  return {
    visible: list.slice(0, limit),
    hiddenCount: list.length - limit,
    total: list.length,
    expanded: false,
  };
}

/** "코스 N개 더 보기" / "코스 접기" 단추 문구. */
export function moreCoursesLabel(hiddenCount, expanded = false, en = false) {
  if (expanded) return en ? 'Show fewer courses' : '코스 접기';
  const n = Math.max(0, Math.floor(Number(hiddenCount) || 0));
  return en ? `Show ${n} more course${n === 1 ? '' : 's'}` : `코스 ${n}개 더 보기`;
}

/** 카드 안 "가게 리뷰 보기" / "가게 리뷰 접기" 단추 문구. */
export function reviewToggleLabel(count, expanded = false, en = false) {
  if (expanded) return en ? 'Hide shop reviews' : '가게 리뷰 접기';
  const n = Math.max(0, Math.floor(Number(count) || 0));
  if (en) return n > 1 ? `Shop reviews (${n})` : 'Shop reviews';
  return n > 1 ? `가게 리뷰 보기 (${n}곳)` : '가게 리뷰 보기';
}

const cleanVirtual = (s) => String(s ?? '').replace(/\s*[(（]가상[)）]/g, '').replace(/가상\s*/g, '').trim();

/**
 * 코스 카드가 이미 있을 때, AI 답 문장에서 카드의 가격·가게 이름을 목록으로 되풀이한 줄을 줄인다.
 * 요약 문장이 하나도 남지 않으면 원래 줄을 유지한다.
 */
export function compactReplyLines(lines, pkgs) {
  const list = Array.isArray(lines) ? lines : [];
  const packages = Array.isArray(pkgs) ? pkgs : [];
  if (!list.length || !packages.length) return list;

  const repeatedTerms = new Set();
  for (const p of packages) {
    if (!p || typeof p !== 'object') continue;
    for (const t of [p.package_name_ko, p.package_name, p.title, p.title_en]) {
      const v = cleanVirtual(t);
      if (v.length >= 2) repeatedTerms.add(v);
    }
    for (const s of (Array.isArray(p.stops) ? p.stops : [])) {
      if (!s || s.kind === 'home') continue;
      const v = cleanVirtual(s.name || s.name_ko);
      if (v.length >= 2) repeatedTerms.add(v);
    }
  }

  const isBullet = (s) => /^(?:\d+[).]|[-•*])\s/.test(s);
  const kept = list.filter((raw) => {
    const trimmed = String(raw || '').trim();
    if (!trimmed) return false;
    if (!isBullet(trimmed)) return true;
    if (/(원|KRW|₩)/.test(trimmed)) return false;
    for (const term of repeatedTerms) {
      if (trimmed.includes(term)) return false;
    }
    return true;
  });
  return kept.length ? kept : list;
}

/** 부가 정보 카드(places·sources·plan·weather·last_train·tonight)를 한 줄 요약 문구로 만든다. */
export function foldCardSummary(card, en = false) {
  if (!card || typeof card !== 'object') return '';
  switch (card.type) {
    case 'places': {
      const items = (Array.isArray(card.items) ? card.items : []).filter((x) => x && typeof x === 'object').slice(0, 5);
      if (!items.length) return '';
      const names = items.slice(0, 2).map((x) => cleanVirtual(x.name || (en ? 'Place' : '장소'))).filter(Boolean).join(' · ');
      return en ? `${items.length} places: ${names}` : `찾은 곳 ${items.length}곳: ${names}`;
    }
    case 'sources': {
      const items = (Array.isArray(card.items) ? card.items : []).filter((x) => x && typeof x.url === 'string' && /^https?:\/\//i.test(x.url));
      if (!items.length) return '';
      const names = items.map((x) => {
        if (x.title) return cleanVirtual(x.title);
        try { return new URL(x.url).hostname; } catch (_) { return x.url; }
      }).filter(Boolean).join(' · ');
      return en ? `${items.length} sources: ${names}` : `출처 ${items.length}곳: ${names}`;
    }
    case 'plan': {
      const stops = (Array.isArray(card.stops) ? card.stops : []).filter((s) => s && s.name);
      const title = cleanVirtual(card.title || '');
      if (!stops.length && !title) return '';
      if (title) return en ? `Plan: ${title}` : `동선: ${title}`;
      return en ? `Plan (${stops.length} stops)` : `동선 ${stops.length}곳`;
    }
    case 'weather': {
      const txt = cleanVirtual(card.summary || card.label || card.text || (Array.isArray(card.reasons) ? card.reasons[0] : ''));
      return txt ? (en ? `Weather: ${txt}` : `날씨: ${txt}`) : (en ? 'Weather info' : '날씨 정보');
    }
    case 'last_train': {
      const stn = cleanVirtual(card.station || '');
      const time = String(card.time || '').match(/(\d{1,2}:\d{2})/)?.[1] || '';
      const core = [stn ? (en ? `${stn} Stn` : `${stn}역`) : '', time].filter(Boolean).join(' ');
      return core ? (en ? `Last train: ${core}` : `막차: ${core}`) : (en ? 'Last train info' : '막차 정보');
    }
    case 'tonight': {
      const ev = card.event && typeof card.event === 'object' ? cleanVirtual(card.event.name || '') : '';
      return ev ? (en ? `Tonight: ${ev}` : `오늘 밤 상황: ${ev}`) : (en ? 'Tonight summary' : '오늘 밤 상황');
    }
    default:
      return '';
  }
}
