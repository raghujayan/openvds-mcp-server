/**
 * GeoAgent end-to-end demo driver.
 *
 * Runs the six-turn VERITY/OSDU demo against the live UI, records a video of
 * the whole session, saves the exported PDF to `tools/downloads/` with an
 * auto-incremented number, and emits a paired SRT (same basename as the
 * video) with the per-turn / per-section narration captions. The script
 * prints an ffmpeg command at the end that burns the SRT into the video at
 * projector size (28 pt bottom-centred with black-box background).
 *
 * Prerequisites:
 *   - Stack running at BASE_URL (./start-all.sh on another terminal)
 *   - `npm install` inside `tools/` (done)
 *   - `npx playwright install chromium` (done)
 *
 * Run:
 *   cd tools && npm run demo                        # default 15 s startup delay
 *   cd tools && npm run demo -- --delay=30          # 30 s delay (OBS setup)
 *   cd tools && DEMO_DELAY=0 npm run demo           # no delay, fire immediately
 *   cd tools && npm run demo -- --skip-tour         # skip the opening UI tour
 *   cd tools && DEMO_SKIP_TOUR=1 npm run demo       # (env equivalent)
 *   cd tools && npm run demo -- --no-kiosk          # keep browser chrome visible
 *   cd tools && DEMO_NO_KIOSK=1 npm run demo        # (env equivalent)
 *
 * Panel script (matches the slide plan):
 *   Turn 1  — chat only
 *   Turn 2  — chat only
 *   Turn 3  — open VERITY panel, stay on VERITY tab
 *   Turn 4  — VERITY tab
 *   Turn 5  — switch to AWS EDI tab (OSDU lineage) before sending
 *   Turn 6  — PDF export with the AWS EDI tab still visible
 */

import { chromium } from 'playwright';
import { PDFDocument } from 'pdf-lib';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DOWNLOADS = path.join(__dirname, 'downloads');
const VIDEOS    = path.join(__dirname, 'videos');
const BASE_URL  = 'https://bluware-geoagent.dev';

// Startup delay (seconds) after Chromium is visible and navigated — gives
// you time to set up an OBS Window Capture before the demo begins.
// Override with `--delay=N`, `DEMO_DELAY=N`, or defaults to 15.
const STARTUP_DELAY_S = (() => {
  const argMatch = process.argv.find((a) => a.startsWith('--delay='));
  if (argMatch) {
    const n = parseInt(argMatch.split('=')[1], 10);
    if (Number.isFinite(n) && n >= 0) return n;
  }
  const envVal = parseInt(process.env.DEMO_DELAY ?? '', 10);
  if (Number.isFinite(envVal) && envVal >= 0) return envVal;
  return 15;
})();

// Upper-bound per turn — tool chains + Claude streaming can take a while.
const TURN_TIMEOUT_MS = 5 * 60 * 1000;

// Dwell times for the video's benefit. Tune if pacing feels off.
// User requested a consistent 3 s pause after every turn or step, so every
// "between action" wait resolves to STEP_DWELL_MS unless otherwise noted.
const STEP_DWELL_MS         = 3_000;   // universal "pause 3 s before next step"
const POST_STREAM_DWELL_MS  = STEP_DWELL_MS;
const PANEL_OPEN_DWELL_MS   = STEP_DWELL_MS;
const TAB_SWITCH_DWELL_MS   = STEP_DWELL_MS;
const PDF_PAGE_DWELL_MS     = STEP_DWELL_MS;
const PDF_MAX_PAGES         = 12;      // upper bound when scrolling the PDF

fs.mkdirSync(DOWNLOADS, { recursive: true });
fs.mkdirSync(VIDEOS,    { recursive: true });

// --------------------------------------------------------------------------
// Turn script — prompts verbatim from docs/DEMO-SCRIPT-2026-04-15.md
// --------------------------------------------------------------------------

const TURNS = [
  {
    n: 1,
    label: 'Well Discovery',
    headline: 'Turn 1 — Well Discovery',
    subtitle: [
      'LLM → AWS EDI Well DDMS.',
      'Lists wells. Pulls F-11 B header + formation tops.',
      'Pure discovery. Evidence Engine idle.',
    ],
    openVerity: false,
    switchToOsdu: false,
    prompt:
      'List the available wells. Then show me details and formation tops ' +
      'for well 15/9-F-11 B',
  },
  {
    n: 2,
    label: 'Seismic at Well',
    headline: 'Turn 2 — Seismic at Well Location',
    subtitle: [
      'Agent derives the inline from the well coordinates.',
      'No line number typed. No API mental model required.',
      'Extract + render. Still no Evidence claims.',
    ],
    openVerity: false,
    switchToOsdu: false,
    prompt:
      'Extract an inline image at the well location from the ' +
      'VolveCompressedWithCRS survey. Show the formation tops on the section',
  },
  {
    n: 3,
    label: 'VERITY Activates (SNR)',
    headline: 'Turn 3 — Evidence Engine Activates',
    subtitle: [
      'extract_window + compute_snr fire.',
      'Evidence functions map SNR dB, dynamic range, null-ratio → support / doubt / ignorance.',
      'DAG populates. Evidence Score: 0% → ~55%.',
    ],
    openVerity: true,
    switchToOsdu: false,
    prompt:
      'Now I need quantitative seismic analysis around the Hugin interval. ' +
      'Call extract_window on survey sd://opendes/anothersandbox/VolveCompressedWithCRS ' +
      'with inline_range [10145, 10155], crossline_range [2270, 2280], ' +
      'sample_range [625, 675]. Also call compute_snr with ' +
      'signal_inline_range [10145, 10155], signal_crossline_range [2270, 2280], ' +
      'signal_sample_range [625, 675], noise_sample_range [25, 75]',
  },
  {
    n: 4,
    label: 'Well-Seismic Tie',
    headline: 'Turn 4 — Cross-Group Evidence Fusion',
    subtitle: [
      'F-11 B has no sonic. Agent reasons across wells.',
      'Pulls DT + RHOB from sidetrack F-11 T2. Runs compute_well_tie.',
      'Independent Evidence group. Score: ~55% → ~70%.',
    ],
    openVerity: true,
    switchToOsdu: false,
    prompt:
      "F-11 B doesn't have sonic logs. Get the DT and RHOB logs from the " +
      'nearby sidetrack 15/9-F-11 T2 and perform a well-seismic tie through ' +
      'the Hugin interval.',
  },
  {
    n: 5,
    label: 'Formation Top Confirmation',
    headline: 'Turn 5 — Formation Top Confirmation',
    subtitle: [
      'Multi-curve gradient analysis: GR, RHOB, DT.',
      'Picks earn Evidence only when curves agree.',
      'OSDU Activity lineage — live in the AWS EDI tab.',
    ],
    openVerity: true,
    switchToOsdu: true,
    prompt:
      'Confirm the formation tops for 15/9-F-11 B against the GR, RHOB, ' +
      'and DT log curves from F-11 T2.',
  },
];

