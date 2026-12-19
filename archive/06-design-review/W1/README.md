# W1 — N차로 consumer app redesign

Scope: `app/web/index.html`, `css/tokens.css`, `css/app.css`, `js/{main,api,state,i18n,format,ui,map,lanes,price,evidence}.js`,
`js/views/{start,packages,detail,run,sources,concierge}.js`, `mock/*` (not `mock/console/`), `assets/*`.
The policy console (`#/dashboard`, W2) loads inside this shell and uses the same tokens.

Final screenshots: `shots/<route>--<live|mock>-<phone|desk>-<light|dark>.jpg`
(phone = 390×844 @2x, desk = 1440×900, full page). `shots/report.json` holds console errors and the raw axe output.
Off-peak reward checks: `offpeak/` (ev-002 and ev-001, phone and desk, explanation opened) with `offpeak/offpeak.json`.

## Direction: "서울의 밤, 가로등 불빛"

- **Idea.** The name N차로 means both "the Nth round" (1차, 2차…) and "lanes". The product's own element is the
  lanes diagram: buyers of one package leave the same venue, take different orders through the alley stops at
  staggered times, merge at the ride-home group's alley and go home in one taxi ("중간은 흩어지고 끝은 모인다").
  It is drawn from the engine's real slot plan (`dispersion.plan.slots`: order, start offset, buyers) and is also
  the logo mark (three lanes merging, an amber tail = the shared ride home).
- **Light theme** = warm paper with night-ink type. **Dark theme** = deep ink-navy night with lifted navy surfaces.
- **One accent**, sodium street-light / Seoul-taxi amber, used only on the primary action, the route's taxi leg,
  "my" lane and the money saved. Most of the saving comes from the shared taxi, so the colour of the ride home is
  the colour of the saving.
- **Type**: Pretendard 1.3.9 (jsdelivr, pinned), one family; prices are the largest type on every screen,
  tabular figures everywhere a number can change. Korean `word-break: keep-all`.
- **Surfaces**: flat cards with 1px hairlines, radii 20 / 10 / 6 (pills fully round), shadows only on what
  floats (bottom sheet, toast, buy bar, composer). Honesty labels are dashed "tags": 시뮬레이션, 샘플 행사,
  가정치, 예측, 시간표 기준, 근사 코스, 규칙 기반 응답.
- **Map is the hero** of detail/run: OSM tiles desaturated on the tile pane (light `grayscale(1) contrast(.95)
  brightness(1.03)`, dark `invert hue-rotate grayscale(.6) brightness(.85)`), legs coloured by mode with a casing,
  numbered markers with focus rings, close markers spread side by side.

## Tokens (`css/tokens.css`, the shared contract)

| Token | Light | Dark | Note |
|---|---|---|---|
| `--nc-bg` | `#f6f4ef` | `#0b1220` | page ground |
| `--nc-surface` / `-2` | `#ffffff` / `#f1eee8` | `#111a2c` / `#172338` | cards / wells |
| `--nc-border` | `#e3dfd6` | `#25324a` | 1.3:1 hairline |
| `--nc-text` / `-muted` | `#141a26` / `#585f6e` | `#eef1f6` / `#a0abc0` | 17.4 / 6.4 : 1 (light), 15.4 / 7.5 : 1 (dark) on surface |
| `--nc-accent` | `#c06f08` | `#f4ab3e` | marks, lines (3.8:1 / 8.9:1) |
| `--nc-accent-ink` | `#8f5108` | `#ffc56b` | amber text, AA on surface, bg and soft |
| `--nc-accent-soft` | `#fdf0da` | `#2a2416` | tint |
| `--nc-good / warn / bad / info` | `#1e7a4c #985a00 #bf3a2e #2457c2` | `#4cc58a #f0b44c #f27c70 #8aacf6` | all ≥ 4.5:1 |
| `--nc-chart-1…6` | amber, `#3d5fa8`, `#1f8e86`, `#c44a73`, `#6b912e`, `#7d828c` | lifted equivalents | ≥ 3:1 |
| `--nc-cong-1…4` | `#2e9461 #a68100 #cc5c20 #c9362e` | `#45be80 #d9b23a #f08a50 #f26a5f` | 여유/보통/약간 붐빔/붐빔; pills also differ by dot shape |
| `--nc-mode-walk/bike/run/taxi/bus` | grey, 따릉이 green, rose, amber, 간선 blue | lifted | |
| `--nc-radius-s/m/l` | 6 / 10 / 20px | | |
| `--nc-space-1…8` | 4, 8, 12, 16, 20, 24, 32, 40px | | |
| `--nc-font-sans` / `-num` | Pretendard Variable stack | | pair `-num` with `tabular-nums` |
| `--nc-shadow-1`, `--nc-focus` | soft 2-layer shadow / `#1f5fd6` | darker shadow / `#9cbcff` | |
| extras | `--nc-accent-fill #f2a63a`, `--nc-on-accent`, `--nc-scrim` | | primary button fill + its label |

