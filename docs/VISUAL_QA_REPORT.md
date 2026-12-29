# Creative UI verification

## Before and after

Working artifacts remain private under .tmp. Baseline studio screenshots cover all ten local pages in .tmp/visuals/before0.jpg through before9.jpg. Reference captures are excluded from Git. The sample gallery uses only the six silent films rendered by tests/browser/render-demo.mjs. No personal footage or provider secrets are used.

|Pass|Landing|Dashboard|Editor|
|---|---|---|---|
|1|Reviewed initial desktop, phone and comparison. The caption was clipped by the comparison and controls were below the opening view.|Replaced the original six-counter wall with footage or a first-import action.|Replaced repeated independent players with a selected cut, browser preview and synchronized tracks.|
|2|Adjusted first-view height and slider layering. Reduced the width occupied by controls on phones.|Corrected stale fragment navigation and rearranged counters into a mobile grid. Checked search, collapsed sidebar and light theme.|Reduced empty-state copy, hid irrelevant draft controls, resized the monitor and tested source playback on mobile.|
|3|Caught a shader precision mismatch and a texture format mismatch. Corrected both, inspected rendered panels, forced context loss and verified restoration.|Fixed the authorization selector name, insufficient contrast and small-screen navigation focus. Checked the resource and activity drawers.|Exercised seek, step, guides, preview playback and cue history. Reviewed an edited example, light and dark views, and real library upload and analysis playback.|

The final production trace, screenshots and numeric measurements are under .tmp/site-8941597/.tmp/visual-dhG4p5. interaction.zip is a Playwright trace with snapshots and screenshots. See [performance](FRONTEND_PERFORMANCE.md). The desktop 3D test checks the integrated-graphics default fallback, deliberate activation and recovery. The editor UI test supplies one synthetic cut through browser interception to check split, merge and history. It does not submit that fixture for publication.

Ran axe-core 4.10.3 on the public entry, local dashboard in both themes and empty Shorts Studio. Initial dashboard failures were an unnamed selector and 3.76:1 contrast. The repeat had no detected violations on those views with the WCAG A/AA rule tags enabled. Automated checks do not certify accessibility. Further work includes screen readers, small touch targets, populated state audits, a wider browser matrix, complex editing, and sustained performance on low-power devices.

## Reproduce

Use the local Python and ffprobe environment in [deployment](DEPLOYMENT_REQUIREMENTS.md). Install tests/browser and frontend dependencies with npm ci in a new checkout. Build both frontends. Set CLIPPER_TEST_PYTHON to the absolute Python path. Run `node tests/browser/smoke.mjs` and `node tests/browser/visual.mjs`. For the required GPU test set CLIPPER_EXPECT_WEBGL=1. The browser scripts start new sandbox processes. The hosted browser test uses a disposable PostgreSQL cluster, local TLS and isolated identity fixtures.

Hosted desktop, mobile and batch screenshots are under .tmp/visuals as accounts.png, mobile.png and batch.png. The last browser run checked a three-account batch on a 390px light-theme workspace, the default desktop theme and role changes. The account and grant data were created solely by test fixtures.

## 2026-12-29 · Visual redesign V2 and integrated source timeline

Pass one showed a blank interval beneath the hero and inconsistent first-frame presentation. Pass two verified theme contrast and resolved the scroll gap, then exposed mobile property controls obscuring the caption. Pass three verified the inline phone inspector and decoded waveform, grouped rules, independent calendar lanes, and a desktop worker export. Both phone and desktop emulation traversed all 11 prior widths without document overflow. Additional interactions covered reduced motion, Ctrl+K, Escape, WebGL loss and restoration, enabled and disabled previews, a changing simulation job and saved Hindi text.

## 2026-12-29 · V2 review verification for 7a3297e

Verified 69 viewport PNGs at 1920 × 1080 or 390 × 844, 22 full-page PNGs, 20 labeled comparisons against 634610c, 32 short H.264 recordings and two silent chaptered tours. The desktop film runs 189.37 seconds and mobile 174.77 seconds. Inspected recorded frames and the before/after studio pair. The offline gallery passed link checks for 148 distinct targets and both videos played and sought in Chrome. All 150 archive members passed CRC and byte comparison. No credentials, traces, production database or private footage are included.