// --------------------------------------------------------------------------
// Helpers
// --------------------------------------------------------------------------

function nextDownloadPath() {
  const existing = fs.readdirSync(DOWNLOADS)
    .map((f) => f.match(/^demo-(\d+)\.pdf$/))
    .filter(Boolean)
    .map((m) => parseInt(m[1], 10));
  const n = existing.length ? Math.max(...existing) + 1 : 1;
  return path.join(DOWNLOADS, `demo-${String(n).padStart(3, '0')}.pdf`);
}

async function waitForChatReady(page) {
  // Textarea is disabled while streaming; becomes enabled again when done.
  await page.waitForFunction(
    () => {
      const t = document.querySelector('textarea');
      return !!(t && !t.disabled);
    },
    null,
    { timeout: TURN_TIMEOUT_MS },
  );
}

async function ensurePanelsForTurn(page, turn, state) {
  if (turn.openVerity && !state.verityOpen) {
    console.log('  → opening VERITY panel');
    // dispatchEvent('click') fires a synthetic event on the button element
    // directly, bypassing the 3D canvas overlay that Turn 2's
    // extract_inline_image leaves on top of the toolbar. React's onClick
    // handler runs, which internally closes the 3D panel and opens VERITY.
    const verityBtn = page.locator('button[title^="VERITY Lineage"]').first();
    await verityBtn.dispatchEvent('click');
    state.verityOpen = true;

    // Confirm the panel actually mounted — wait up to 5 s for either the
    // data-lineage-panel attribute or the "VERITY Lineage" header text.
    // If it never shows, retry once with a normal click + force.
    try {
      await page.waitForFunction(
        () =>
          !!document.querySelector('[data-lineage-panel]') ||
          !!Array.from(document.querySelectorAll('h2, h3, div'))
            .find((el) => /^VERITY Lineage/.test(el.textContent || '')),
        null,
        { timeout: 5_000 },
      );
    } catch {
      console.warn('    ! panel didn’t mount after dispatchEvent; retrying');
      await verityBtn.click({ force: true }).catch(() => {});
      await page.waitForTimeout(1_000);
    }
    await page.waitForTimeout(PANEL_OPEN_DWELL_MS);
  }

  if (turn.switchToOsdu && !state.osduActive) {
    console.log('  → switching to AWS EDI tab');
    // Selectors in order of preference. The later ones DROP the
    // [data-lineage-panel] scope so they work on old bundles that predate
    // the data attribute — they look for the AWS EDI logo anywhere and
    // click its enclosing button. Uses dispatchEvent('click') so React's
    // handler fires even when something is painted on top.
    const candidates = [
      '[data-testid="lineage-tab-osdu"]',
      '[aria-label="AWS EDI tab"]',
      'button:has(img[alt="AWS EDI"])',     // any button containing the logo
      'img[alt="AWS EDI"]',                  // click the logo directly
    ];
    let clicked = false;
    for (const sel of candidates) {
      const loc = page.locator(sel).first();
      if (await loc.count().catch(() => 0)) {
        try {
          await loc.dispatchEvent('click');
          clicked = true;
          console.log(`    (selector: ${sel})`);
          break;
        } catch {
          // try next
        }
      }
    }
    if (!clicked) {
      throw new Error(
        'Could not locate the AWS EDI tab. Rebuild the frontend ' +
        '(./start-all.sh --rebuild) so the served bundle includes the ' +
        'data-testid / aria-label attributes.'
      );
    }
    state.osduActive = true;
    await page.waitForTimeout(TAB_SWITCH_DWELL_MS);
  }
}

async function sendPrompt(page, text) {
  const input = page.getByPlaceholder(/Ask about your subsurface/);
  await input.waitFor({ state: 'visible' });
  await input.click();
  await input.fill(text);
  // Plain Enter submits (Shift+Enter is newline — matches handleKeyPress)
  await page.keyboard.press('Enter');
}

/**
 * After a response streams in, the viewer sees only the tail. Walk the chat
 * container upward in small increments with jittered delays so the motion
 * looks like a human reading back through the response, then smoothly return
 * to the bottom so the next prompt drops in naturally. Deterministic — the
 * container is targeted by data-testid.
 */
async function scrollThroughResponse(page) {
  const container = page.locator('[data-testid="chat-scroll"]');
  if (!(await container.count())) return;

  // ~14 small upward steps × 10% of viewport = ~1.4 screens of reveal.
  // Jittered 250–500 ms delay per step gives natural reading motion.
  const STEPS = 14;
  for (let i = 0; i < STEPS; i++) {
    await container.evaluate((el) => {
      el.scrollBy({ top: -Math.round(el.clientHeight * 0.10), behavior: 'smooth' });
    });
    await page.waitForTimeout(250 + Math.floor(Math.random() * 250));
  }
  // Dwell at the top of the reveal so the audience can read the beginning
  await page.waitForTimeout(1_500);
  // Smoothly return to bottom so the next prompt lands in view
  await container.evaluate((el) => {
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
  });
  await page.waitForTimeout(1_500);
}

/**
 * Widen the VERITY / OSDU lineage panel to ~85 % of the viewport and dim
 * the rest of the app for `durationMs` so the panel reads prominently on
 * camera / projector. Also bumps the panel's internal rendering with a
 * small `zoom` factor so the fonts read comfortably at the back of the
 * room. Reverts cleanly when the dwell expires.
 *
 * Works alongside the top-strip banner (which stays visible at z-index
 * 99998, above both panel and dim overlay).
 */
