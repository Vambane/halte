# Halte design notes 📐

The small decisions that make Halte behave well, collected in one place so the README can stay fun. If you change one of these, check the test that guards it (named in brackets where there is one).

---

## Brand and tokens

- **One token file.** [`fastapi_app/static/css/tokens.css`](fastapi_app/static/css/tokens.css) holds the fonts, palette, borders, radii and shadows for the landing page *and* the app. `landing.css` only aliases the shared tokens; it never redefines a brand value. *(tests/test_brand_unified.py)*
- **Skin: light minimal iOS** (Dec 2026, inspired by the Apple theme on 21st.dev; replaced the Neo-Brutalist yellow skin). White cells on a `#F5F5F7` grey ground, label text `#1D1D1F`, tertiary text `#6E6E73`, hairline separators and soft shadows. Every text and fill pair passes WCAG AA, and the ratios written next to the text tokens are checked against the real maths. *(test_brand_pairs_meet_wcag_aa, test_contrast_comments_in_tokens_are_honest)*
- **One accent.** Blue `#0071E3` (`--accent`) is a fill under white text: the primary button, the logo square, step numbers. `#0066CC` (`--accent-text`) is the same blue for links and active labels on light surfaces, and `#E8F1FC` (`--accent-tint`) is the soft fill behind the current nav item. The retired yellow and lime must never come back. *(test_no_retired_accents_left_in_app_or_map)*
- **Fonts.** The platform's system font (`-apple-system`, then Segoe UI and Roboto), so San Francisco on Apple devices and no web font download. Times use the same font with tabular figures so columns line up. The Cabinet Grotesk and Satoshi files stay in `static/fonts/` only for `tools/make_brand_images.py`. *(test_tokens_hold_system_font_and_accent)*
- **Shape language.** 1px hairlines, 12 to 16px radii, soft blurred shadows. Nothing moves on hover: buttons darken their fill instead. Pages open with an iOS large title on the grey ground (no coloured band).
- **iOS layer.** [`ios.css`](fastapi_app/static/css/ios.css) loads last on every page and finishes the skin: white grouped cells (16px radius), 12px inputs with an accent focus ring, 7px route badges, small grey caps section labels. Segmented controls (day type, network, result tabs, stop day links) are a grey track with a white, lightly shadowed thumb, and span the full width on phones. Secondary buttons (swap, reverse, locate) are grey fills with accent icons. All iOS values are tokens in the "iOS layer" block of `tokens.css`; `ios.css` defines none and uses no hex colours. *(tests/test_ios_layer.py)*
- **Phone tab bar.** Below 768px a bottom tab bar ([`components/tabbar.html`](fastapi_app/templates/components/tabbar.html)) replaces the header nav pills: **Home**, **Plan a trip** (search, journey and stop pages) and **Map**. The current tab tints its icon and label blue, as iOS does, and carries `aria-current="page"`. It's fixed to the bottom with a frosted background, clears the iPhone home indicator via `env(safe-area-inset-bottom)` (the viewport sets `viewport-fit=cover`), and the body is padded by the same height so nothing hides under it. *(tests/test_ios_layer.py)*
- **Header.** A frosted white bar with a hairline, like an iOS navigation bar. The logo is a blue rounded square with a white bolt (the SVG uses `currentColor`).
- **Brand images.** App icons and the link preview are drawn by `python3 tools/make_brand_images.py` in the same palette; re-run it after a colour change.
- **Route colours** come from the official map and never change: trunk red, direct blue, area green, UCT navy.
- **Landing hero image.** `landing-search.webp` is a real search result. After any visual change, regenerate it with `python3 tools/landing_screenshot.py` (clock pinned, so the times never drift).

## Times and service days

- **Which timetable.** `fastapi_app/services/service_day.py` maps a date to weekday, Saturday or Sunday. South African public holidays (fixed dates, Good Friday, Family Day, and a Sunday holiday moving to Monday) run the Sunday timetable. *(tests/test_service_day.py)*
- **Live vs whole day.** Only today's own timetable hides buses that have left. Another day's timetable, or a picked date, shows the whole day.
- **After the last bus**, results switch to tomorrow's first departures on tomorrow's timetable, with a banner naming it.
- **Past midnight.** A trip that crosses midnight is stored past 24:00 (00:05 → `24:05`) so its stops stay in order. Riders always see clock time via the `clock` filter; links and queries keep the stored value. Until 06:00, yesterday's still-running trips appear first. *(tests/test_overnight.py)*

