# R1 — independent design review of N차로 (`app/web/`)

Reviewer R1, fresh eyes. Section 1 was written from screenshots alone (`before/`, `before-mock/`), before reading
anything in `design-review/W1` or `W2` (only their scripts were opened, for selectors). Scripts: `scripts/shoot.py`
(every route, 390×844 and 1440×900, light/dark, live/mock, axe-core 4.10.2 with best-practice rules, overflow check),
`scripts/crop.py` (splits tall shots for viewing), `scripts/verify.py` (320px, 200% zoom, keyboard, LCP).

---

## 1. Cold review (before)

**Verdict in one line.** A careful, honest prototype that already avoids the loud slop (no gradients, glow, emoji,
purple), but it reads as *a well-applied kit*: every block is the same rounded white card with a beige well inside,
every card corner carries a dashed badge, every number is 800-weight, and the one amber accent is spent on three
identical full-width pill buttons per screen. The signature (the lanes diagram, the "따로 사면 vs N차로" bars) is
good and gets drowned.

Scores (my judgement, before → after in section 4): **beautiful 6/10 · not AI-looking 5/10 · accessible 7/10**.

### (a) AI-generated tells

| # | Tell | Where |
|---|------|-------|
| 1 | **Card soup with card-in-card.** Every section is a 20px-radius white card on paper; inside, beige 10px wells (route strip, live widgets, lanes box, ride figures, timeline items); inside those, 999px pills. Three nested radii on one object, no tone discipline. | start, packages, detail, run |
| 2 | **Pill everything.** Buttons, chips, segmented items, the `잠실·송파` scope, the mock flag, the `40%` saving rate, the black `균형` theme badge, congestion, tool chips — all `border-radius: 999px`. | everywhere |
| 3 | **Badge in every card corner.** Dashed boxes `가정치`, `예측`, `시간표 기준`, `시뮬레이션`, `샘플` top-right of nearly every card; repeated 4–6× per screen they become noise and stop meaning anything. | start, packages, detail, run |
| 4 | **Source chips competing with content.** `OA-12921` grey pills after each fact; in the console every tile ends in 1–3 bordered pills with code identifiers (`engine.simulate`, `events.json`, `mock/console/adoption-ev-002…`) — debug output dressed as UI. | start facts, console all tabs |
| 5 | **Three identical CTAs.** Each package card ends in the same full-width amber pill `동선 보기`; with the start CTA and the buy bar the accent appears 3–5× per screen as a large fill. | packages, concierge |
| 6 | **Weight as hierarchy.** h1/h2 700, prices 800 with −0.03em, brand 800, buttons 700, nav 600, labels 600–700, fact figures 800. Everything shouts, so nothing leads. | everywhere |
| 7 | **Index numbering.** Console tabs `1 개요 2 체류 전환 지수 …` and plan columns `1 더 오래 머무르는 밤 …`. | console |
| 8 | **Feature list template.** Icon + bold title + grey sentence ×3 (`어떻게 더 싸지나요`) and a stat column of huge figures (`97% / 10.6배 / 2/13`). Acceptable content, template shape. | start |
| 9 | **Generic chart palette leaks into the product.** Funding bar uses the default blue / pink / green (`chart-2/4/5`) — not from the "street-light" world; next to the amber it looks like a Chart.js default. | packages, detail |
| 10 | **Amber washes on large areas.** `accent-soft` behind the hero proof line, the gender ask card, the console mock banner, selected ranks — the accent stops meaning "this is the thing". | start, packages, detail |
| 11 | **Uniform rhythm.** 16px between every card on phone, 20px padding in every card, 12–18px inside: one spacing value for everything, so groups do not read as groups. | phone |
| 12 | **Copy register drift.** Same feature is `AI 컨시어지` (sidebar, h1) and `AI 상담` (tab bar); console uses `합니다`, app uses `해요` (fine), but `아직 지표가 없습니다` sits in a dashed box like a placeholder. | nav, console |

Not found (credit where due): no gradients/glow/glass, no emoji, no sparkles, no uppercase tracked labels, no
"Welcome back", no fake vanity numbers; Korean copy is mostly natural (해요체, concrete nouns: 막차, 동승, 골목 2차).

### (b) Beauty