async function focusPanel(page, durationMs = 10_000) {
  // Prefer the data-lineage-panel attribute (recent builds) but fall back
  // to detecting the panel by its "VERITY Lineage" header text so a stale
  // bundle doesn't prevent the focus from firing.
  const hasDataAttr = await page
    .locator('[data-lineage-panel]')
    .count()
    .catch(() => 0);
  const hasHeaderText = await page
    .getByText(/^VERITY Lineage/)
    .count()
    .catch(() => 0);
  if (!hasDataAttr && !hasHeaderText) {
    console.warn('    ! focusPanel: no lineage panel in DOM; skipping');
    return;
  }
  console.log(`    → focus panel for ${Math.round(durationMs / 1000)} s`);

  // Apply focus CSS + dim overlay.
  await page.evaluate(() => {
    // Focus rule: widen the panel and scale its contents slightly.
    document.getElementById('__demo_focus_style__')?.remove();
    const style = document.createElement('style');
    style.id = '__demo_focus_style__';
    style.textContent = `
      [data-lineage-panel] {
        width: 85% !important;
        zoom: 1.08 !important;
        transition: width 400ms ease-out;
      }
    `;
    document.head.appendChild(style);

    // Dim overlay — covers the chat + toolbar area beneath the banner,
    // renders beneath the panel (panel is z-index 50, overlay z-index 40),
    // and beneath the banner (banner is z-index 99998).
    document.getElementById('__demo_focus_dim__')?.remove();
    const dim = document.createElement('div');
    dim.id = '__demo_focus_dim__';
    dim.style.cssText = `
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(0, 0, 0, 0.55);
      z-index: 40;
      pointer-events: none;
      opacity: 0;
      transition: opacity 400ms ease-out;
    `;
    document.body.appendChild(dim);
    // Trigger transition after the element is in the DOM.
    requestAnimationFrame(() => { dim.style.opacity = '1'; });
  });

  await page.waitForTimeout(durationMs);

  // Fade out and remove.
  await page.evaluate(() => {
    const dim = document.getElementById('__demo_focus_dim__');
    if (dim) dim.style.opacity = '0';
    const style = document.getElementById('__demo_focus_style__');
    if (style) style.remove();  // immediate — transition is on the panel rule itself
  });
  await page.waitForTimeout(500);  // allow dim fade-out
  await page.evaluate(() => {
    document.getElementById('__demo_focus_dim__')?.remove();
  });
  console.log('    ✓ focus released');
}

/**
 * Hide the conversation sidebar to give the chat + lineage panel more room.
 * Safe to call when already hidden (the button title tracks state and we
 * no-op if we don't find it in the expected state).
 */
async function hideSidebar(page) {
  const btn = page.locator('button[title="Hide sidebar"]').first();
  if (await btn.isVisible().catch(() => false)) {
    console.log('  → hiding sidebar for more real estate');
    await btn.click();
    await page.waitForTimeout(STEP_DWELL_MS);
  }
}

/**
 * Draw a cyan halo + label chip over the given Playwright locator.
 * Uses page.evaluate to inject pointer-events:none overlay divs that don't
 * interfere with clicks. Auto-clears any prior annotation first so only one
 * is visible at a time. Call clearAnnotations() when done.
 *
 * Pass `{ callout: true }` for a dramatic zoom-style emphasis — the halo
 * inflates 40 px on every side, gets a thicker border and brighter glow,
 * and the label chip scales up to 18 pt.
 */
async function annotate(page, locator, label, options = {}) {
  const box = await locator.boundingBox().catch(() => null);
  if (!box) {
    console.warn(`    ! annotate: no bounding box for "${label}"`);
    return;
  }
  const callout = !!options.callout;
  await page.evaluate(({ box, label, callout }) => {
    // Remove prior annotation (if any) so we never stack them.
    document.getElementById('__demo_halo__')?.remove();
    document.getElementById('__demo_label__')?.remove();

    const EXPAND       = callout ? 40 : 6;     // halo inflation on each side
    const BORDER_W     = callout ? 4  : 3;
    const GLOW_PX      = callout ? 44 : 24;
    const GLOW_ALPHA_0 = callout ? 0.70 : 0.50;
    const GLOW_ALPHA_1 = callout ? 0.95 : 0.90;
    const LABEL_SIZE   = callout ? 18 : 14;
    const LABEL_PAD    = callout ? '10px 18px' : '8px 14px';

    const halo = document.createElement('div');
    halo.id = '__demo_halo__';
    halo.style.cssText = `
      position: fixed;
      top: ${box.y - EXPAND}px;
      left: ${box.x - EXPAND}px;
      width: ${box.width + EXPAND * 2}px;
      height: ${box.height + EXPAND * 2}px;
      border: ${BORDER_W}px solid #58a6ff;
      border-radius: ${callout ? 16 : 10}px;
      box-shadow: 0 0 ${GLOW_PX}px rgba(88, 166, 255, ${GLOW_ALPHA_1});
      pointer-events: none;
      z-index: 99999;
      animation: demoHaloPulse${callout ? 'Big' : ''} 1.4s ease-in-out infinite alternate;
    `;
    document.body.appendChild(halo);

    if (label) {
      const chip = document.createElement('div');
      chip.id = '__demo_label__';
      chip.textContent = label;
      const labelY = box.y + box.height + EXPAND + 10;
      const placeAbove = labelY + 48 > window.innerHeight;
      chip.style.cssText = `
        position: fixed;
        ${placeAbove
          ? `top: ${Math.max(box.y - EXPAND - 48, 8)}px`
          : `top: ${labelY}px`};
        left: ${Math.max(8, Math.min(box.x - EXPAND, window.innerWidth - 460))}px;
        padding: ${LABEL_PAD};
        background: #58a6ff;
        color: #0b0e13;
        font-size: ${LABEL_SIZE}px;
        font-weight: 600;
        font-family: -apple-system, "SF Pro Display", system-ui, sans-serif;
        border-radius: ${callout ? 8 : 6}px;
        pointer-events: none;
        z-index: 99999;
        white-space: nowrap;
        box-shadow: 0 ${callout ? 6 : 3}px ${callout ? 20 : 12}px rgba(0, 0, 0, 0.55);
      `;
      document.body.appendChild(chip);
    }

    if (!document.getElementById('__demo_style__')) {
      const s = document.createElement('style');
      s.id = '__demo_style__';
      s.textContent = `
        @keyframes demoHaloPulse {
          0%   { box-shadow: 0 0 12px rgba(88, 166, 255, 0.50); }
          100% { box-shadow: 0 0 28px rgba(88, 166, 255, 0.90); }
        }
        @keyframes demoHaloPulseBig {
          0%   { box-shadow: 0 0 24px rgba(88, 166, 255, 0.70),
                             0 0 60px rgba(88, 166, 255, 0.35); }
          100% { box-shadow: 0 0 48px rgba(88, 166, 255, 0.95),
                             0 0 96px rgba(88, 166, 255, 0.55); }
        }
      `;
      document.head.appendChild(s);
    }
  }, { box, label, callout });
}

async function clearAnnotations(page) {
  await page.evaluate(() => {
    document.getElementById('__demo_halo__')?.remove();
    document.getElementById('__demo_label__')?.remove();
  }).catch(() => {});
}

