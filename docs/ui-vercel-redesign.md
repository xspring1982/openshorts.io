# Dashboard redesign — Vercel/Geist system

The dashboard, the marketing landing page and the static SEO pages now share one
visual system modelled on Vercel: a monochrome Geist surface, a single blue
accent, flat 1px-bordered surfaces and sentence-case copy. The old "Lumen · Night
Foundry" theme (warm oklch palette, Instrument Serif display, orange/brass
accent, 999px pills, radial-gradient cards) is gone.

The change is token-level. Components still use the same class names (`card`,
`btn-primary`, `eyebrow`, `readout`, `input-field`, `badge-*`) and Tailwind
colour utilities (`bg-paper`, `text-ink2`, `border-rule`, `bg-brass`…), so the
whole app adopts the system without a rewrite. Changing the look again means
editing the three files below, not hundreds of components.

## 1. Where the design lives

| File | Responsibility |
|---|---|
| `dashboard/src/tokens.css` | CSS custom properties: palette, typography, geometry, motion |
| `dashboard/tailwind.config.js` | Maps the same palette/fonts/radii to Tailwind utilities |
| `dashboard/src/index.css` | Base layer, `.card`, `.btn-*`, `.badge-*`, `.input-field`, `.eyebrow`, `.readout`, focus rings, scrollbars |
| `dashboard/src/landing.css` | Landing-only compositions: blueprint hero grid, marquee, apparatus, meter strip |
| `dashboard/seo/nav.js` | Self-contained CSS for the shared site header (React + static pages) |
| `dashboard/seo/render.js` | Self-contained CSS for the static SEO documents |
| `dashboard/seo/components.js`, `dashboard/seo/landing-fallback.js` | Widget styles and the crawler-visible landing fallback |
| `dashboard/public/fonts.css` | Self-hosted Geist, Geist Mono and the video overlay fonts |

`tokens.css` and `tailwind.config.js` must stay in sync: CSS variables feed the
component classes, while Tailwind utilities compile literal values (so alpha
modifiers such as `bg-brass/10` keep working).

## 2. Palette

| Token | Value | Use |
|---|---|---|
| `--color-paper` | `#000000` | page shell, inputs |
| `--color-paper-2` | `#0a0a0a` | cards |
| `--color-paper-3` | `#141414` | raised rows, hover surfaces |
| `--color-ink` | `#ededed` | headings, primary text |
| `--color-ink-2` | `#a1a1a1` | body text |
| `--color-muted` | `#7d7d7d` | secondary labels |
| `--color-rule` | `rgb(255 255 255 / .10)` | 1px card and section borders |
| `--color-rule-2` | `rgb(255 255 255 / .18)` | input borders, stronger dividers |
| `--color-accent` | `#0070f3` | links, focus, selected state, brand accent |
| `--color-accent-2` | `#ff0080` | the gradient's warm end only |
| `--color-ok` | `#2fbf71` | success badges |
| `--color-warn` | `#f5a623` | warnings |
| `--color-danger` | `#ff5c5c` | destructive actions, errors |

Tailwind aliases keep older components working: `paper`, `paper2`, `paper3`,
`ink`, `ink2`, `muted`, `brass` (now blue), `brassink`, `coral`, `ok`, `warn`,
`danger`, plus `background`/`surface`/`primary`/`accent` for legacy names.

The signature Vercel four-stop gradient (`#007cf0 → #00dfd8 → #7928ca →
#ff0080`) appears once per view at most: the landing hero word (`viral shorts`)
and the app's "Create Viral Shorts" headline. It is the `.text-gradient` utility.

## 3. Typography

| Role | Family | Notes |
|---|---|---|
| Display / headings | Geist | weight 600, tracking `-0.02em` (hero `-0.04em`) |
| Body / UI | Geist | sentence case, no forced lowercase |
| Machine labels | Geist Mono | `.eyebrow` and `.readout`, uppercase, 10.5–11px, tracking `.06em` |
| Video overlay text | Noto Serif / DejaVu | burned into clips, not part of the UI |

Geist and Geist Mono are self-hosted in `dashboard/public/fonts/` (latin +
latin-ext WOFF2 subsets) and declared in `public/fonts.css`. No request goes to
Google Fonts. The old Instrument Serif face is no longer referenced by the UI.

The previous theme lowercased every heading, button and nav label through the
`lowercase` utility. That utility is now a no-op (`.lowercase { text-transform:
none }`), so copy reads as authored: Vercel-style sentence case. Marketing copy
in `Landing.jsx` and the SEO renderers was rewritten to match; `.eyebrow` and
`readout` keep their deliberate uppercase.