- **Hierarchy.** On the phone start screen the eye has five 800-weight targets above the fold (h1, `41,700원`, the
  CTA, `41,700원` again, `27,300원 아껴요`). Price should lead; headings should be calm.
- **Type scale.** 11 / 12 / 12.5 / 13 / 13.5 / 14 / 15 / 15.5 / 16 / 17 / 18 / 19 / 20 / 22 / 24 / 26 / 28 / 30 / 36 / 56 —
  about twenty sizes. Top Korean consumer apps (Toss, 당근, 카카오T) run on ~6 with 400/500/600/700 and lean on
  size and grey, not weight.
- **Spacing.** Cards all 20px padding / 16px apart; no difference between "inside a group" and "between groups".
- **Alignment.** Mostly good (tabular figures, right-aligned values). The theme badge, time and title in a package
  card start on three different baselines.
- **Colour discipline.** Light theme warm paper + ink is right for the brief; the amber is overused as a fill and the
  funding bar brings in three off-world hues. Dark ink-navy is handsome; the lifted navy cards + beige-ish wells read
  slightly muddy.
- **Density.** Package cards are ~700px tall each on a phone: price, funding bar + legend + fee lines, route strip,
  four fact rows, CTA. Good content, but everything has the same weight so scanning three cards is tiring.
- **Map / charts.** Grey OSM tiles at full label density compete with the route; the console maps show Leaflet's
  flag prefix. Charts are restrained (good).
- **Shell.** Desktop sidebar: the `정책·상권 콘솔` link is permanently drawn as a boxed card, so two items look
  selected at once.

### (c) Accessibility issues axe can't see (plus what it did see)

1. **Broken route:** `#/run` crashed in every theme/width (`map.js` lost its `amenityIcon` export) — a blank error screen.
2. **Focus obscured (2.4.11):** the fixed phone tab bar / buy bar covers ~64–80px at the bottom; no
   `scroll-padding-bottom`, so tabbing down the page puts focused controls under the bar.
3. **Non-text contrast (1.4.11):** text inputs, selects and the stepper use a border at ~1.9:1 against white; console
   selects/inputs the same. A field whose only boundary is a 1.9:1 line fails.
4. **Reading/focus order vs visual order (1.3.2, 2.4.3):** on the phone start screen CSS `order` shows proof → how →
   evidence → live while DOM (and Tab) goes how → proof → live → evidence.
5. **State that looks like selection:** the boxed console link in the sidebar reads as `aria-current` to sighted
   users; keyboard users see two "current" items.
6. **Small text:** console calendar heads and forecast labels 10.5px, chips 11.5px; tab-bar labels 11px.
7. **Duplicate landmark names:** detail and run have a `section` "동선 지도" and a map `region` "동선 지도"
   (axe `landmark-unique`); console discount tab leaves its tooltip outside landmarks (axe `region`).
8. **Theme control:** dark mode follows the OS only; CSS supports `data-theme` but there is no way to pick it.
9. Positives: skip link, `:focus-visible` ring, native `<dialog>` sheet with focus return, roving-tab console nav,
   live regions on parse/plan, `role=img` labels on bar charts, colour never the only cue for congestion, map
   alternatives (timeline / tables) present, reduced-motion respected.

axe before (live, all routes, both widths and themes): `landmark-unique` ×5 (detail, run), `region` ×1 (console
discount). Console errors: run route crash ×3; backend 500s on `/api/bench`, `/api/frontier` during the backend
change (cleared after restart).

---

## 2. Direction kept, and the priority list

The direction ("서울의 밤, 가로등 불빛": warm paper / ink-navy, one sodium-amber accent, Pretendard) is right for a
night-time Seoul product and is **kept**. What was weak was discipline, not the idea, so this is a polish pass with a
few bold moves rather than a re-skin. Ranked by effect on the three demands (B = beautiful, H = not AI-looking,
A = accessible):