Light + dark via `prefers-color-scheme`, overridable with `:root[data-theme="light|dark"]`.

## Screens

| Route | What it does now |
|---|---|
| `#/start` | Hero = one-sentence input (live parse after 0.8 s, "이렇게 이해했어요" pills), example chips, mode segmented control, details disclosure (event incl. KOPIS "실제 공연" group when present, party, budget, home, ride-share gender, likes). Phone shows the 69,000 → 41,700원 proof line on the first screen; the full proof card has compare bars and an item receipt (sums asserted in code). "어떻게 더 싸지나요" with the lanes example, three evidence facts with dataset IDs (OA-12921, OA-15572), live widgets (잠실역 막차 from `/api/external/subway`, weather only when a real forecast exists, crowding forecast). |
| `#/packages` | Price comparison block is the hero (three packages on one scale). Inline gender choice when `ride_home.needs_gender` re-plans in place (e.g. 55,300 → 47,000원, 4인 동승 1인 12,300원). Cards: price, who funds the discount (동승/가게/분산 보상/제휴/ESG) with the service fee as its own "+" line, mini route strip with mode icons and minutes, ride home, **분산 보상 (역혼잡통행료)** with an (i) explanation, slot, crowding change. On phone a card opens a native-dialog bottom sheet (timetable, ride, receipt) with "지도와 전체 보기" / "이 조합으로 결제 준비". |
| `#/package/:id` | Map with real OSM leg lines from `/api/plan` (straight legs upgraded via `/api/route`, status tag "실제 길 경로" or "근사 코스"), sticky on desktop; price + compare + funding + off-peak reward; ride group card (people, rule, departure, solo vs shared vs saved, last-train fallback) with inline gender re-plan; timetable; lanes from the real slot plan with buyers, peak before → after and match rate; receipt table; engine explanations; dataset list with names. Phone: sticky buy bar. |
| `#/run` | Map first (course, numbered drop shops, bins/WC/water near the course only), distance + plogging on one row, start select; KPI strip (distance, safety, lit share, bins); drop-shop list with rewards; photo verify via `/api/plogging/verify-ai` when the server has it, else `/api/plogging/verify`; safety notes; "러닝 패키지 3개 만들기". |
| `#/concierge` (new) | Chat to `POST /api/concierge`; reply paragraphs (list lines duplicated by cards are dropped), inline package cards that open the detail screen, a collapsible "도구 사용 N" trace (Korean tool names + `input_summary` + ms), "규칙 기반 응답" tag when `fallback`, model tag otherwise. Enter sends, Shift+Enter new line, polite live region announces the reply. Conversation survives reload (sessionStorage). Mock: `mock/concierge.json`. |
| `#/sources` | Required attributions, label rules (each honesty tag explained), library credits, index of every dataset ID, sources by file. |
| `#/dashboard` | W2's console, loaded lazily with Leaflet + Chart.js + `css/console.css`; prominent sidebar entry "정책·상권 콘솔" and a bottom-tab "정책 콘솔". |

## Before → after (from agent D's build)

- Generic panel kit (same card for everything, accent on every button) → one direction with its own mark, an
  amber accent used in four places, and the lanes signature built from real engine data.
- Leaflet + Chart.js loaded with `defer` on every page → loaded only by the routes that draw maps/charts
  (start loads neither); views are lazy ES-module imports.
- Straight-line legs only → real OSM street lines, upgraded via `/api/route` where a leg is still straight.
- No gender handling → the ride home showed "동승" even when no group could form; now `needs_gender` gets an
  inline choice and the plan is recomputed.
