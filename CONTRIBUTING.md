# Contributing to SolarOps

SolarOps is a small learning project. Keep changes focused, tested, and easy to review.

## Before you start

1. Clone the repository.
2. Install dependencies:
   ```bash
   uv sync
   ```
3. Create a branch from `main`:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b feature/short-description
   ```

Do not commit directly to `main`.

## What to change

- Put reusable ML logic in `src/solarops/`.
- Put FastAPI code in `apps/api/solarops_api/`.
- Put Streamlit code in `apps/dashboard/`.
- Do not change trained model artifacts or notebooks unless discussed first.
- Do not commit data files, secrets, `.env`, or generated artifacts.

## Run and test locally

Backend:

```bash
uv run uvicorn solarops_api.main:app --app-dir apps/api --reload
```

Dashboard:

```bash
uv run streamlit run apps/dashboard/app.py
```

Both:

```bash
uv run python scripts/dev.py
```

Tests:

```bash
uv run pytest
```

All tests must pass before opening a pull request. The model artifact `models/v5.pkl` is committed and required for the full test suite.

## Commit and push

Use clear commit messages, for example:

```text
feat(api): add prediction endpoint
fix(dashboard): handle API timeout
docs: update setup instructions
```

Push your branch:

```bash
git push -u origin feature/short-description
```

## Pull request workflow

1. Open a pull request from your branch to `main`.
2. Describe what changed and why.
3. Confirm tests passed locally.
4. Wait for review.
5. Address review comments with new commits.
6. A maintainer merges the pull request after review and tests pass.
7. Delete the feature branch after merge.

## Pull request checklist

- [ ] Branch was created from latest `main`
- [ ] Changes are focused and minimal
- [ ] `uv run pytest` passes locally
- [ ] Backend and dashboard still start
- [ ] README or docs updated if behavior changed
- [ ] No secrets, data, or generated files committed

## If something breaks

Stop and open an issue or pull request draft instead of pushing a large fix directly to `main`.