| # | Change | Demand | Where |
|---|--------|--------|-------|
| 1 | `#/run` crash fixed (`amenityIcon` export restored in `map.js`) | A, B | js/map.js |
| 2 | **Weight ladder**: 800 gone except map numerals; prices 700, headings 600–650, labels/nav 500. Hierarchy now comes from size and grey | B, H | app.css, console.css |
| 3 | **Radius system**: cards 16, buttons 12 (large 14), controls/wells 10, segmented 12/8, chips 10; capsules only for status (congestion) and switches | H, B | tokens.css, app.css, console.css |
| 4 | **Honesty tags** `가정치 / 예측 / 시뮬레이션 / 샘플` are a glyph + word (dashed ring = estimate, solid dot = live) instead of dashed boxes in every card corner | H | app.css `.tag` |
| 5 | **Dataset IDs** are underlined references, not grey chips; **console provenance** is inline glyph text with muted, truncated identifiers instead of bordered pills | H | app.css `.ds-id`, console.css `.cx-src` |
| 6 | **One amber action per screen**: package-card CTA → secondary; amber fills only on 패키지 만들기 / 결제 준비 / send | H, B | packages.js |
| 7 | **Funding bar in the product's own colours**: amber = shared taxi, ink = alley shop, ink 58% = off-peak reward, hatched ink = partners (was stock blue / pink / green) | B, H | app.css `.f-*` |
| 8 | **No accent washes**: hero proof line is a ruled row, gender ask is a neutral card (flat inside the ride panel and sheet), console mock banner is a hairline | H, B | app.css, console.css |
| 9 | **One selected item in the sidebar** (the console link was permanently boxed) | A, B | app.css |
| 10 | **Card-in-card removed** where it added nothing: live widgets are rows inside one card | B, H | app.css |
| 11 | Theme badge `균형` is a word, saving rate is text after a hairline, explain list is bullets (not a ✓ checklist) titled `이 동선을 고른 이유` instead of `AI가 이렇게 짰어요` | H | app.css, i18n.js |
| 12 | **Console**: tab and plan index numbers hidden, hero figure 56 → 48, selects/inputs ≥ 3:1, nothing under 11px, Leaflet flag prefix removed | H, A | console.css, shared.js |
| 13 | **Spacing rhythm**: phone sections 24 apart (16 before), cards 20 inside, detail 20 — groups now read as groups | B | app.css |
| 14 | **Maps recede**: tiles at lower contrast/opacity in both themes, so the route and stops lead | B | app.css, console.css |
| 15 | **Focus not obscured** (2.4.11): `scroll-padding-bottom` clears the fixed tab bar / buy bar | A | app.css |
| 16 | **Field boundaries ≥ 3:1** (1.4.11): inputs, selects, stepper, console controls — 1.84 → 4.02:1 light, 2.28 → 5.27:1 dark | A | app.css, console.css |
| 17 | **Reading order = focus order** on the phone start screen (CSS `order` removed; DOM order is hero → how → proof → live → facts) | A | app.css |
| 18 | **Unique landmarks**: map regions say what they are (`동선 지도 · 움직이는 지도, 같은 내용은 아래 목록에 있어요`); console tooltip lives inside `<main>` | A | map.js, shared.js |
| 19 | **Light/dark toggle** (moon button in top bar and sidebar): `aria-pressed`, remembered, applied before first paint (no flash), maps and charts redraw, `theme-color` follows | A | index.html, main.js, tokens.css |
| 20 | **Last-train guarantee UI** (backend change): `home_plan` shown on cards (`23:08까지 봉은사역 → 막차 23:56`), sheet and detail; matched share shows its fallback (`취소되면 23:20까지 봉은사역 → 막차 23:56`); `after_last_train` shows a calm warning with reason and the engine's alternatives; `subway` / `taxi` legs have icons, labels, map / timeline / legend styles; null taxi fares render `—`, never `null원` | A, B | ui.js, packages.js, detail.js, lanes.js, i18n.js, app.css |
| 21 | **Console ↔ backend sync**: adoption curve live (probe doubles as the 5% row, cached per area/event: 6 POSTs instead of 7 per visit), `/api/models` headline strings shown, `/api/frontier` `role` preferred, LP bound labelled `이론 하한(연속 완화)` with the managed plan's queue next to it and the engine's note | A (honesty) | data.js, models.js, frontier.js, exitwave.js |
| 22 | **Focus stays on the theme / language switch** after the redraw (was thrown to `<main>`) | A | main.js |
| 23 | **Long real show titles** (KOPIS) wrap inside the parsed pills; the form column can't be widened past the screen (320px fix) | A, B | app.css |
| 24 | Crowded top bar: brand never wraps (`N차` / `로` in mock mode at 390), scope hides when the mock flag shows on narrow phones | B | app.css |

