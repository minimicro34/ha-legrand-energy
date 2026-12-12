# Contributing to Legrand Energy

Thank you for your interest in contributing to **Legrand Energy**!

Contributions are welcome, whether they are bug fixes, new features, documentation improvements, or test enhancements.

---

## Development environment

Clone the repository and install the development dependencies:

```bash
git clone https://github.com/minimicro34/ha-legrand-energy.git
cd ha-legrand-energy

python -m pip install --upgrade pip
python -m pip install -r requirements_dev.txt
```

---

## Home Assistant compatibility

Use Python 3.14 and Node.js 24, matching CI. Development requirements use the
official `pytest-homeassistant` plugin. For a specific HA release, install
matching versions of Home Assistant and the plugin in an isolated environment.
The independent compatibility workflow runs daily according to the schedule defined in `.github/workflows/compatibility.yml`, manually and on applicable pull requests, testing Stable, Previous, Beta, fixed Minimum (Home Assistant 2026.11.0) and conditional Baseline when matching environments are available. Scheduled tests may be skipped if the same environment and commit have already passed. See the [generated compatibility report](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md) for tested commits, exact versions, statuses, test counts and informative coverage. NOT TESTED and SKIPPED are not new successful validations. Normal CI and the 80% coverage gate remain authoritative.

## Development workflow

Create a dedicated branch for your changes:

```bash
git switch main
git pull
git switch -c feature/my-change
```

Before committing your changes, format the code:

```bash
make format
```

Run the complete local quality checks:

```bash
make check
```

`make check` runs the same checks as the GitHub CI workflow, including the full pytest suite with coverage and the Lovelace card JavaScript tests. **You do not need to run `make coverage` separately after `make check`.**

- Python bytecode compilation
- Ruff formatting verification
- Ruff lint
- mypy
- pytest with coverage (minimum 80%)
- Node.js Lovelace card regression tests (`node --test tests/test_lovelace_card.mjs`)

Individual commands are also available:

```bash
make compile
make format
make format-check
make lint
make typecheck
make test
make coverage
make clean
```

---

## Tests

Please add or update tests whenever a functional change is introduced.

Run the complete test suite:

```bash
make test
```

Run the test suite with coverage reporting (without rerunning compilation, Ruff, or mypy):

```bash
make coverage
```

The CI quality gate requires at least **80% total coverage**. The project currently targets roughly **90% coverage** while prioritizing meaningful behavioral tests over tests written only to increase the percentage.

---

## Lovelace card development

The bundled Legrand Energy Lovelace card lives in
`custom_components/legrand_energy/www/legrand-energy-card.js`.
It is part of this integration, not a separate HACS frontend repository.
The card documentation and screenshots are maintained in `README.md`
and `docs/`.

When changing the card:

- Keep entity discovery scoped to the selected EcoMeter; do not mix circuits from different devices.
- Prefer native Home + Control cached interval history for historical charts, with Home Assistant Recorder statistics as a fallback. Do not invent missing measurements or present interval-average power as instantaneous power.
- Preserve the HP/HC breakdown, daylight-saving transitions and N/R (unallocated energy) handling.
- Mark incomplete Recorder months as partial rather than presenting them as full-month totals.
- Avoid exposing credentials, tokens, location information or other private details in card diagnostics or screenshots.
- Add or update regression tests in `tests/test_lovelace_card.mjs` for changed behavior.

Run the card tests directly with Node.js:

```bash
node --test tests/test_lovelace_card.mjs
```

Run `make check` before opening a pull request to validate both the Python
integration and the JavaScript card. If a visible change is made, update
the relevant README documentation or screenshots as appropriate.

---

## Translations

When adding or changing user-facing strings:

- update `custom_components/legrand_energy/strings.json`;
- update the corresponding files in `custom_components/legrand_energy/translations/`;
- keep translation keys synchronized between languages;
- do not remove existing translation keys without checking their usage.

Run the project validation checks before committing translation changes.

---

## Pull requests

Before opening a Pull Request:

- Keep the PR focused on a single logical change.
- Rebase or update your branch from the latest `main`.
- Run `make format`.
- Run `make check`.
- Update `CHANGELOG.md` if the change affects users.
- Update the documentation when appropriate.

Please describe:

- what changed;
- why the change was needed;
- how it was tested;
- any compatibility considerations.

---

## Commit messages

Use short, descriptive commit messages written in the imperative mood.

Examples:

```text
Improve private measurement caching
Refactor private measurement decoder
Add measurement service tests
Update README
```

---

## Reporting issues

When reporting a bug, please include:

- Home Assistant version;
- Integration version;
- Installation method (HACS or manual);
- Relevant logs;
- Diagnostics generated by Home Assistant, when possible;
- Steps to reproduce the issue.

Please remove or anonymize any sensitive information before publishing logs.

---

## Security

**Never publish:**

- Netatmo credentials
- OAuth Client Secret
- Access tokens
- Refresh tokens
- Cookies
- WebTokens
- Session identifiers
- Any other private authentication data

---

## Code style

This project follows the Home Assistant development conventions whenever applicable.

Please refer to:

https://developers.home-assistant.io/

All contributions should:

- pass `make check`;
- include tests when appropriate;
- remain fully typed;
- follow the existing project style.

---

Thank you for helping improve Legrand Energy!
