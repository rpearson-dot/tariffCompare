# Changelog

## [Unreleased]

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