Not changed on purpose: the lanes diagram (the signature), the price compare bars, the copy register (해요체 in
the app, 합니다 in the console), the sheet / dialog mechanics, every id, `data-role`, route and API call.
Scripts that drove the edits are kept for review: `scripts/css_pass.py`, `scripts/homeplan_pass.py` (asserted
one-match replacements).

---

## 3. Verification (after)

Server restarted twice to pick up the backend changes (adoption, models, frontier role, LP label, last-train
guarantee). All runs use the system Chrome via Playwright, `reduced_motion=reduce` for stable shots.

| Check | Before | After |
|-------|--------|-------|
| axe-core 4.10.2, WCAG 2.0/2.1/2.2 A+AA **and best-practice**, every route incl. sheet and 8 console tabs, 390 + 1440, light + dark, **live** | 6 violation types (`landmark-unique` ×5, `region` ×1) + `#/run` crashed (not testable) | **0** on 58 page checks, 0 console errors (round-1 final run; round 2 below) |
| same, **mock** (`?mock=1`) | 9 violation types (`landmark-unique` ×6, `region` ×3) | **0** on 58 page checks |
| same, **English UI** (mock, 390 + 1440) | — | **0** on 13 page checks |
| console errors / page errors / failed requests | run-route `SyntaxError` ×3; 500s during the backend swap | **0** in every context |
| horizontal scroll at 390 / 1440 | none | none |
| horizontal scroll at **320px** and **200% zoom** (640×450 CSS px), every route, live + mock | — | none on any route (first run found `#/start` at 320 widening to 453px once a long real KOPIS title appeared as a parsed pill → pills now wrap and the form column is `minmax(0, 1fr)`; re-checked with `scripts/recheck.py`: 320 and 640 clean on start, packages, detail) |
| worst-case data (60-char title, unbroken 30-char shop names, 8-digit prices, long station) at 320 / 390 / 1440 | — | no overflow, no `undefined` / `NaN` / `null원` (`scripts/homeplan_check.py`) |
| keyboard walkthrough (`verify.json`) | — | desktop and phone: first Tab = skip link → main; Tab reaches the sentence field; Enter plans and opens packages; focus moves into the new screen; 8 Tabs to the first card's `동선 보기` (visible ring); phone: Enter opens the sheet with focus inside, Escape returns focus to the card; detail opens; `결제 준비` reachable (12 Tabs desktop, 30 phone); theme and language switches work with Enter and **keep focus on the switch** (fixed: the redraw used to throw focus to `<main>`) |
| focus never fully hidden under the fixed bars (Tab through start / packages / detail at 390) | not guarded | 0 of 203 focus stops fully hidden (start 67, packages 68, detail 68) |
| start screen loads Leaflet / Chart.js | no / no | no / no (38 requests) |
| start LCP / CLS (phone, cold, local) | 456 ms / 0.021 (W1 `perf.json`) | 136 ms / 0 (same machine, local server; no regression) |

### Backend sync checks (orchestrator requests)

- **Adoption sensitivity is live**: in live mode the overview and 분산 시뮬레이션 show the 1–30% curve from
  `POST /api/simulate` with `adoption`; the `일부 패널은 목 데이터` banner and the ▨ chip are gone (`after/dash-overview--*-live.jpg`,
  `after/dash-dispersion--*-live.jpg`). The curve is cached per area/event and the probe is reused as the 5% row, so a
  visit costs 18 of the 30-token rate bucket instead of 21, once.
- **`/api/models` headline** (list of strings) now prints in the model registry (it was silently dropped: the old code
  only read `{venue, eli}` objects).
- **`/api/frontier` `role`** (`anchor` / `dispersal` / null) is preferred over the `/api/alleys` fallback.
- **Exit-wave LP bound** is labelled with the API's `label` (`이론 하한(연속 완화)`), shows the managed plan's queue
  next to it, and prints the API's `note`, so 0 vs 412 can't be misread.
