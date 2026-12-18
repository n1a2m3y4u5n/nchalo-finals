// 가게 등급 한 단어(#651): 서버가 정거장에 붙인 tier("hot" | "hidden" | "normal")를 종류 줄 앞에 글자로만 붙인다.
// "숨은 핫플 · 노래방", "핫플 · 고깃집". 칩·배지 없이 기존 종류 줄과 같은 글자 모양이다. 보통은 아무것도 붙이지 않는다.
import { getLang } from './i18n.js';

const WORD = { ko: { hidden: '숨은 핫플', hot: '핫플' }, en: { hidden: 'Hidden gem', hot: 'Hot spot' } };

/** 정거장 등급 단어. 모르거나 보통이면 ''. */
export function tierWord(s) {
  const t = s && s.tier;
  return (WORD[getLang() === 'en' ? 'en' : 'ko'][t]) || '';
}

/** 종류 줄 앞에 등급 단어를 붙인다: withTier({tier:'hidden'}, '노래방') → '숨은 핫플 · 노래방'. */
export function withTier(s, kind) {
  return [tierWord(s), kind].filter(Boolean).join(' · ');
}