// --------------------------------------------------------------------------
// Caption recording — replaces the earlier in-page banner. Each turn,
// drill-down step, and PDF section logs a caption entry with a timestamp
// relative to recording start. At teardown we emit an SRT next to the
// video and print the ffmpeg command to burn it in at projector sizes.
// --------------------------------------------------------------------------

let recordingStartMs = 0;
const captions = [];   // { startMs, text }

function scheduleCaption(headline, subtitle = '') {
  const lines = Array.isArray(subtitle)
    ? subtitle.filter(Boolean)
    : (subtitle ? [subtitle] : []);
  const text = [headline, ...lines].filter(Boolean).join('\n');
  captions.push({
    startMs: Math.max(0, Date.now() - recordingStartMs),
    text,
  });
}

function msToSrtTime(ms) {
  const clamped = Math.max(0, Math.round(ms));
  const h   = Math.floor(clamped / 3_600_000);
  const m   = Math.floor((clamped % 3_600_000) / 60_000);
  const s   = Math.floor((clamped %    60_000) / 1000);
  const mms = clamped % 1000;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')},${String(mms).padStart(3, '0')}`;
}

function writeSrt(entries, finalMs, filepath) {
  if (entries.length === 0) return;
  const out = [];
  for (let i = 0; i < entries.length; i++) {
    const c = entries[i];
    const nextStart = i + 1 < entries.length ? entries[i + 1].startMs : finalMs;
    // Give each caption at least 1 s; leave 100 ms gap before the next.
    const end = Math.max(c.startMs + 1000, nextStart - 100);
    out.push(
      `${i + 1}\n` +
      `${msToSrtTime(c.startMs)} --> ${msToSrtTime(end)}\n` +
      `${c.text}\n`,
    );
  }
  fs.writeFileSync(filepath, out.join('\n'));
}

// --------------------------------------------------------------------------
// Top banner — full-width strip above the app. Title on line 1 (big), all
// subtitle points joined with " · " into a single line below (also big).
// Body becomes a flex column so the banner is a flex sibling of #root, not
// a fixed overlay — no padding / margin fights with React's inline styles.
// MutationObserver re-injects if the PDF viewer / any React re-render
// wipes the banner node.
// --------------------------------------------------------------------------

// Two-row banner height. Row 1 (title + first 2 subtitle points) may wrap to
// an additional visual line when the joined subtitle is long — we budget for
// up to 2 visual lines in Row 1 plus 1 line in Row 2 plus vertical padding.
// Title 24px × 1.2 = 28.8, subtitle 22px × 1.2 = 26.4, padding 14+14 = 28,
// gap 4. Worst case ≈ 28 + 26.4×2 + 4 + 26.4 ≈ 111 → round up to 130.
const DEMO_BANNER_HEIGHT = 130;

async function showBanner(page, headline, subtitle = '') {
  const lines = Array.isArray(subtitle)
    ? subtitle.filter(Boolean)
    : (subtitle ? [subtitle] : []);
  // First two points share the title row; the rest drop to a second row.
  const subtitleRow1 = lines.slice(0, 2).join('  ·  ');
  const subtitleRow2 = lines.slice(2).join('  ·  ');

  await page.evaluate(({ headline, subtitleRow1, subtitleRow2, H }) => {
    if (window.__demo_banner_observer__) {
      window.__demo_banner_observer__.disconnect();
      window.__demo_banner_observer__ = null;
    }
    window.__demo_banner_cfg__ = { headline, subtitleRow1, subtitleRow2, H };

    const applyOffsetOnce = () => {
      document.getElementById('__demo_banner_offset__')?.remove();
      const style = document.createElement('style');
      style.id = '__demo_banner_offset__';
      // <body> becomes a flex column so the banner and #root stack as
      // siblings. The banner takes a fixed H px; #root takes the remainder.
      // Panels (VERITY/OSDU/PDF) are position:fixed — they need an explicit
      // top/margin offset.
      style.textContent = `
        html, body {
          height: 100% !important;
          overflow: hidden !important;
        }
        body {
          display: flex !important;
          flex-direction: column !important;
          padding: 0 !important;
          margin: 0 !important;
        }
        #__demo_banner__ {
          flex: 0 0 ${H}px !important;
          width: 100% !important;
        }
        #root {
          flex: 1 1 auto !important;
          height: auto !important;
          min-height: 0 !important;
          max-height: calc(100vh - ${H}px) !important;
        }
        [data-lineage-panel] {
          top: ${H}px !important;
          height: calc(100vh - ${H}px) !important;
        }
        pdf-viewer,
        embed[type="application/pdf"] {
          margin-top: ${H}px !important;
          max-height: calc(100vh - ${H}px) !important;
        }
      `;
      document.head.appendChild(style);
    };

    const inject = () => {
      const cfg = window.__demo_banner_cfg__;
      if (!cfg) return;
      document.getElementById('__demo_banner__')?.remove();

      const bar = document.createElement('div');
      bar.id = '__demo_banner__';
      bar.style.cssText = `
        box-sizing: border-box;
        padding: 14px 28px;
        background: rgba(11, 14, 19, 0.94);
        border-bottom: 2px solid #58a6ff;
        z-index: 99998;
        pointer-events: none;
        font-family: -apple-system, "SF Pro Display", system-ui, sans-serif;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.45);
        display: flex;
        flex-direction: column;
        justify-content: center;
        gap: 4px;
      `;

      // Row 1: bold headline + separator + first 2 subtitle points.
      // Subtitle is allowed to wrap to a 2nd visual line if too long; wrapped
      // lines indent to the subtitle's left edge (start of the first
      // subtitle char), NOT the title's edge, because flex-baseline keeps
      // the subtitle span's box starting after the separator.
      const row1 = document.createElement('div');
      row1.style.cssText = `
        display: flex;
        align-items: baseline;
        gap: 14px;
        width: 100%;
      `;

      const h = document.createElement('span');
      h.textContent = cfg.headline;
      h.style.cssText = `
        font-size: 24px;
        font-weight: 700;
        color: #ffffff;
        letter-spacing: 0.3px;
        line-height: 1.2;
        white-space: nowrap;
        flex: 0 0 auto;
      `;
      row1.appendChild(h);

      if (cfg.subtitleRow1) {
        const sep = document.createElement('span');
        sep.textContent = '·';
        sep.style.cssText = `
          font-size: 22px;
          color: #58a6ff;
          flex: 0 0 auto;
        `;
        row1.appendChild(sep);

        const s1 = document.createElement('span');
        s1.textContent = cfg.subtitleRow1;
        s1.style.cssText = `
          font-size: 22px;
          font-weight: 400;
          color: #b1bac4;
          letter-spacing: 0.2px;
          line-height: 1.2;
          white-space: normal;
          overflow-wrap: break-word;
          min-width: 0;
          flex: 1 1 auto;
        `;
        row1.appendChild(s1);
      }
      bar.appendChild(row1);

      // Row 2: remaining subtitle points (third onward).
      // Aligns with Row 1's subtitle start — use invisible copies of the
      // title + separator so the flex layout reserves the same x-offset
      // as Row 1, and the actual Row 2 text starts exactly below "LLM →…"
      // (or wherever Row 1's subtitle begins).
      if (cfg.subtitleRow2) {
        const row2 = document.createElement('div');
        row2.style.cssText = `
          display: flex;
          align-items: baseline;
          gap: 14px;
          width: 100%;
        `;

        // Invisible title copy — reserves the same horizontal space as the
        // real title on Row 1 so Row 2 subtitle aligns with Row 1 subtitle.
        const hShadow = document.createElement('span');
        hShadow.textContent = cfg.headline;
        hShadow.setAttribute('aria-hidden', 'true');
        hShadow.style.cssText = `
          font-size: 24px;
          font-weight: 700;
          letter-spacing: 0.3px;
          line-height: 1.2;
          white-space: nowrap;
          visibility: hidden;
          flex: 0 0 auto;
        `;
        row2.appendChild(hShadow);

        // Invisible separator copy.
        const sepShadow = document.createElement('span');
        sepShadow.textContent = '·';
        sepShadow.setAttribute('aria-hidden', 'true');
        sepShadow.style.cssText = `
          font-size: 22px;
          visibility: hidden;
          flex: 0 0 auto;
        `;
        row2.appendChild(sepShadow);

        const s2 = document.createElement('span');
        s2.textContent = cfg.subtitleRow2;
        s2.style.cssText = `
          font-size: 22px;
          font-weight: 400;
          color: #b1bac4;
          letter-spacing: 0.2px;
          line-height: 1.2;
          white-space: normal;
          overflow-wrap: break-word;
          min-width: 0;
          flex: 1 1 auto;
        `;
        row2.appendChild(s2);
        bar.appendChild(row2);
      }

      // Prepend so <body>'s flex column puts it first (above #root).
      document.body.insertBefore(bar, document.body.firstChild);
    };

    applyOffsetOnce();
    inject();

    const obs = new MutationObserver(() => {
      if (!document.getElementById('__demo_banner__')) inject();
    });
    obs.observe(document.body, { childList: true });
    window.__demo_banner_observer__ = obs;
  }, { headline, subtitleRow1, subtitleRow2, H: DEMO_BANNER_HEIGHT });
}