- Static mock plan → mocks regenerated from the live API (event/running × no-gender/F/M, foreign, daily,
  concierge, run course, subway, KOPIS-merged events, sample weather), so `?mock=1` matches real shapes.
- No concierge, no off-peak reward, no live widgets → added; each widget hides itself on 404/503 or fallback.

## Critique → fix log

Round 1 (phone, mock): Leaflet default blue on the casing (non-interactive paths lack `.leaflet-interactive`) →
style `path.leg-*`; lane labels crossed by lines → labels moved right of each lane, "나" into the sub line;
lane stats wrapped → label/value rows on phone; chip row hugging the screen edge → `scroll-padding-inline`;
"WC" badge wrapping; concierge text repeating the package list → dropped when cards render.
Round 2 (all 8 combinations): "근사 코스" shown although legs carry OSM lines → count real lines as routed;
run map framed on far drop shops → fit to the course, amenities only near it; h1 orphan "같이" → two
controlled lines; empty column under the proof card on desktop → two independent columns; ragged card
bottoms → equal-height cards with the action at the bottom; fund legend wrapping → container query.
Round 3: no price on the phone's first screen → proof line under the lede; run map below the fold → map
first, controls on one row; gender prompt squeezed in the narrow ride panel → single-column there.

Orchestrator review (after the final pass):

1. **Service fee was listed inside "할인을 내는 곳" as −1,500원.** The funding bar and legend now hold discount
   sources only, under "할인 10,900원을 내는 곳". The fee follows as its own cost line, "서비스 이용료 +1,500원",
   then "할인에서 이용료를 빼고 아끼는 돈 9,400원", which equals the "9,400원 아껴요" above (= list − package;
   `console.assert` in `fundBarHTML`, no warnings on any route).
2. **분산 보상 (역혼잡통행료) visibility.** Checked with ev-002 (all three packages `pigouvian.applied=true`,
   −3,200 / −3,400 / −2,400원) and ev-001 (first package `applied=false`): the card row, the funding-legend entry
   and the detail block appear exactly when `applied` is true and never as an empty row (`offPeak()` returns
   null for `applied=false` even if a stale breakdown line exists). The explanation is a short (i) toggle on
   cards and on detail; opening it keeps the amount on one line. axe 0 on all eight checks (`offpeak/offpeak.json`).
   A three-markers-in-a-row overlap that axe flagged (`target-size`) on one ev-001 detail was fixed by giving
   each marker the first free offset among the markers near it.
3. **Example chips overflowed at 390px.** Kept as an intentional phone scroller: mandatory scroll-snap, a fade
   on whichever edge still hides chips (classes follow the scroll position), a visible hint "예시 4개 · 옆으로
   넘기거나 Tab으로 이동해요" tied with `aria-describedby`, and every chip is a button in the Tab order that
   scrolls to its own snap point on focus (verified with Tab and Shift+Tab: each chip fully visible). From
   1024px the chips wrap with no mask.

Affected routes (start, packages, sheet, detail) were re-shot in all 8 combinations after these fixes:
0 console errors, 0 axe violations.

## Accessibility (WCAG 2.2 AA)

axe-core 4.10.2 injected with Playwright (system Chrome) on every route, tags wcag2a/2aa/21a/21aa/22aa,
both themes, 390 and 1440, live API and `?mock=1`:

| Route | live phone L/D | live desk L/D | mock phone L/D | mock desk L/D |
|---|---|---|---|---|
| start | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| packages | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| package sheet (phone) | 0 / 0 | — | 0 / 0 | — |
| detail | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| concierge | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| run | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| sources | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

Counts are violations of any impact (so 0 serious/critical). Round 3 had one `target-size` on phone detail/run
(overlapping markers) — fixed by spreading close markers and making amenity markers non-interactive.

Keyboard-only walkthrough (desktop, live API; recorded by `kbd.py`):

