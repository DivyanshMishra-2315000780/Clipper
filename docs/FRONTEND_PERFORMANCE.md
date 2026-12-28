# Frontend performance evidence

Measured on the Windows development machine with local Chrome, Intel Iris Xe, production Vite bundles and a loopback FastAPI sandbox. No network throttling or CPU slowdown. These numbers describe a single local run. No field performance claims.

|Signal|Observation|
|---|---|
|Landing largest contentful paint|672 ms|
|Landing cumulative layout shift|0.00212|
|Dashboard largest contentful paint|468 ms|
|Dashboard layout shift|0 observed|
|Initial animation frame callbacks|60.33/s over about 1.5s, default fallback on integrated graphics|
|Interaction event sample|16 to 40 ms for reported events in the dashboard document, including the editor. No field INP measurement|
|WebGL|Manually enabled, verified split frames and context restoration. No sustained GPU benchmark|
|Production bundles|Entry JS 46.79 kB gzip. Shorts Studio 6.91 kB gzip, tenant JS 85.02 kB gzip. Marketing assets are excluded from the tenant build.|

[Measured sample](verification/creative-local.json) includes the resize checks. No horizontal document overflow at 320, 375, 390, 430, 768, 1024, 1280, 1366, 1440, 1920 or 2560 pixels on landing, dashboard or the local source-preview editor. The editor shares a navigation entry with the dashboard. Its paint value is not an independent editor load. Console and page errors were empty. Warm loopback runs and concurrent tests can vary.

The public and studio modules are dynamic imports. Local screens are lazy-loaded, and the hosted app has a dedicated entry. Native scroll, media suspension, conditional WebGL, one hovered gallery decoder and poster images limit background work. Chart and job lists are bounded in the hosted product. Further tests are needed for long-session memory, network-constrained loads, high-cardinality libraries, list virtualization, cold mobile browsers and production field vitals.

Adding the independent batch planner increased the final tenant JS bundle to 86.04 kB gzip and CSS to 4.05 kB gzip. The public and editor entry points were unchanged by that addition.
