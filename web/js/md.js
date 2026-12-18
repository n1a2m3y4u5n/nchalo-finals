// AI 답변용 안전한 마크다운 일부(#chat-md): **굵게**, `코드`, 순서 · 글머리 목록(중첩 포함), 줄바꿈.
// 모든 글자를 먼저 이스케이프한 뒤 표식만 태그로 바꾼다. 원문 HTML · 링크 · 이미지는 살리지 않는다.
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const escape = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
const ITEM = /^(\s*)([-*•]|\d{1,3}[.)])\s+(.*)$/;

/** 한 줄 안: 이스케이프 → `코드` → **굵게**. */
export function mdInline(text) {
  let s = escape(text);
  const codes = [];
  s = s.replace(/`([^`\n]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = s.replace(/\*\*(?=\S)([^\n]*?\S)\*\*/g, '<strong>$1</strong>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, k) => `<code>${codes[Number(k)]}</code>`);
}

function listHTML(list) {
  const tag = list.ordered ? 'ol' : 'ul';
  const start = list.ordered && list.start > 1 ? ` start="${list.start}"` : '';
  const li = list.items.map((it) => `<li>${mdInline(it.text)}${it.subs.map(listHTML).join('')}</li>`).join('');
  return `<${tag} class="ac-md-l"${start}>${li}</${tag}>`;
}

/**
 * 줄 목록 → HTML. 목록이 아닌 줄은 <p class="ac-say">, 목록 줄은 들여쓰기로 중첩한 <ol>/<ul>.
 * lines: 들여쓰기를 남긴 줄(빈 줄은 미리 뺀다). 반환: HTML 문자열.
 */
export function mdLines(lines, { pClass = 'ac-say', map = (x) => x } = {}) {
  const out = [];
  let stack = []; // {indent, list}
  const flush = () => { if (stack.length) out.push(listHTML(stack[0].list)); stack = []; };
  for (const raw of lines) {
    const line = map(String(raw ?? '').replace(/\s+$/, ''));
    if (!line.trim()) continue;
    const m = ITEM.exec(line);
    if (!m) { flush(); out.push(`<p class="${pClass}">${mdInline(line.trim())}</p>`); continue; }
    const indent = m[1].replace(/\t/g, '  ').length;
    const ordered = /\d/.test(m[2]);
    while (stack.length && stack[stack.length - 1].indent > indent) stack.pop();
    let top = stack[stack.length - 1];
    if (top && top.indent === indent && top.list.ordered !== ordered) { stack.pop(); if (!stack.length) { out.push(listHTML(top.list)); } top = stack[stack.length - 1]; }
    if (!top || top.indent < indent) {
      const list = { ordered, start: ordered ? parseInt(m[2], 10) : 1, items: [] };
      if (top && top.list.items.length) top.list.items[top.list.items.length - 1].subs.push(list);
      stack.push({ indent, list });
      top = stack[stack.length - 1];
      if (stack.length === 1) { /* 최상위 목록: 끝날 때 flush */ }
    }
    top.list.items.push({ text: m[3], subs: [] });
  }
  flush();
  return out.join('');
}