- **Last-train guarantee**: tested with `ev-002` (Saturday, unmatched → subway: card `23:08까지 봉은사역 → 막차 23:56`,
  `귀가 지하철 1,550원`, taxi shown only as `택시라면 (참고)`), `ev-003` woman alone to 강동구 (matched `taxi_share`:
  `4인 동승 택시 · 1인 6,400원` + `취소되면 23:20까지 봉은사역 → 막차 23:56`), and an after-last-train case
  (ev-006 was not back in `events.json`, so the case is the engine's exact shape — `mode: taxi_solo`,
  `after_last_train: true`, the five `alternatives` — injected into session state; `homeplan/late-after-last-*.jpg`).
  Subway / taxi legs show their icon and label on the card strip, timeline, map legend and map line; no leg without
  an icon. The 반딧불이버스 coverage line arrives in `explain` and is listed under `이 동선을 고른 이유`.

## 4. Before / after

Side-by-side pairs (top of each page) in `pairs/`; full pages in `before/`, `after/`, `before-mock/`, `after-mock/`,
`after-en/`; home-plan cases in `homeplan/`.

| Screen | Pair |
|--------|------|
| Start, phone light / dark | `pairs/start-phone-light.jpg`, `pairs/start-phone-dark.jpg` |
| Packages, phone light | `pairs/packages-phone-light.jpg` |
| Package sheet, phone | `pairs/sheet-phone-light.jpg` |
| Detail, phone light / desktop light | `pairs/detail-phone-light.jpg`, `pairs/detail-desk-light.jpg` |
| Start, desktop light | `pairs/start-desk-light.jpg` |
| Packages, desktop dark | `pairs/packages-desk-dark.jpg` |
| Console overview, desktop light | `pairs/console-overview-desk-light.jpg` |
| Console frontier, phone light | `pairs/console-frontier-phone-light.jpg` |
| Run, phone light (before = crash) | `pairs/run-phone-light.jpg` |

(Live data differs between the two runs — different events, prices — so compare treatment, not numbers.)

## 5. Scores and what I'd still do

| Demand | Before | After | Why it moved / why not higher |
|--------|--------|-------|-------------------------------|
| 이쁘게 (beautiful) | 6 | 7.5 | Calmer weight ladder, one accent, funding bar in-world, maps recede, real rhythm. Still a stack of same-shape cards on the phone; the hero has no "moment" beyond the price line |
| AI티 없이 (not AI-looking) | 5 | 7.5 | Badges, capsules, chip walls, index numbers, ✓ checklist, `AI가 …` heading and triple CTAs gone. Remaining tells: icon + bold title + grey line list on start, big-number stat column |
| 접근성 (accessible) | 7 | 9 | 0 axe violations (incl. best-practice) on 129 page checks across routes, widths, themes, live/mock and EN, 2.4.11 / 1.4.11 / 1.3.2 fixed, theme control added, broken route fixed. Not done: real screen-reader pass (NVDA/VoiceOver), Windows high-contrast check of the console charts |

Recommended after round 1 — items 1–4 below were then implemented in round 2 (section 6):
1. Give the start hero one real *moment*: draw the 69,000 → 41,700 receipt as an object (a torn ticket with the
   three legs) instead of a ruled text line, and let the lanes diagram move up beside it on desktop.
2. Replace the `어떻게 더 싸지나요` icon list with the lanes diagram annotated in place (three callouts on the lines).
3. Phone package cards: collapse funding + fee lines behind the price (a `할인 내역` disclosure) — cards drop ~200px.
4. Console: one hero chart per tab (the frontier map, the exit-wave Gantt) at full width; the second-tier charts at
   half size; today every chart is the same card size.
5. NVDA + VoiceOver pass on the sheet, the lanes `role=img` text and the console heatmap grid.

---

## 6. Round 2 — the "recommended but not done" list, implemented

Asked by the orchestrator after reviewing the pairs. Same verification bar. Pairs `pairs/r2-*.jpg` compare the
round-1 result (`after-r1/`) with the final state (`after/`).

