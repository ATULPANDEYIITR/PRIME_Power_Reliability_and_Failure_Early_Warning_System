# PRIME delivery plan

## Definition of done

- [x] Preserve original repository state on a separate backup branch.
- [x] Inspect README, source, dependencies, tests, branches, history, issues, and pull requests.
- [x] Define project scope as power-asset reliability monitoring and failure early-warning screening.
- [x] Implement a bounded, explainable condition-risk engine.
- [x] Implement persistent asset, telemetry, and alert records.
- [x] Implement versioned API endpoints with validation, useful errors, and timestamp ordering.
- [x] Implement alert deduplication and resolution behaviour.
- [x] Implement responsive dashboard for overview, trends, assets, alerts, and telemetry ingestion.
- [x] Add unit and API tests for normal, boundary, validation, alert, and security cases.
- [x] Add setup, configuration, operations, architecture, scoring, and security documentation.
- [x] Add non-root Docker and Compose configuration with persistent storage and health checks.
- [x] Add GitHub Actions CI for supported Python versions, tests, JavaScript syntax, and container build.
- [x] Run available local tests (25 passing), compilation, JS syntax, YAML parsing, and HTTP smoke checks (95% branch coverage).
- [x] Review source for hard-coded credentials; no live credentials found.
- [x] Publish the complete application source to `main` using a non-force fast-forward update.
- [x] Remove temporary transfer files from the final source tree and retain the original backup branch.
- [ ] Confirm GitHub Actions passes for the final application commit.
- [ ] Run a Docker build (Docker is not installed in the local execution environment).
- [ ] Complete a browser visual/interaction run (sandbox Chromium is blocked by administrator policy).
- [ ] Verify fresh network clone/install in a separate environment.
- [ ] Create annotated backup and release tags (connected GitHub actions in this session do not expose tag-write operations).
- [ ] Deploy to an approved hosting environment (no provider credentials or pre-existing deployment target were available).

## Prioritised milestones

### P0 — Core correctness
1. Asset schema and SQLite persistence.
2. Transparent condition scoring, evidence factors, and severity bands.
3. Telemetry ingestion, ordering checks, and alert lifecycle.
4. Automated unit/API coverage.

### P1 — Operator experience
1. Responsive overview, asset fleet, alert centre, and telemetry workflow.
2. Risk trajectory and condition distribution visuals.
3. Keyboard-friendly row selection, accessible form labels, responsive layouts, and reduced-motion support.

### P2 — Operations and security
1. Optional Basic authentication, security headers, bounded inputs, and safe local bind defaults.
2. Docker/Compose with non-root execution, health checks, and persistent data.
3. CI for supported Python runtimes and container build.

### P3 — Delivery verification
1. Local tests and HTTP smoke checks.
2. Publish stable source commits to `main` without rewriting history.
3. Inspect Actions result and final repository state.
4. Complete release/deployment only where approved tools and credentials permit.

## Assumptions and safety boundary
- PRIME is an operational monitoring reference application, not a protection/control system.
- Initial scope uses four telemetry signals: temperature, vibration, voltage, and load.
- No live sensor feed, site threshold set, or labelled fault dataset was provided; seeded records are synthetic.
- SQLite is used for the single-instance reference deployment; high-ingest or multi-writer operation needs a managed database and load testing.
- No licence file or repository visibility setting is changed.
- The rule-based index is not a trained model, a calibrated failure probability, or an autonomous maintenance/switching instruction.