## 4. Geometry and motion

| Token | Value | Use |
|---|---|---|
| `--radius-card` | `8px` | cards, panels, static-page callouts |
| `--radius-input` | `6px` | buttons, inputs, selects, nav CTA |
| `--ease-out` | `cubic-bezier(.16,1,.3,1)` | all hovers and transitions |
| `--dur-short` | `180ms` | hover/press |
| `--dur-reveal` | `600ms` | view reveals |

Cards are flat: no radial "paper emission", no glass. Hover lifts them by only
2px and swaps the border to `rule-2`. Primary buttons are white on black with a
6px radius (not pills); ghost buttons are transparent with a hairline border.
Badges remain small rounded pills because they are status chips, not buttons.

## 5. Surface-by-surface changes

### App shell (`App.jsx`)

- Sidebar active item: `bg-paper3`, `text-ink`, 6px radius, 2px blue rail.
- Header, drawers and modals use the same card/rule palette; no warm cast.
- Focus rings are `2px solid #0070f3` with a 2px offset on every interactive
  element; inputs add a 1px blue ring on focus.
- "Create Viral Shorts" uses the gradient on the second phrase only.

### Settings → AI model (`ModelSettings.jsx`)

- Provider tiles are hairline cards; the selected tile uses the blue border and
  a subtle blue tint.
- Key fields show a masked value and a source badge (`server`, `.env`, `none`);
  blank keeps the saved key.
- Buttons follow the same primary/ghost hierarchy; the advanced vision panel is
  collapsed by default so the common path stays short.

### Landing (`Landing.jsx`, `landing.css`)

- Blueprint grid is a neutral white hairline every 64px with one blue radial
  emission at the top centre (previously a warm emission offset to the right).
- Display type is Geist 600, tracking `-0.04em`, sentence case.
- The hero verb uses the four-stop gradient instead of a solid coral underline.
- Apparatus, crop guides and meter ticks use blue as the single accent.
- Static SEO pages (`seo/*.js`) were updated by hand because they never load the
  React stylesheet: same palette, Geist headings, white CTA buttons, 6–8px radii,
  sentence case.

### `index.html`

- `theme-color` is `#000000` so mobile browser chrome matches the black shell.
- `color-scheme: dark` keeps native controls dark.

## 6. Accessibility

- Text contrast: `#ededed` on `#000` ≈ 18:1, `#a1a1a1` on `#000` ≈ 8.7:1,
  `#7d7d7d` on `#000` ≈ 4.6:1 (the smallest labels meet AA for normal text).
- Blue `#0070f3` is used for focus and borders, not for small body copy on
  black; button labels are black on white.
- `prefers-reduced-motion` collapses every animation and transition to 0.01ms.
- Focus is never removed: global `:focus-visible` plus component-level rings.
- The theme is dark-only, declared in `index.html`; there is no light-mode
  fallback to test or maintain.

## 7. How to adjust or revert

- **Change the accent** — edit `--color-accent` in `tokens.css` *and* `brass` in
  `tailwind.config.js` (and the literal values in `seo/nav.js`,
  `seo/render.js`, `seo/components.js`, `seo/landing-fallback.js`, which are
  inlined for the static pages).
- **Change radii** — `--radius-card` / `--radius-input` plus `borderRadius` in
  the Tailwind config.
- **Change type** — `--font-display`, `--font-body`, `--font-mono`; keep the
  `@font-face` files in `public/fonts/` self-hosted.
- **Restore the old theme** — the previous values are in git history:
  `git log -p -- dashboard/src/tokens.css dashboard/tailwind.config.js` before
  this change. Nothing outside the files listed in §1 needs to be touched.

## 8. Verification

The redesign was checked with a headless Chromium pass against the dev server:

- `body` computes to `rgb(0,0,0)` / `#a1a1a1` / Geist.
- `.card` computes to `#0a0a0a`, `rgba(255,255,255,.10)` border, `8px` radius.
- `.btn-primary` computes to `#ededed` on black, `6px` radius, weight 500,
  `text-transform: none`.
- The active nav item computes to `#ededed` on `#141414`, `6px` radius.
- The hero computes to Geist 600 with the expected gradient background and
  `theme-color` `#000000`.
- `npx vite build` succeeds; no console errors on `/` or `/#app`.

Re-run it after a theme change:

```bash
docker exec openshorts-frontend sh -c 'cd /app && npx vite build'
```