| Step | Key | Result |
|---|---|---|
| Skip link | Tab, Enter | first stop, visible ring; Enter moves focus to `main` |
| Sentence input | Tab… type | ring on the input box (2px `--nc-focus`) |
| Example chips | Tab | each chip a stop, ring visible, 40px tall |
| Mode | Tab, ←/→ | one stop for the radio group, arrows change mode |
| 조건 직접 고치기 | Tab, Enter | disclosure opens; selects/stepper/radios reachable |
| 패키지 3개 만들기 | Enter | plans; focus moves to the new screen's `main` |
| Gender choice | Tab, Space | re-plans; focus moves to the "가격 비교" heading; toast announces the group |
| 동선 보기 | Tab, Enter | detail opens; Tab order: back, zoom toggle, map, markers 1–3 + home, zoom ±, attribution, buy |
| Map | Arrow keys, + / − | pans and zooms; `aria-describedby` points to "same route is in the timetable" |
| Concierge | type, Enter | sends; live region reads "컨시어지 답변: …" |
| Phone sheet | Enter, Tab, Esc | native `<dialog>`: focus starts on 닫기, stays in the dialog (one stop goes to browser chrome, the native modal behaviour), Esc closes and focus returns to the card button |

Also: every view has one `h1`, landmarks (`header`, `nav`, `main`, `aside`), `lang` switches with the EN toggle,
labels tied to all inputs, `aria-live` for plan status, parse result, concierge replies and errors, congestion never
by colour alone (word + dot shape), touch targets ≥ 44px on primary actions (≥ 24px everywhere), reduced motion
honoured (lanes draw-in and spinners off). Reflow: no horizontal scroll on any route at 320px and at 720px
(1440 at 200% zoom).

## Performance

No build step; ES modules; Pretendard dynamic subset; Leaflet 1.9.4 (with SRI) and Chart.js 4.4.4 loaded on
demand. Live server, cold context, 10 Mbps / 40 ms emulation:

| Route | LCP | FCP | CLS | Leaflet / Chart.js loaded |
|---|---|---|---|---|
| start, phone | 456 ms | 304 ms | 0.021 | no / no |
| start, desk | 564 ms | 212 ms | 0 | no / no |
| run, phone | 920 ms | 196 ms | 0 | yes / no |
| run, desk | 964 ms | 208 ms | 0.018 | yes / no |

Maps are removed on route change (`map.remove()`), observers disconnected, object URLs revoked.

## Endpoints relied on (shapes)

- `POST /api/plan` → packages with `theme`, `title_en`, `stops[].{potential, alley_name, alley_type}`,
  `legs[].line` (OSM), `legs[].bike_from/bike_to`, `ride_home.{needs_gender, matched, group_size, fare_solo,
  fare_each, saving_rate, gender_rule, direction, driver_premium, last_train}`, `dispersion.{slot,
  start_offset_min, letters, end_alley, end_time, why, why_en, plan.{slots, n_buyers, peak_before, peak_after,
  match_rate}}`, `pigouvian.{applied, discount_won, relief_won, refund_rate, cap_won}` and the breakdown line
  "분산 보상 (역혼잡통행료)".
- `POST /api/route {area, a:{lat,lng}, b:{lat,lng}, mode: walk|run|night_safe}` → `{line, distance_km, minutes, lit_ratio}`.
- `POST /api/concierge {messages, area, lang}` → `{reply, packages, request, tool_calls[{name, input_summary, ok, ms}], model, fallback}`.
- `GET /api/external/subway?station=` (`timetable.last_train(_weekend)`, `last_trains`, `trains[]`),
  `GET /api/external/weather?area=` (hidden when `fallback` or no `now.tmp`), `GET /api/external/events?area=`
  (`events[]` with `source: "kopis"`, `times_known`).
- `POST /api/plogging/verify-ai` (multipart) with fallback to `/api/plogging/verify`.
- Optional endpoints are detected once from `/openapi.json`, so a missing one never logs a 404.

## Open issues

- Locally there is no ANTHROPIC / KOPIS / 기상청 / 지하철 key: concierge answers "규칙 기반", event picker shows
  samples only, the weather widget is hidden (mock mode shows a sample marked 샘플 데이터), the last train comes
  from the stored timetable (tag "시간표 기준").
- `explain[]` and `assumptions[]` have no English variants, so the EN UI shows them in Korean; the home stop is
  named "집"/"Home" rather than the neighbourhood.
- Engine data quirks visible in packages (e.g. a "선릉DV점" shop inside the 석촌 alley, a daily anchor named "문",
  daily `peak_after` > `peak_before`, shown honestly as the peak only).
- OSM standard tiles (tile.openstreetmap.org) are fine for a demo but not for production traffic; switch to a
  keyed tile provider before launch.
- Screenshot archive is ~27 MB of JPEGs; prune if the repo size matters.
