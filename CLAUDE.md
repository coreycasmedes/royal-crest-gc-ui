# Royal Crest GC — UI

Marketing website for **Royal Crest General Contracting** (Dallas, TX). Built with Astro 7 (static output, React 19 islands) + TypeScript + Tailwind CSS v4. Every page is pre-rendered to HTML at build time. Hosted on GitHub Pages at `www.royalcrestgc.com`.

## Commands

```bash
npm run dev      # dev server (http://localhost:4321)
npm run build    # astro check + astro build → dist/
npm run preview  # preview the production build
npm run lint     # eslint
```

## Stack

| Layer      | Choice                                      |
|------------|---------------------------------------------|
| Framework  | Astro 7, `output: static` (Vite 8 under it) |
| Islands    | React 19 + TypeScript 6 via `@astrojs/react` |
| Images     | `astro:assets` (`<Image>`, `getImage`)      |
| Styling    | Tailwind CSS v4 (no config file)            |
| Fonts      | Libre Baskerville (headings) + Libre Franklin Variable (body), self-hosted woff2 |
| Animation  | `motion/react` (Motion v12)                 |
| Icons      | `@tabler/icons-react`                       |

`@/` is an alias for `src/` (set in `tsconfig.json`).

## Tailwind Setup

Tailwind v4 uses **no `tailwind.config.js`**. Configuration lives entirely in `src/styles/global.css` (imported by `src/layouts/Base.astro`), which also declares the `@font-face` rules. The `@theme` block:

```css
@import "tailwindcss";

@theme {
  --color-bg:      #f7f7f2;
  --color-surface: #e4e6c3;
  --color-accent:  #899878;
  --color-accent-ink: #5f6e51;
  --color-text:    #222725;
  --color-deep:    #121113;

  --font-heading: "Libre Baskerville", ui-serif, Georgia, serif;
  --font-body:    "Libre Franklin", ui-sans-serif, system-ui;
  --font-sans:    "Libre Franklin", ui-sans-serif, system-ui;
}
```

Custom utilities (`label`, `reveal`, stagger delays `delay-1`…`delay-6`, `shadow-input`, `animate-hero-actions`) are defined in `@layer utilities` inside the same file, along with the `prefers-reduced-motion` block. Do **not** create a separate config file.

The Vite plugin is wired in `astro.config.mjs`:
```js
import tailwindcss from '@tailwindcss/vite'
vite: { plugins: [tailwindcss()] }
```

## Design Guardrails
- **Avoid:** "AI-default" aesthetics (Inter font, heavy drop shadows, dark navy backgrounds).
- **Embrace:** Light, minimal construction aesthetic. Off-white base, muted sage accent, hairline border dividers.
- **Rounded corners are deliberate.** Buttons and CTAs use `rounded-2xl`, as does the full-width hero photo. Cards and photos in a grid use `rounded-xl`; a photo or control nested inside a card or photo uses `rounded-lg`. Form fields use `rounded-md`, avatars `rounded-full`. The owner has decided to keep them; do not "fix" them to sharp edges, and match these radii when adding new elements.
- **Reference:** The structural layout of uniqueconstruction.com.
- **Design-taste rules** (from the `design-taste-frontend` skill, applied 2026-10-21):
  - No em dash or en dash in visible text, alt text included. Use a hyphen, comma or parentheses.
  - No eyebrow or kicker label directly above a heading; the heading carries its own weight.
  - Functional text is at least 11px (0.72rem for uppercase labels).
  - One label per action: quote buttons say "Get a Quote" everywhere.
  - No text over photos. Captions go below the image.
  - No pure black or white: use `deep` and `bg`, and tint shadows (`shadow-deep/30`).
  - Hero: headline and buttons (the owners dropped the subhead on 2026-11-21). Nothing else.
  - No `window.addEventListener('scroll')`. Use an IntersectionObserver or Motion's `useScroll`.
  - Stacking order comes from `src/lib/layers.ts`; do not add new z-index values without adding them there.

## Design Tokens (CSS custom properties)

| Token             | Value       | Tailwind class   | Usage                          |
|-------------------|-------------|------------------|--------------------------------|
| `--color-bg`      | `#f7f7f2`   | `bg-bg`          | Page background (porcelain)    |
| `--color-surface` | `#e4e6c3`   | `bg-surface`     | Cards, borders, gap fills      |
| `--color-accent`  | `#899878`   | `text-accent`    | Brand accent — decoration only (icons, fills); 2.9:1 on bg, too light for text |
| `--color-accent-ink` | `#5f6e51` | `text-accent-ink` | Accent for text, hover states and focus rings (5.1:1 on bg) |
| `--color-text`    | `#222725`   | `text-text`      | Primary text (carbon black)    |
| `--color-deep`    | `#121113`   | `bg-deep`        | CTAs, dark fills (onyx)        |