async function clearBanner(page) {
  await page.evaluate(() => {
    if (window.__demo_banner_observer__) {
      window.__demo_banner_observer__.disconnect();
      window.__demo_banner_observer__ = null;
    }
    window.__demo_banner_cfg__ = null;
    document.getElementById('__demo_banner__')?.remove();
    document.getElementById('__demo_banner_offset__')?.remove();
  }).catch(() => {});
}

// Convenience wrapper — records the caption for the SRT AND updates the
// on-screen top banner. Call sites pass `page` as the first arg.
async function announceStep(page, headline, subtitle = '') {
  scheduleCaption(headline, subtitle);
  await showBanner(page, headline, subtitle);
}

/**
 * Opening UI tour — walk through each top-bar option left-to-right so the
 * presenter can describe what each surface does before the demo fires.
 * Each panel: open → dwell 3 s → close → short breather → next.
 *
 * Panel overlays occlude their own toggle buttons, so closing uses
 * `click({ force: true })` which bypasses Playwright's pointer-intercept
 * check and dispatches the click directly to the toggle button underneath.
 */
async function uiTour(page) {
  console.log('  → UI tour: top-bar options left to right');

  // Each tour entry controls its own open / close behaviour:
  //   openPanel: true  — click the button to open the panel, then close via
  //                      the close-selector below (or the same toggle).
  //   openPanel: false — annotate only, do NOT open (used for ScaleOut,
  //                      which the presenter wants to point at but not show).
  //   close: how to close — 'toggle' (click same button, force=true because
  //                         the panel overlay occludes it), or an explicit
  //                         Playwright selector for an in-panel close button.
  // Open-or-not per entry. Map / 3D / VERITY / Settings stay annotate-only
  // (the presenter describes them verbally); only Source Mode + Source
  // Profiles actually expand their dropdown so the audience sees the options.
  const steps = [
    { name: 'Map',       blurb: 'Global seismic data distribution',                          selector: 'button[title^="Survey Map"]',               openPanel: false, close: null },
    { name: '3D',        blurb: 'Extracted slices in 3D',                                    selector: 'button[title^="3D Visualization"]',         openPanel: false, close: null },
    { name: 'ScaleOut',  blurb: 'Cloud processing workflows',                                selector: 'button[title^="ScaleOut"]',                 openPanel: false, close: null },
    { name: 'VERITY',    blurb: 'Lineage DAG + Evidence Support',                            selector: 'button[title^="VERITY Lineage"]',           openPanel: false, close: null },
    { name: 'Source Mode',     blurb: 'Single-source mode — OSDU only for this demo',        selector: 'button[aria-label="Data source mode"]',     openPanel: true,  close: 'toggle' },
    { name: 'Source Profiles', blurb: 'Subsurface data sources — wells + seismic (multi-select)', selector: 'button[aria-label="Source profiles selector"]', openPanel: true, close: 'toggle' },
    { name: 'Settings',  blurb: 'Data platforms & scoring',                                  selector: 'button[title^="Settings"]',                 openPanel: false, close: null },
  ];

  for (const step of steps) {
    const btn = page.locator(step.selector).first();
    if (!(await btn.isVisible().catch(() => false))) {
      console.warn(`    ! ${step.name} button not visible; skipping`);
      continue;
    }

    if (!step.openPanel) {
      console.log(`    ${step.name} — annotate only`);
      await annotate(page, btn, `${step.name} — ${step.blurb}`);
      await page.waitForTimeout(3_000);
      await clearAnnotations(page);
      await page.waitForTimeout(1_000);
      continue;
    }

    console.log(`    ${step.name} — annotate + open`);
    await annotate(page, btn, `${step.name} — ${step.blurb}`);
    await page.waitForTimeout(1_500);
    await btn.click();
    await page.waitForTimeout(3_000);
    await clearAnnotations(page);

    console.log(`    ${step.name} — close`);
    if (step.close === 'toggle') {
      // Overlay occludes the toggle; force click dispatches directly.
      await btn.click({ force: true }).catch(() => {});
    } else if (typeof step.close === 'string') {
      const closer = page.locator(step.close).first();
      if (await closer.count()) {
        await closer.click().catch(async () => {
          // Fallback for modals — try Escape
          await page.keyboard.press('Escape').catch(() => {});
        });
      } else {
        console.warn(`    ! ${step.name} close selector not found; using Escape`);
        await page.keyboard.press('Escape').catch(() => {});
      }
    }
    await page.waitForTimeout(1_000);
  }

  console.log('  ✓ UI tour complete');
}

