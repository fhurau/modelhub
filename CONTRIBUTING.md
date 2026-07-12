# Contributing

## Setup

```bash
python -m venv .venv && . .venv/bin/activate   # Python 3.12+
pip install -e ".[dev]"
pre-commit install
```

`pre-commit install` wires ruff (with autofix), black, mypy, and hygiene checks
(trailing whitespace, YAML validity, no private keys) into every commit.
Run against everything with `pre-commit run --all-files`.

## Checks that must pass (same gates as CI)

```bash
ruff check .
black --check .
mypy                       # strict mode, configured in pyproject.toml
pytest --cov=modelhub      # 80% coverage gate; integration tests need Docker
```

Fast loop while developing: `pytest tests/unit -q` (no Docker needed).

## Commit conventions

Conventional-commit style prefixes, imperative mood, present tense:

- `feat:` new functionality
- `fix:` bug fixes
- `test:` test-only changes
- `docs:` documentation
- `chore:` tooling, dependencies, CI plumbing
- `ci:` workflow changes

One logical change per commit; the git history of this repo is the example.

## Ground rules

- Schema changes go through Alembic migrations — never `create_all()`, never editing an
  existing migration that has been merged.
- The feature vector definition lives only in `src/modelhub/features.py`.
- Statistical/numerical logic gets Hypothesis property tests, not just example tests.
- No `print()` in library code — use `modelhub.core.logging.get_logger`.
- Secrets never enter the repo; add new configuration to `Settings` and `.env.example`.
