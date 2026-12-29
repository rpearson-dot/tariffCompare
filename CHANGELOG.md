# Changelog

## [Unreleased]

## [0.2.3] - 2026-12-29

### Changed
- The screenshot reader uses Claude Sonnet 5.6 by default. It no longer forces the model to use its tool, which newer models refuse, but asks for it, and an answer without it is reported as nothing found. A container whose **Reader model** field names an older model keeps that one.
- Every Python library is at its newest version (11 updated).

### Fixed
- The Unraid steps no longer point to **Make a token** before the container exists. The API page describes comparing with inline tariffs and reading a bill.

## [0.2.2] - 2026-12-28

### Added
- **Make a token** (next to the Token box, and on Settings): a new random token, made in the browser and never sent, with Copy, and where to put it (the container's Access token, and World Assistant's tariffcompare_token).

## [0.2.1] - 2026-12-28

### Fixed
- Comparisons no longer list export tariffs (Outgoing, Export, Smart Export Guarantee: they pay for electricity sent out) or free tariffs (no unit rate or standing charge, such as Zero Bills or Power Pack, which come with a home or equipment from the supplier). Both are shown among those skipped, with why. Octopus's export products are no longer imported.

## [0.2.0] - 2026-12-28

### Added
- **From your bill** on the Compare page (`POST /api/v1/bill`): give the bill's PDF, or paste the text of its comparison QR codes. The codes, which every supplier must print, give the yearly use for each fuel, the supplier and, from the meter number, the region; the bill's "About your tariff" boxes give the tariff, payment method, unit rate (or day and night rates), standing charge and exit fee. Yearly use, region, payment and Economy 7 are filled in, and Compare counts the bill's tariffs as what you are on now. Read without the model, and nothing from the bill is kept: its tariffs are compared against but never saved, as the bill may be another house's (`current_tariffs` in `POST /api/v1/compare`).

## [0.1.5] - 2026-12-12

### Security
- **A security scan of the running app in CI**: OWASP ZAP's baseline scan (spider and passive rules, no attacks) against the page and the API, signed in. A High alert, or a scan that reached almost nothing, fails the build; the rest are listed in the job summary and the report is kept.

## [0.1.4] - 2026-12-12

### Changed
- **Faster, safer releases, as in World Assistant.** `scripts/bump-version.sh X.Y.Z` sets the version in the pull request being released; the release gate counts that pull request's green checks when `main` has exactly its files, instead of waiting for CI to run again. CodeQL updated to its latest version, now the same for every CodeQL step.

## [0.1.3]

### Changed
- Release workflow and CodeQL/Scorecard actions updated to their latest versions (cosign-installer, sbom-action, docker/login-action, codeql-action, dependency-review-action). No change to the app.

## [0.1.2]

### Added
- A "Goat Compared" stamp on the comparison results.

## [0.1.1]

### Changed
- One region for the whole page. It was asked for separately on Compare, on the Tariffs filter and for the Octopus import; now setting it anywhere sets it everywhere, and it is remembered in the browser. Reading an Octopus account sets it too.

## [0.1.0]

First release.

- Compares electricity and gas tariffs on real use: a year of half-hourly readings from an Octopus account (the key is used once and never saved), or a yearly total typed in.
- Every supplier can have many options (fixed terms, variable, Economy 7, time of use); each is its own record, ranked one against another, singly and as electricity-plus-gas bundles.
- Imports every domestic Octopus product for a region. Reads other suppliers' tariffs from screenshots, PDFs or pasted text with a review screen before anything is saved.
- A JSON API and file export of the tariff data (docs/tariff-api.md) for World Assistant to read.
- Docker image for Unraid: non-root, signed, with SBOMs; updates through the Docker tab keep the data.