/**
 * Turn 5 drill-down — show auditability in the OSDU panel.
 *
 *   1. Click Query 3's Geological Interpretation node in the DAG.
 *   2. Scroll the lineage panel down to reveal the selected node's detail card.
 *   3. Click the "View in OSDU" link in the card → opens the JSON modal.
 *   4. Scroll the JSON inside the modal.
 *   5. Hold on the modal for 5 s.
 *   6. Close the modal.
 *
 * All steps are logged with ✓ markers so the run log shows where it got to
 * even if a step silently fails.
 */
async function demonstrateOsduDrillDown(page) {
  console.log('  → OSDU drill-down: Query 3 → Interpretation → Record JSON');

  // 1. Annotate + click the 3rd Geological Interpretation flow node.
  const interpNodes = page
    .locator('[data-lineage-panel] .react-flow__node')
    .filter({ hasText: 'Geological Interpretation' });
  const count = await interpNodes.count();
  if (count < 3) {
    console.warn(`  ! Only ${count} interpretation nodes found; skipping drill-down`);
    return;
  }
  const query3Interp = interpNodes.nth(2);
  // Callout = bigger halo + label — this is the "look here" moment.
  await annotate(page, query3Interp, 'Query 3 — Geological Interpretation', { callout: true });
  await page.waitForTimeout(2_500);
  await query3Interp.click();
  await clearAnnotations(page);
  console.log('    ✓ Clicked Query 3 Geological Interpretation');
  await page.waitForTimeout(STEP_DWELL_MS);

  // 2. Scroll the lineage panel's body to reveal the detail card.
  const panelScroll = page.locator('[data-testid="lineage-panel-scroll"]');
  if (await panelScroll.count()) {
    await panelScroll.evaluate((el) => {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    });
    console.log('    ✓ Scrolled panel to reveal detail card');
  }
  await page.waitForTimeout(STEP_DWELL_MS);

  // 3. Annotate + click "View in OSDU" to open the JSON modal.
  const viewLink = page
    .locator('[data-lineage-panel] button')
    .filter({ hasText: /View in OSDU/i })
    .first();
  if (!(await viewLink.count())) {
    console.warn('  ! "View in OSDU" link not found; skipping drill-down');
    return;
  }
  await annotate(page, viewLink, 'Open the full OSDU record');
  await page.waitForTimeout(2_000);
  await viewLink.click();
  await clearAnnotations(page);
  console.log('    ✓ Opened OSDU record JSON modal');
  await page.waitForTimeout(STEP_DWELL_MS);

  // 4. Annotate the modal frame, then scroll the JSON body.
  const modal = page.locator('[role="dialog"]').first();
  if (await modal.count()) {
    await annotate(page, modal, 'OSDU Activity record — full provenance');
  }
  const modalBody = page.locator('[data-testid="osdu-record-body"]').first();
  if (await modalBody.count()) {
    for (let i = 0; i < 2; i++) {
      await modalBody.evaluate((el) => {
        el.scrollBy({ top: Math.round(el.clientHeight * 0.5), behavior: 'smooth' });
      });
      await page.waitForTimeout(1_200);
    }
    console.log('    ✓ Scrolled JSON modal');
  }

  // 5. Hold on the modal for 5 s so the audience can read the record.
  await page.waitForTimeout(5_000);
  await clearAnnotations(page);

  // 6. Close the modal.
  const closeBtn = page
    .locator('[role="dialog"] [aria-label="Close record viewer"]')
    .first();
  if (await closeBtn.count()) {
    await closeBtn.click();
  } else {
    await page.keyboard.press('Escape').catch(() => {});
  }
  console.log('    ✓ Closed modal');
  await page.waitForTimeout(STEP_DWELL_MS);
}

/**
 * Close Chromium's PDF viewer thumbnail/outline side panel if it's open.
 *
 * The built-in viewer uses open shadow DOM, so Playwright's auto-piercing
 * selector can reach the toggle button. We try a handful of known
 * aria-labels / ids to stay resilient across Chromium versions.
 *
 * Best-effort — if the viewer changes its internals in a future Chromium,
 * the walkthrough still proceeds (the sidebar just stays visible).
 */
async function closePdfSidebar(page) {
  const candidates = [
    '#sidenavToggleButton',
    '[aria-label="Show thumbnails"]',
    '[aria-label="Hide thumbnails"]',
    '[aria-label*="thumbnail" i]',
    '[aria-label*="sidebar" i]',
    '[aria-label*="side panel" i]',
  ];
  for (const sel of candidates) {
    const btn = page.locator(sel).first();
    if (!(await btn.count().catch(() => 0))) continue;
    // If the toggle has aria-pressed=true the sidebar is currently open,
    // so a click closes it. If aria-pressed=false (or absent) on a version
    // that renders the sidebar anyway, clicking toggles it open. Check
    // state first and only click when we need to close.
    const pressed = await btn.getAttribute('aria-pressed').catch(() => null);
    const expanded = await btn.getAttribute('aria-expanded').catch(() => null);
    const sidebarIsOpen = pressed === 'true' || expanded === 'true';
    if (!sidebarIsOpen) {
      // Sidebar appears closed already — nothing to do.
      return;
    }
    try {
      await btn.click({ timeout: 2_000 });
      console.log('  ✓ Closed PDF thumbnail side panel');
      await page.waitForTimeout(600);
      return;
    } catch (e) {
      console.warn(`  ! PDF sidebar close failed on "${sel}": ${e?.message || e}`);
    }
  }
}

async function startFreshConversation(page) {
  const newBtn = page.locator('button[title="Start a new interpretation"]').first();
  // Wait a moment for the sidebar to hydrate
  await page.waitForTimeout(500);
  if (await newBtn.isVisible().catch(() => false)) {
    console.log('  → creating a fresh conversation');
    await newBtn.click();
    await page.waitForTimeout(1200);
  } else {
    console.log('  → new-conversation button not visible; proceeding with current state');
  }
}

// --------------------------------------------------------------------------
// Main
// --------------------------------------------------------------------------