### Opacity modifier syntax (Tailwind v4)
Use `/` modifiers for opacity variants — no inline styles needed:
- `text-text/70` — secondary text (lowest opacity that passes 4.5:1 comfortably)
- `text-text/65` — meta / placeholder text (4.7:1; don't go lower for readable text)
- `bg-accent/20` — subtle accent tint
- `border-text/10` — hairline borders

### Color mapping cheatsheet
| Old pattern                          | New class                        |
|--------------------------------------|----------------------------------|
| `style={{ color: 'var(--color-ink)' }}` | `text-text`                   |
| `style={{ color: 'var(--color-muted)' }}` | `text-text/70`              |
| `style={{ color: 'var(--color-faint)' }}` | `text-text/65`              |
| `style={{ color: 'var(--color-gold)' }}` | `text-accent-ink` (text) / `text-accent` (icons) |
| `style={{ background: '#fafaf8' }}`  | `bg-bg`                          |
| `style={{ background: 'var(--color-ink)' }}` | `bg-deep`               |
| `rgba(26,23,20,0.09)` border/gap     | `bg-surface` / `border-surface`  |

## Project Structure

Sections are listed in the order `src/pages/index.astro` renders them. `.astro` components render to plain HTML with no JavaScript. `.tsx` components are React islands, hydrated in the browser with the `client:*` directive shown.

```
astro.config.mjs        — site URL, `base` from VITE_BASE_URL (PR previews), trailingSlash 'always', React + Tailwind
public/                 — Copied to the site root unchanged
  robots.txt
  favicon.ico (16/32/48), icon.svg, favicon-96.png, apple-touch-icon.png (180, opaque),
  icon-192.png, icon-512.png, icon-mask.png (maskable), og-image.jpg — the RC-on-onyx mark
.github/workflows/
  deploy.yml            — Production deploy on push to main
  pr-preview.yml        — Per-pull-request preview deploy
src/
  pages/
    index.astro         — Home page: sections in order, hero preloads
    404.astro           — Standalone not-found page (inline CSS, no JS) → dist/404.html
    roofing-dallas.astro, exterior-renovation-dallas.astro — Service pages (ServicePage layout)
    projects/index.astro — All projects
    projects/[slug].astro — One page per project in src/content/projects
    privacy.astro       — Privacy policy, linked from the footer and the quote form
    preview-3d.astro    — Full-screen scroll house tour mock played from Blender frames, text on panels over it (noindex, not in the sitemap)
    manifest.webmanifest.ts — Web app manifest (name from business.ts, Android icons)
    sitemap.xml.ts      — /sitemap.xml: the .astro pages plus written-up projects
  content/projects/     — One .md per project (schema in src/content.config.ts)
  layouts/
    Base.astro          — <html>, <head> (Seo, favicons, font preload), scroll-reveal script
    ServicePage.astro   — Service page: intro, offerings, partners, owners, projects, reviews, areas, quote form
  styles/
    global.css          — Tailwind entry, @font-face, @theme tokens, @layer utilities
  components/
    Seo.astro           — title, description, canonical, Open Graph, JSON-LD (from business.ts)
    Header.tsx          — client:idle. Fixed nav, scroll-aware background (transparent with light text over the tour picture), mobile overlay menu
    Hero.astro          — Video-masked headline (VideoText), CTAs, hero image
    Stats.astro         — Three-metric stats band
    Badges.astro        — Brand logos, each linking to the brand's site, in an endless marquee (one color, darken on hover; pauses on hover and focus, wraps and stands still under reduced motion)
    Services.astro      — Wide/narrow grid of service cards (ServiceCard)
    Portfolio.astro     — Project photos (LayoutGrid, client:visible) with click-to-expand
    Team.astro          — Co-owner profiles
    Testimonials.astro  — Client review excerpts
    Contact.astro       — Quote form (SignupForm, client:visible), contact details, map
    Footer.astro        — Logo, nav, services list, CTA
    service/ProjectCards.astro — Project card grid linking to project pages
    MobileActionBar.tsx — client:idle. Call / Get a Quote bar on phones
    tour/TourFrames.tsx — client:idle. Draws the pre-rendered tour frame for the scroll position on a full-screen canvas
    tour/chapter-snap.ts — One chapter per wheel turn, swipe or arrow key inside the tour (off under reduced motion)
    ui/
      ServiceCard.astro         — Service card with a responsive photo; whole card is a link
      VideoText.astro           — Video clipped to text by an SVG mask built at build time; no React
      layout-grid.tsx           — LayoutGrid with click-to-expand (Aceternity)
      input.tsx                 — Text input and the shared fieldClass for every form field
      label.tsx                 — Radix UI label wrapper
      signup-form.tsx           — Quote request form; submits to Web3Forms
  lib/
    business.ts         — Every business fact: name, phone, email, hours, areas, stats
    links.ts            — page() and section() hrefs that respect the PR-preview base path
    hero.ts             — Hero image src/srcset/sizes, shared by Hero.astro and the preload
    services.ts         — Service pages: name, path, quote-form option
    projects.ts         — getProjects(), projectPath(), hasWriteUp(), isPublished()
    testimonials.ts     — Review excerpts, tagged by service
    structured-data.ts  — BUSINESS_ID, breadcrumb and Service JSON-LD
    layers.ts           — z-index scale (LAYER class strings)
    house-tour.ts       — House tour chapter ids (camera stops live in scripts/tour/tudor/tour_scene.py)
    utils.ts            — cn() utility (clsx + tailwind-merge)
  assets/               — Photos, video, logos and fonts (see Images)
```

## Business facts

Name, phone, email, hours, service area and the stats band come from `src/lib/business.ts`. Components, the JSON-LD and the 404 page all read it, so never write a phone number or the business name into a component. Change a value only after the owner approves it.

## Service and project pages

- **Projects** are Markdown files in `src/content/projects/`. Frontmatter holds the title, service (`roofing` or `exterior`), optional location and completion month, a one-line summary, photos with alt text and a sort order; the body is the write-up. A project with no body, or with `draft: true`, is `noindex` and left out of the sitemap, because a photo and one line is too thin for search. Writing the body and removing `draft` publishes it. `/projects/` itself stays `noindex` until one project is published.
- **Service pages** are thin wrappers around `src/layouts/ServicePage.astro`. Only state what the owner has confirmed; leave an offering's `detail` out rather than inventing one. Sections without content (projects, reviews) drop out on their own.
- The quote form sends a hidden `page` field and preselects the service, so each lead says where it came from.

## Islands

Only interactive parts are React islands. Everything else is `.astro`. An island:
- is a `.tsx` file used from an `.astro` file with a `client:*` directive (`client:visible` below the fold, `client:idle` for chrome like the header and action bar; avoid `client:load`, whose early JavaScript delays the mobile LCP).
- is rendered to HTML at build time too, so it must not touch `window`, `document` or `localStorage` during render. Read browser state in effects, or through `useSyncExternalStore` with a server snapshot (see `signup-form.tsx`).
- is hydrated on its own. If it uses `motion`, wrap it in `<MotionConfig reducedMotion="user">`.
- gets strings and arrays as props, not as children: Astro passes children to islands as rendered HTML.
- links to home-page sections with `section('contact')` from `src/lib/links.ts`, so the link also works from other pages and in PR previews.

## Scroll Animation Pattern

Most sections reveal on scroll (the hero, badges and footer do not). Put `data-reveal` on the observed element and `reveal` on whatever should animate. The script in `Base.astro` adds `visible` once the element is in view:

```astro
<div data-reveal="0.08" class="grid ...">   <!-- threshold; default 0.12 -->
  <div class="reveal delay-1">...</div>
</div>
```

`data-reveal` and `reveal` can sit on the same element. For staggered children, apply `delay-1` through `delay-6` alongside `reveal`. Do not nest `data-reveal` elements. Without JavaScript, a `<noscript>` style shows every `.reveal`.

## Styling Conventions

- **Tailwind only** — no `style={{ color: ... }}` or `style={{ background: ... }}` anywhere. All colors come from token classes.
- **Inline `style` only for layout values** — `fontSize: 'clamp(...)'`, `paddingTop`, etc. Never for colors.
- **No `onMouseEnter`/`onMouseLeave` for color changes** — use Tailwind `hover:` variants instead.
- `font-heading` maps to Libre Baskerville (400 and 700 only; `font-black` renders as 700). Body text, labels and buttons use Libre Franklin.
- Section heading: an `<h2 className="font-heading font-bold ...">` sized with `clamp(2.2rem, 4vw, 3.2rem)`. No eyebrow label above it.
- Section padding: `py-24 lg:py-28` for the main sections.
- Max content width: `max-w-[1260px] mx-auto px-8 lg:px-12`.
- Gap-px grid pattern: set `gap-px bg-surface` on the grid, `bg-bg` on each cell — the surface color bleeds through as hairline dividers.

## Button Patterns

In-page navigation uses real links (`<a href="#contact">`), not buttons with `scrollIntoView`; smooth scrolling comes from CSS. Use `<button>` only for actions.

```tsx
// Primary CTA
className="rounded-2xl bg-deep text-bg hover:bg-accent-ink transition-colors duration-200"

// Outline underline link
className="border-b border-text text-text hover:text-accent-ink hover:border-accent-ink transition-colors duration-200"

// Nav link
className="text-text/70 hover:text-text transition-colors"
```

## Performance and accessibility

These decisions are easy to undo by accident. Keep them when editing nearby code.

- **The headline and the hero image are the LCP candidates** (the headline on phones). Both must render immediately: no entrance animation (an element that starts at opacity 0 or blurred is timed late by Chrome), no island, no `loading="lazy"`. The hero image keeps `fetchpriority="high"`.
- **Hero `srcset`/`sizes` must match its preload.** Both `Hero.astro` and the `<link rel="preload" as="image">` in `index.astro` read `HERO` from `src/lib/hero.ts`. Keep it that way, or the browser downloads the hero twice. The three hero files are hand-encoded and served as they are, not through `<Image>`.
- **The headline video must not compete with the first paint.** Its poster is preloaded and shown first; the video itself is only fetched after the page has loaded, and not at all under reduced motion.
- **The headline paints with the HTML.** `VideoText.astro` builds its SVG mask at build time and embeds a copy of the heading font (Libre Baskerville Bold) cut down to the headline's letters (via `subset-font`, a few KB), so no JavaScript or font download stands between the HTML and the headline. Do not turn it back into an island or load the mask font at runtime: the headline is the mobile LCP element.
- **Below-the-fold photos use `<Image>` from `astro:assets`** with `widths` and a `sizes` that matches the layout, so each is downloaded at the size it is shown. `<Image>` sets `loading="lazy"` and the real `width`/`height`, so the photo reserves its space. `ServiceCard.astro` shows the pattern; an island gets the same from `getImage()` (see `Portfolio.astro`).
- **Reduced motion is respected in two places.** Every island that uses `motion/react` wraps itself in `<MotionConfig reducedMotion="user">`, and `global.css` has a `prefers-reduced-motion` block that disables smooth scrolling, the hero entrance and the `reveal` transition. Timers and autoplay are not covered by either: guard them with `useReducedMotion()`.
- **Nothing should animate endlessly without a way to pause it.** Anything that autoplays, loops or cycles must stop under reduced motion and either pause on hover and focus or offer a control.
- **Text contrast:** use `text-accent-ink`, not `text-accent`, for text; do not go below `text-text/65`.

## Images

Media lives in `src/assets/` and is imported from components, so it is fingerprinted into `dist/_astro/` and the paths work under the PR-preview base path. Photos rendered through `<Image>`/`getImage()` ship only as resized copies, never as the original file. Photos are `.webp`.

- `hero-800.webp`, `hero-1200.webp`, `hero-1500.webp` — the hero image at three widths (4:3), served through `srcSet`
- `drone_roof_540.mp4` — headline video (960×540)
- `drone_roof_poster.webp` — poster frame for the headline video
- `home.webp` — luxury home exterior
- `big_roof.webp` — aerial roofing shot
- `roof_birdseye.webp` — birdseye roof view
- `roofing_team.webp` — crew on site
- `backyard_deck1.webp` — backyard deck
- `IMG_4673.webp` — copper gutter installation
- `IMG_3919_edited.webp` — exterior finish work
- `IMG_4454.webp` — copper downspout close-up
- `alan.webp`, `dan.webp` — co-owner portraits
- `logos/` — brand logos for the Badges marquee (GAF, CertainTeed, Owens Corning, TAMKO, Malarkey, SOPREMA, MAPEI, Schluter, TileBar, Daltile, James Hardie, ZIP System, Sherwin-Williams, Benjamin Moore, Home Depot, Lowe's, ABC Supply, QXO) as single-color SVGs with `fill="currentColor"`, imported as Astro SVG components so they inline and take the text color. Paths are taken unchanged from each company's own vector logo (or Wikimedia Commons where the site has none), only recolored. Lettering knocked out of a solid block is painted `var(--color-bg)`. Daltile has no vector logo: `daltile.png` is its PNG turned into an alpha mask and drawn in the text color with CSS `mask`. Keep every logo one color
- `fonts/` — `LibreBaskerville-400.woff2`, `LibreBaskerville-700.woff2`, `LibreFranklin-Variable.woff2` (latin subsets from Fontsource)

Kept as originals and **not shipped** (nothing imports them, so they are not in `dist/`): `72959.webp` (uncropped portrait original of the hero image) and `drone_roof.mp4` (1280×720 original of the headline video). Do not import them.

## House tour frames

`/preview-3d/` plays a camera flight around a 1920s Tudor Revival house on a Highland Park street, rendered in Blender, one frame per scroll step. The pipeline lives in `scripts/tour/` (the Tudor house in `scripts/tour/tudor/`, whose README covers the parts and the photo look):

1. `python3 scripts/tour/fetch_assets.py` and `python3 scripts/tour/tudor/fetch_tudor_assets.py` download the Poly Haven textures, models and sky HDRIs (CC0, no attribution needed) into `.tour-assets/` (git-ignored).
2. `Blender -b --factory-startup --python scripts/tour/tudor/tour_scene.py -- --variant wide --still 0,108 --samples 16 --percent 50` builds the scene and test-renders frames; `--render --samples 24` renders all of them into `.tour-assets/render-tudor/` (Cycles, Metal GPU, resumable). Render both variants: `wide` (1600x900, landscape screens, about 90 s a frame on an M2) and `tall` (608x1080, portrait screens, about 50 s). The lens shift in VARIANTS keeps the house clear of the text panel. Peak memory is about 12 GB, so run one Blender at a time. On macOS below 13.3, Blender's bundled numpy fails to load. Run `pip install --target .tour-assets/pylib numpy==1.26.4` first; the scripts load that copy. `scripts/tour/build_scene.py` is the earlier placeholder house, kept for reference.
3. `scripts/tour/encode_frames.sh` writes `src/assets/tour/frames/wide/` and `tall/` WebP files. TourFrames picks a set by screen shape.

Inside the tour, any wheel turn, swipe or arrow key glides the page to the next chapter (`chapter-snap.ts`, from wheel, touch and key events, never scroll events) while the frames play the swoop. Past the last chapter the page scrolls normally; under reduced motion it scrolls normally throughout and the picture jumps between stops.

The tour puts text over the picture, against the "no text over photos" rule: the owner's choice for this page. The text sits on a solid `bg-bg` panel, never directly on the image.

The stops in `tour_scene.py` (STOPS) and the chapters in `src/lib/house-tour.ts` must stay the same length. Each swoop has its own frame count (SWOOP_FRAMES in `tour_scene.py`: 72 for the two that move the picture most, 36 for the rest, 253 frames in all), and `TOUR_STOP_FRAMES` in `house-tour.ts` must list the matching stop frames. If they disagree with the frame count, the page falls back to evenly spaced stops. The camera eases into and out of each stop within the frames (`stop_position`), so `TourFrames` maps scroll to frame through the inverse of the glide's ease (`glideProgress` in `chapter-snap.ts`) and plays frames at an even rate; change one ease and check the other.

## Deployment

GitHub Pages serves the `gh-pages` branch at `www.royalcrestgc.com`. Never commit to `gh-pages` by hand.

- **Production** (`deploy.yml`): every push to `main` runs lint and build, then publishes `dist/` to the root of `gh-pages`. Files that are no longer in the build are deleted; `pr-preview/` is excluded from that clean-up.
- **PR previews** (`pr-preview.yml`): each pull request is built with `VITE_BASE_URL=/pr-preview/pr-<number>/` and published to that directory on `gh-pages`, then removed when the PR closes.
- GitHub Pages reads the custom domain from `CNAME` at the root of `gh-pages`, and `.nojekyll` there stops it running Jekyll. `deploy.yml` writes both into `dist/` before every production deploy. Do not move them to `public/`: they would be copied into every PR preview, and the preview action does not delete them when a preview is removed.
- The site is served from a sub-path in previews, so reference assets by import and pages with `page()`/`section()` from `src/lib/links.ts`, never by a hard-coded `/...` path.
- Pages build to `<name>/index.html` (`trailingSlash: 'always'`), which GitHub Pages serves at `/<name>/`. Unknown URLs get `404.html` with a real 404 status. Do not add a catch-all redirect to the home page.

## Brand

- **Company**: Royal Crest General Contracting (legal name Royal Crest General Contracting LLC)
- **Location**: Dallas, TX. A service-area business with no public street address; areas in priority order are in `business.ts`
- **Phone**: (469) 809-5900 (office line)
- **Email**: inquiries@royalcrestgc.com
- **Theme**: Light minimalist — off-white base, sage green accent (#899878), Libre Baskerville and Libre Franklin, rounded corners