| # | Change | Where |
|---|--------|-------|
| R2-1 | **The 69,000 → 41,700 example is a drawn ticket**: three legs on the left (1차 잠실종합운동장 · 2차 삼전동 골목 · 귀가 마곡 3인 동승) on the lanes vocabulary (ink dot → amber dot → square, ink line turning amber for the shared ride), the price on a stub behind a dashed perforation with notches cut by a CSS mask and a soft drop-shadow, the only object on the page that floats. Phone: under the lede. Desktop: top of the `따로 사면 vs N차로` card (the duplicate route sentence hides) | start.js `ticketHTML`, app.css `.ticket` |
| R2-2 | **Callouts on the lanes diagram replace the icon list**: numbered markers 1–3 in a right gutter of the diagram with dashed leaders (where the lanes spread, the alley stops, where everyone meets and rides home); the three notes sit beside the diagram on wide screens, each aligned to its marker (no overlap), and below it on a phone. Note 3 now mentions the last-train guarantee | lanes.js `callouts`, start.js `CALLOUTS`, app.css `.how-co` |
| R2-3 | **Package cards fold the funding lines**: the bar and `할인 6,900원을 내는 곳 · 내역` stay as a glance; legend, fee and net saving open on request (native `<details>`, 44px target). Detail screen keeps the full breakdown | price.js `fundBarHTML({fold})`, packages.js |
| R2-4 | **Console: one hero per tab** (`.cx-hero`: widest in its row, 18px heading, 400px chart / 520px map, 24px padding; neighbours step down to 240–280px charts): 체류 전환 = venue ELI ranking 8/4, 골목 잠재력 = frontier map 8/4, 분산 = timeline (moved up, straight under the scenario numbers), 역혼잡 할인 = the station × 15-min heatmap, 퇴장 파동 = platform queue chart 8/4, 실시간 = trash-risk map 8/4. Peer KPI tiles became one divided container instead of six separate cards | console views, console.css |
| R2-5 | **Example chips land on the intended events**, each with a date: `12월 12일 잠실 …` → ev-002, `12월 5일 올림픽공원 …` → ev-001, `11월 27일 서울시향 …` → the real KOPIS/서울문화 show, labelled `실제 공연`, plus running and visitor examples. The chip's event is re-applied after parsing if the parser drifts. Checked by `scripts/examples_check.py` (all 5 OK) and end to end (`scripts/round2_e2e.py`): ev-002 packages carry 3,100–3,400원 off-peak rewards, ev-001 5,000원; the real 1,527-seat concert shows 200원, as it should | start.js `EXAMPLES` |
| R2-6 | **Package span ends at the last stop; home arrival is its own time**: `21:50–23:19 · 집 도착 01:21` on the detail header and sheet, `집 도착 01:21` right-aligned on each card; concierge cards show the span only | ui.js `packageSpan`, detail.js, packages.js, concierge.js |
| R2-7 | **ev-006 re-tested with real engine output** (K2 restored it): 31 Dec countdown, home in 노원 → all three packages `after_last_train: true`, `home_plan.mode: taxi_solo`, 4 alternatives; cards show `막차 이후 귀가` with the alternatives, detail shows the warning block; no `undefined` / `NaN` / `null원` (`homeplan/ev006-*.jpg`, `plan-ev006.json`) | — |

| R2-8 | **Map markers push away from their neighbour** (a stop just west of another moves further west) and the "too close" distance scales with how spread out the stops are. Found by axe as `target-size` once chip 1 started planning ev-002 (two Coex-area stops 230m apart overlapped by 25px) | map.js `spreadOffsets`, `drawPackage` |

Round-2 pairs (left: round 1, right: final): `pairs/r2-start-phone-light.jpg` (ticket, callouts),
`pairs/r2-start-desk-light.jpg`, `pairs/r2-packages-phone-light.jpg` (folded funding, span + `집 도착`),
`pairs/r2-detail-phone-light.jpg` (header span), `pairs/r2-console-dispersion-desk-light.jpg` (hero timeline moved up,
divided KPI strip), `pairs/r2-console-frontier-desk-light.jpg`, `pairs/r2-console-exit-desk-light.jpg`. The original
before/after pairs in section 4 were regenerated against the final state.

### Round 2 verification (final state)