(async () => {
  console.log(`Launching Chromium (headful) against ${BASE_URL}`);
  // --kiosk hides ALL Chromium chrome (tab bar, URL bar, window chrome) so
  // the page content — including our top banner — starts at y=0 of the
  // display. Skip with --no-kiosk or DEMO_NO_KIOSK=1 if you need the URL
  // bar visible (e.g., for an audience that expects to see the domain).
  const noKiosk =
    process.argv.includes('--no-kiosk') ||
    process.env.DEMO_NO_KIOSK === '1';

  const browser = await chromium.launch({
    headless: false,
    slowMo: 80,
    args: [
      '--start-maximized',
      ...(noKiosk ? [] : ['--kiosk']),
      '--disable-infobars',
      '--disable-blink-features=AutomationControlled',
      '--no-default-browser-check',
      '--no-first-run',
    ],
    ignoreDefaultArgs: ['--enable-automation'],
  });
  const context = await browser.newContext({
    viewport: null,
    // Keep the WebM as a backup; OBS is the deliverable. Set to null if
    // you want to skip it entirely and save disk.
    recordVideo: { dir: VIDEOS },
    ignoreHTTPSErrors: true,  // self-signed / local trust chain
    acceptDownloads: true,
  });
  const page = await context.newPage();

  // Anchor for caption timestamps. Set now (immediately after context is
  // created — which is when Playwright starts recording the WebM) so each
  // scheduleCaption() call records a timestamp relative to the video's t=0.
  recordingStartMs = Date.now();

  const state = { verityOpen: false, osduActive: false };
  let pdfPath;

  try {
    await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 60_000 });
    await page.waitForSelector('textarea', { timeout: 30_000 });

    // Setup delay — gives you time to configure OBS (add Window Capture,
    // adjust crops, arm recording) before the demo starts clicking things.
    if (STARTUP_DELAY_S > 0) {
      console.log(
        `\n→ Set up OBS now. Starting demo in ${STARTUP_DELAY_S} s ` +
        `(configure with --delay=N or DEMO_DELAY=N, default 15).`,
      );
      for (let left = STARTUP_DELAY_S; left > 0; left--) {
        // Print a countdown every 5 seconds (and for the final 3 s)
        if (left % 5 === 0 || left <= 3) {
          console.log(`  …${left} s`);
        }
        await page.waitForTimeout(1_000);
      }
      console.log('  ✓ Starting demo.\n');
    }

    await startFreshConversation(page);
    // Make sure the textarea is ready to type
    await waitForChatReady(page);

    // Walk the top-bar options so the presenter can narrate each surface
    // before any turn fires. Skip with --skip-tour or DEMO_SKIP_TOUR=1.
    const skipTour =
      process.argv.includes('--skip-tour') ||
      process.env.DEMO_SKIP_TOUR === '1';
    if (!skipTour) {
      await uiTour(page);
    }

    for (const turn of TURNS) {
      console.log(`\n=== Turn ${turn.n} — ${turn.label} ===`);

      // Record a caption for the SRT + update the corner badge on screen.
      await announceStep(page, turn.headline, turn.subtitle);

      // Adjust panels BEFORE sending so the viewer sees the relevant surface
      // when the response streams in.
      await ensurePanelsForTurn(page, turn, state);

      await sendPrompt(page, turn.prompt);
      await waitForChatReady(page);
      console.log(`  ✓ Turn ${turn.n} response complete`);

      // Let the audience read the response — scroll up through it, then
      // settle at the bottom.
      await scrollThroughResponse(page);

      // After the first turn's response is on screen, hide the sidebar so
      // the rest of the demo has more chat + panel real estate.
      if (turn.n === 1) {
        await hideSidebar(page);
      }

      // Turns 3 + 5: the VERITY panel (Turn 3) and OSDU lineage tab
      // (Turn 5) are the two moments the audience needs to actually read
      // the panel contents. Hold a focus/dim for 10 s right after the
      // response settles, then release before any further interaction.
      if (turn.n === 3 || turn.n === 5) {
        await focusPanel(page, 10_000);
      }

      // Turn 5: drill into an OSDU record from the DAG to show full
      // provenance — runs AFTER the focus has restored so the drill-down
      // interactions happen in the normal panel size.
      if (turn.n === 5) {
        await demonstrateOsduDrillDown(page);
      }

      // Hold the final frame so the audience (and video) can absorb it
      await page.waitForTimeout(POST_STREAM_DWELL_MS);
    }

    // ---- Close VERITY panel before export ----
    // The lineage panel is position:fixed over the right side of the screen
    // and occludes the header-bar VERITY toggle — a header-button click gets
    // intercepted. Click the panel's own X close button instead.
    if (state.verityOpen) {
      console.log('\n  → closing VERITY panel before export');
      const closeBtn = page.locator(
        '[data-lineage-panel] [aria-label="Close lineage panel"]',
      ).first();
      await closeBtn.click();
      state.verityOpen = false;
      state.osduActive = false;
      await page.waitForTimeout(STEP_DWELL_MS);
    }

    // ---- Turn 6: PDF export -----------------
    console.log('\n=== Turn 6 — Export PDF ===');
    await announceStep(page, 'Turn 6 — Report Export', [
      'Template-driven PDF assembly.',
      'No LLM re-interpretation during generation.',
      'Every claim chains back to a tool-backed Evidence node.',
    ]);

    const exportBtn = page.locator(
      'button[title="Export conversation as PDF report"]',
    );
    await exportBtn.click();
    await page.waitForTimeout(STEP_DWELL_MS);

    // ExportDialog has a button labelled "Export PDF" as its confirm action.
    const confirmBtn = page.locator('button:has-text("Export PDF")').last();

    pdfPath = nextDownloadPath();
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 120_000 }),
      confirmBtn.click(),
    ]);
    await download.saveAs(pdfPath);
    console.log(`  ✓ PDF saved: ${pdfPath}`);

    // Step pause before moving to PDF walkthrough
    await page.waitForTimeout(STEP_DWELL_MS);

    // ---- Turn 7: Walk through the generated PDF ----
    // Open the PDF in the same Chromium (built-in PDF viewer). Read the
    // exact page count from the file first so we never under-scroll, then
    // press End as a safety net to guarantee we land on the final page.
    console.log('\n=== Turn 7 — Walking through the PDF ===');

    let pageCount = PDF_MAX_PAGES;
    try {
      const bytes = fs.readFileSync(pdfPath);
      const pdf = await PDFDocument.load(bytes);
      pageCount = pdf.getPageCount();
      console.log(`  ✓ PDF has ${pageCount} page${pageCount === 1 ? '' : 's'}`);
    } catch (e) {
      console.warn(`  ! Could not read PDF page count (${e?.message || e}); ` +
        `falling back to ${PDF_MAX_PAGES} iterations`);
    }

    // Open the PDF at 125 % zoom — readable on a projector. At this zoom
    // each page is taller than the viewport, so two PageDown presses
    // traverse one page (top → bottom → next page's top). Iterations and
    // per-press dwell are tuned so each page effectively gets ~3 s on
    // screen with a natural intra-page scroll beat.
    // Use 'load' rather than 'domcontentloaded' so Chromium's PDF viewer has
    // finished its shadow-DOM init before we inject the banner. Otherwise the
    // viewer's post-init reflow can wipe anything we appended to body.
    await page.goto(
      `file://${pdfPath}#page=1&zoom=125&navpanes=0&pagemode=none`,
      { waitUntil: 'load' },
    );
    // Extra beat for the PDF plugin to settle.
    await page.waitForTimeout(1_000);
    // Record an intro caption for the walkthrough; the section loop below
    // schedules a new caption per section as it advances through the PDF.
    await announceStep(page, 'Auditable Report — provenance chain', [
      'Cover → Executive → Interpretation → Evidence Chain → OSDU Lineage → Provenance.',
      'Every claim earns its Evidence Score.',
    ]);
    await page.waitForTimeout(STEP_DWELL_MS);

    // Close the thumbnails/outline sidebar if it opened.
    await closePdfSidebar(page);

    // Focus the viewer so keyboard events land on it
    const vp = page.viewportSize() || { width: 1600, height: 1000 };
    await page.mouse.click(Math.floor(vp.width / 2), Math.floor(vp.height / 2));
    await page.keyboard.press('Home').catch(() => {});
    await page.waitForTimeout(1_000);

    // At 125 % zoom a page spans ~1.5 viewports → 2 PageDowns per page.
    const pressesPerPage = 2;
    const pressDwellMs   = 1_500;
    const iterations = pageCount * pressesPerPage + 2;
    console.log(`  → walking through ${pageCount} pages at 125% zoom`);

    // Section-specific banner updates so the audience knows what they're
    // reading. Distributed evenly across the iterations rather than anchored
    // to exact page numbers (PDF layout depends on content length).
    const PDF_SECTIONS = [
      {
        headline: 'Report · Cover + Executive Summary',
        subtitle: [
          'Title, session hash, overall Evidence Score.',
          'Evidence sources, conflict level, recommendations.',
        ],
      },
      {
        headline: 'Report · Interpretation Record',
        subtitle: [
          'Verbatim LLM answers — no re-interpretation.',
          'Seismic images embedded next to each claim.',
        ],
      },
      {
        headline: 'Report · Evidence Chain',
        subtitle: [
          'Lineage DAG. Every node has an Evidence Score.',
          'Support / doubt / ignorance per tool output.',
        ],
      },
      {
        headline: 'Report · OSDU Activity Lineage',
        subtitle: [
          'Every record synced to AWS EDI.',
          'Queryable by VERITY extension. Fully auditable.',
        ],
      },
      {
        headline: 'Report · Data Provenance',
        subtitle: [
          'LLM model. Session ID. Token usage.',
          'Forensic trail — peer-reviewable.',
        ],
      },
    ];
    const iterationsPerSection = Math.max(1, Math.floor(iterations / PDF_SECTIONS.length));

    for (let i = 0; i < iterations; i++) {
      // Record a caption when we cross into a new section.
      if (i % iterationsPerSection === 0) {
        const idx = Math.min(PDF_SECTIONS.length - 1,
                             Math.floor(i / iterationsPerSection));
        const sec = PDF_SECTIONS[idx];
        await announceStep(page, sec.headline, sec.subtitle);
      }
      await page.keyboard.press('PageDown');
      await page.waitForTimeout(pressDwellMs);
    }

    // Extra hold on the final page so the tail is the closing frame.
    await page.waitForTimeout(STEP_DWELL_MS);
  } catch (err) {
    console.error('\n✗ Demo run failed:', err?.message || err);
    // Capture a diagnostic screenshot
    const failPath = path.join(VIDEOS, `failure-${Date.now()}.png`);
    await page.screenshot({ path: failPath, fullPage: true }).catch(() => {});
    console.error(`Screenshot: ${failPath}`);
    process.exitCode = 1;
  } finally {
    // Capture the final timestamp BEFORE closing the context — this is the
    // end-of-video time the SRT should reference.
    const recordingEndMs = Math.max(1000, Date.now() - recordingStartMs);

    // Best-effort banner teardown (no-op if the page is already closing).
    await clearBanner(page).catch(() => {});

    // Closing the context finalises the WebM video
    await context.close();
    await browser.close();

    // Rename the auto-generated video to match the PDF number (or timestamp)
    let videoPath = null;
    try {
      const vids = fs.readdirSync(VIDEOS)
        .filter((f) => f.endsWith('.webm'))
        .map((f) => ({ f, t: fs.statSync(path.join(VIDEOS, f)).mtimeMs }))
        .sort((a, b) => b.t - a.t);
      if (vids.length) {
        const latest = vids[0].f;
        const base = pdfPath
          ? path.basename(pdfPath, '.pdf')
          : `demo-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}`;
        const dest = path.join(VIDEOS, `${base}.webm`);
        if (path.basename(latest) !== path.basename(dest)) {
          fs.renameSync(path.join(VIDEOS, latest), dest);
        }
        videoPath = dest;
        console.log(`Video saved: ${dest}`);
      }
    } catch (e) {
      console.warn('Video rename skipped:', e?.message || e);
    }

    // Write the SRT paired with the video and print the ffmpeg burn-in command.
    try {
      if (videoPath && captions.length > 0) {
        const srtPath = videoPath.replace(/\.webm$/, '.srt');
        writeSrt(captions, recordingEndMs, srtPath);
        console.log(`Captions saved: ${srtPath}  (${captions.length} entries)`);

        const outputPath = videoPath.replace(/\.webm$/, '-captioned.mp4');
        const style = `FontName=SF Pro,FontSize=28,PrimaryColour=&H00FFFFFF&,BackColour=&H80000000&,BorderStyle=3,Alignment=2,MarginV=50,Outline=1`;
        console.log('');
        console.log('To burn captions into the video at projector size (28 pt):');
        console.log('');
        console.log(
          `  ffmpeg -i "${videoPath}" \\\n` +
          `    -vf "subtitles='${srtPath}':force_style='${style}'" \\\n` +
          `    -c:v libx264 -crf 18 -preset medium \\\n` +
          `    "${outputPath}"`,
        );
        console.log('');
      } else if (captions.length === 0) {
        console.log('No captions recorded; skipping SRT write.');
      }
    } catch (e) {
      console.warn('SRT write skipped:', e?.message || e);
    }
  }
})();