## Pages and routing

- `/` is the landing page; journey search is `/search`. Any `/?…` query is **301**-redirected to `/search?…` with a relative `Location`. *(test_root_with_query_301_to_search)*
- The landing page copy is kept honest: no "real-time", "track your bus", stars or user counts. *(test_landing_no_banned_words)*
- Search result cards are a single tap target that opens `/journey` (the full stop list). **Preview this trip** and the ⇅ return-trip button sit above the card's tap overlay and keep their own actions. *(tests/test_journey_card_hit.py)*
- On `/journey` the **Search** header tab stays active, the back link returns to the same search, and the day reads `Weekday`, `Saturday` or `Sunday`.

## Mobile (390px and down)

- The header compacts: smaller logo mark, tighter pills, and the load-shedding badge reads `Stage 0 · default`. Below 375px the wordmark hides and the bolt mark (with its `aria-label`) stays.
- Search result cards stack as depart → `Direct · N min` → arrive. Times stay full size and never truncate; long stop names shorten with an ellipsis and carry the full name as tooltip and accessible label. The "in N min" hint moves onto the `Direct` line so both stop names share one left edge.
- Result tabs scroll inside their own pill; the page itself never scrolls sideways. Card grids use `minmax(0, 1fr)` tracks and `html` sets `-webkit-text-size-adjust: 100%`, so iOS Safari can't widen cards or inflate text.
- The hidden native `<select>` behind each stop combobox is pinned with `right: 0; max-width: 100%` so it can't widen the search card.
- Long route names wrap inside their badges (stop page and journey page) instead of pushing the page wider.

## Network map

- **Tiles** are standard light OpenStreetMap (no API key), slightly desaturated with a CSS filter on the tile layer only, so route lines and stops lead.
- **Stop markers** are sized by how many routes serve them: 1 to 2 routes → radius 5 in route colour; 3 to 5 → radius 6, white; 6 or more (hubs) → radius 7, white, with a permanent name label. Each has a white halo and sits in a pane above the lines. About 96% of stops are geolocated.
- **Interaction.** Desktop: hover shows the name and routes, click opens the timetable. Touch: the first tap shows the name for about 2.5 s, the second tap opens the timetable. Highlighting a route in the legend dims other stops to about 20% opacity.
- **Legend.** On phones (480px and down) it starts collapsed behind a keyboard-accessible **Legend** button (`aria-expanded`); **Esc** closes it and returns focus to the button. On desktop it's always shown.
- The map's floating controls are frosted white panels; the Schematic / Street toggle is an iOS segmented control and active states use the blue accent.

## Trip preview

- Only ever started deliberately, from **Preview this trip** on an eligible result. Never from a legend highlight, a stop click or simply opening the map.
- Shows a single ghost marker interpolated from the timetable, on street geometry when available, otherwise schematic. Muted route colour at about 45% opacity with a hollow, dashed ring.
- While active, the map always shows `Estimated from timetable — not live GPS.`
- Hidden for soft-paired legs, stale scrapes, the wrong day type, or trips already past arrival. For transfers, v1 previews the first leg. Clock: Africa/Johannesburg.

## Load-shedding badge

- Screen readers hear only the `aria-label` (`Stage 0 (default)`). The visible text is `aria-hidden`, so "default" is never read twice.
- The fill colour carries the stage band (green, yellow, red) and the source text inherits the badge's own AA-safe colour.

## Caching

- Every local CSS and JS link, plus the `/map` iframe, carries `?v=<asset_v>`: the short `RENDER_GIT_COMMIT` SHA in production, the startup timestamp locally.
- HTML and `/static` responses send `Cache-Control: no-cache`, so browsers revalidate rather than serve stale CSS. Static files are not marked immutable, because unversioned URLs still work. *(tests/test_now_2_4_trust_health.py)*

## Cold start

- If `data/myciti.duckdb` is missing, the app rebuilds it from `data/snapshot/*.parquet`. It never runs the PDF scrape on boot.
- A missing snapshot is a loud startup failure, never a silently empty board.
- While the database warms up, a visible "Starting up…" banner shows instead of a blank page. `GET /health` reports `status`, `version`, `db_ready` and `scraped_at` without waiting on the ETL.