| Check | Result |
|-------|--------|
| axe-core 4.10.2, WCAG A/AA + best-practice, live, every route + sheet + 8 console tabs, 390 + 1440, light + dark | **0** on 58 page checks (`after/report-live-*.json`), 0 console errors |
| same, mock | **0** on 58 page checks (`after-mock/report-mock-*.json`) |
| same, English UI (mock) | **0** on 15 page checks (`after-en/report-mock-phone+desk-light.json`) |
| reflow at 320px and at 200% zoom, every route, live + mock (`verify.json`) | no horizontal scroll; `scripts/recheck.py` also clean on start-after-parse, packages, detail |
| keyboard walkthrough (desktop + phone) | all 20 steps pass (skip link, sentence + Enter, 9 Tabs to the first card, sheet open / Escape return, detail, 결제 준비, theme toggle keeps focus) |
| focus hidden under fixed bars | 0 of 202 stops |
| start screen | no Leaflet / Chart.js; LCP 156 ms, CLS 0 (ticket added no shift) |
| example chips | 5 / 5 land on the intended event (`scripts/examples_check.py`); end-to-end off-peak rewards ev-002 3,100–3,400원, ev-001 5,000원, real show 200원 (`scripts/round2_e2e.py`) |
| home plan + worst-case data (`scripts/homeplan_check.py`) and ev-006 real output | no errors, no `undefined` / `NaN` / `null원`, no leg without an icon, no overflow at 320 |

### Scores after round 2

| Demand | Cold | Round 1 | Round 2 |
|--------|------|---------|---------|
| 이쁘게 | 6 | 7.5 | **8** — the start screen now has a real object (the ticket) and the diagram carries the explanation; console tabs read hero-first |
| AI티 없이 | 5 | 7.5 | **8.5** — the icon + bold title + grey line list and the row of equal KPI cards are gone; what is left is product-specific (ticket, lanes, home plan) |
| 접근성 | 7 | 9 | **9** — same bar held; the new pieces (ticket as a labelled group with sr-only price roles, numbered notes in DOM order after the diagram, native `<details>` fold) add no violations |

Still recommended: an NVDA + VoiceOver pass (sheet, lanes `role=img` text, console heatmap grid); the real-show chip
(`11월 27일 서울시향 …`) expires after 27 Nov, so swap it for the next real show before the demo (the chip re-applies
its `expect` id only while that event is in `/api/events`).

---

## 7. Round 3 — engine commit 23ee441

