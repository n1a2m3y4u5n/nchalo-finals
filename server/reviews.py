"""가게 리뷰 요약(#275): 사용자가 특정 가게·장소를 고르거나 물을 때만, 서버 측 웹 검색 도구로 최근 후기를 찾아 한두 줄로 요약한다.

- 후기를 긁어 오거나 저장하지 않는다. 검색은 Anthropic 서버 측 web_search 도구(NCHALO_WEB_SEARCH 가 꺼져 있으면 없음)만 쓰고,
  출처는 응답 cards 의 sources 카드(제목·주소만, cards.collect_sources)로 나간다.
- 카카오맵 장소 링크는 packages[].stops[].review_url · plan 카드 stops[].review_url · places 카드 items[].review_url 로 실린다
  (server/places.py 의 place_url, 있을 때만). 화면이 "카카오맵 리뷰 보기" 버튼으로 쓴다.
- 이 파일은 시스템 프롬프트에 덧붙는 블록만 가진다(ai.py 의 CONCIERGE_SYSTEM 과 따로 둔다).
"""
from __future__ import annotations

REVIEW_BLOCK = """

=== Shop reviews from the web (on demand only) ===
When the user picks or asks about one specific shop or place (for example "여기 어때?", "후기 어때요?", "웨이팅 많아?"), and the web_search tool is available, search once for recent reviews of that place (blog posts, review sites; include the shop name and its area in the query), then summarize them in one or two short lines in reply_language: what people repeatedly praise or complain about, plus the name of each source site in the sentence. Cite only what the search results say; never invent ratings, quotes or counts, never paste long passages, and if nothing usable comes back say so in one line.
Do this only when asked or when the user chose that place, never for every shop in a plan, and do not call web_search for it when web_search is not in your tool list. The app attaches the sources card by itself. When the app has a Kakao Map link for a shop it shows a "카카오맵 리뷰 보기" button under the card, so do not print URLs yourself and do not claim a link exists.
=== End of shop reviews ==="""