| # | Change | Where |
|---|--------|-------|
| R3-1 | **Sold out, stated calmly**: when a package carries `sold_out_reason`, the card and the detail screen show one neutral note `이 골목은 이 시간대 자리가 찼어요` with the engine's reason under it (grey surface, info icon, no red). The package stays readable | ui.js `soldOutHTML`, packages.js, detail.js, app.css `.soldout` |
| R3-2 | **Remaining seats where they matter**: the detail timeline adds `남은 자리 n석` to an alley stop from `meta.seat_capacity[alley_code].remaining_seats`, only when fewer than 300 are left (`자리 없음` at 0); big numbers like 1,986 are noise and stay hidden | ui.js `seatsLeftText`, detail.js |
| R3-3 | **~0원 off-peak reward explained**: when an event package has `pigouvian` but no discount (ev-002 now has essentially no station queue), cards and detail say `분산 보상 없음 · 이 공연은 역이 붐비지 않을 것으로 예측돼 분산 보상이 없어요` in muted text instead of dropping the row or printing `−0원` | price.js `offPeakNone`, packages.js, detail.js |
| R3-4 | **Console 분산: compliance is an explicit assumption** with a toggle that recomputes (`75% 기본` / `43% 고베 낮은 경우`, `aria-pressed`, keyboard): the request sends `compliance`, the params line reads `배정을 따르는 비율 75% 가정 (실현 77%) · 보정: 공연 퇴장 곡선으로 보정 · …` from `params.compliance`, `compliance_realized` and `calibration` (fitted-2023-25 / fitted-concert / legacy named in Korean). Checked live: switching to 43% recomputes the tiles and the line reads `43% 가정 (실현 41%)` | console/dispersion.js, console/data.js `getSim(…, extra)` |
| R3-5 | **All mocks regenerated from the live local API / engine** after the change: consumer `app/web/mock/*.json` (parse captures for the five chips, plans for event / F / M / running / foreign / daily, concierge, run course, simulate, events, places, alleys, trash, areas, models, sources, subway, external events) and console `app/web/mock/console/*.json` (linger, frontier, externality incl. the stale `externality-jamsil.json`, bench, exit waves, alleys, places, trash, events, buzz, simulate for the six sample events, models, sources, realtime, adoption curves). Hand-made samples with no live source (weather, realtime POI map, plogging verify) were kept. `index.json` rebuilt. Scripts: `scripts/regen_consumer_mocks.py`, `scripts/make_console_mocks.py`, `scripts/make_adoption.py` (W2's, pointed at 8805) | app/web/mock |
| R3-6 | **Hard-coded numbers**: searched all web JS/HTML for the old headline figures (32%, 32.6, 10,663, 545만/653만, 3.67, 1.31, 412, 1,154, 3,322 → 2,266, 1.1억, 751만 …): **none are hard-coded**; every engine figure on screen is read from the API. The literal figures left are observed-data facts (97%, 10.6배, 77%, 167일, 2/13 from OA-12921 / OA-15572), the illustrative 69,000 → 41,700 example (labelled 가정치) and rule constants (5,000원 cap, 6% ELI goal, labelled 가정) | — |

### Round 3 verification

| Check | Result |
|-------|--------|
| axe (WCAG A/AA + best-practice), live, all routes + sheet + 8 console tabs, 390 + 1440, light + dark | **0** on 58 page checks, 0 console errors |
| same, mock (with the regenerated mocks) | **0** on 58 page checks, 0 console errors (a first run caught a malformed console `index.json` from the rebuild — fixed) |
| English UI (mock) | **0** on 15 page checks |
| reflow at 320px and 200% zoom, every route, live + mock | no horizontal scroll |
| keyboard walkthrough | 20 / 20 steps |
| focus hidden under fixed bars | 0 of 205 stops |
| start LCP / CLS, libraries on start | 120 ms / 0, no Leaflet / Chart.js |
| sold-out + seats + ~0원 reward render (`scripts/round3_check.py`, engine shape injected) | all shown, no errors (`homeplan/soldout-*.jpg`) |
| compliance toggle live (`scripts/round3_check.py`) | recomputes; params line names compliance and calibration (`homeplan/dispersion-compliance-043.jpg`) |
| example chips, home-plan regression | 5 / 5 chips on target; no `undefined` / `NaN` / `null원` |

Note: the mock adoption curve is a 5-seed mean (ev-002: −2.6 / −9.0 / −22.8 % at 3 / 10 / 30 %), so it differs slightly
from the single live run the orchestrator quoted (−2.3 / −7.6 / −22.3 %); live mode always computes from the API.

---

## 8. Round 4 — destination ELI, shuttered alleys

| # | Change | Where |
|---|--------|-------|
| R4-1 | **All mocks regenerated again** from the local API and engine (new package mix without shuttered alleys, `meta.excluded_alleys`, `night_ticket_won` in simulate, `eli_dest` in linger). One script now does the whole job, including the sample-event simulate files, the adoption method text and the console `index.json`: `scripts/regen_all.py` | app/web/mock |
| R4-2 | **체류 전환 지수 tab: pilot metric panel** `시범 지표: N차로 골목 귀가역 기준 체류 (eli_dest)` in the right column above the model card (the venue ranking stays the only hero). It shows the baseline (잠실종합운동장 0.23%, 95% 구간 0.00~0.40%, 604 nights), the derived return stations with their weights as thin share bars (삼전 40%, 석촌고분 27%, 석촌(8)·(9) 10%, 송파 8%, 송파나루 4%), and `+2%p를 확인하려면 군당 약 16밤` with the per-night SD it rests on. It follows the venue selector and has an empty state if a venue has no value | console/linger.js `drawDest`, data.js `venueReport`, console.css `.cx-dest` |
| R4-3 | **Overview**: under the ELI tile, one line — `시범 사업은 이 고전 ELI가 아니라 N차로 골목 귀가역 기준 체류(eli_dest)와 귀가 승차 비율로 잽니다.` | console/overview.js |

Verification (same bar): axe **0** on 58 live + 58 mock + 15 English page checks (English now includes the linger
tab), 0 console errors, no horizontal scroll at 320px or 200% zoom on any route (live + mock), keyboard 20 / 20,
0 of 205 focus stops hidden under the fixed bars, start LCP 152 ms / CLS 0 with no Leaflet or Chart.js, home-plan /
worst-case render clean.
