# Git & Code Quality Rules

## Commit Standards

- Format: `<type>(<scope>): <imperative summary>` using Conventional Commits:
  - `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `build`, `perf`
- Keep each commit small, cohesive, and working (one logical change + its tests/docs when relevant).
- **Forbidden**:
  - Artificial/manufactured commits to hit a number.
  - Empty files or meaningless whitespace commits.
  - Bundling unrelated refactors with feature work.
  - Amending, force-pushing, or rewriting published history without user permission.
- Run relevant tests/lint/type checks before proposing a commit.

## Quality Gates

When backend code exists (Phase 1+):
- Formatting & linting: `ruff format --check` and `ruff check`
- Static typing: `mypy src tests` (or `pyright` if configured)
- Tests: `pytest` (unit + affected integration/API/security suites)

When frontend code exists (Phase 10+):
- Type checking: `npm run typecheck` (`tsc --noEmit`)
- Linting: `npm run lint`
- Tests & build: `npm test` and `npm run build`

## Testing Integrity

- Every bug fix gets a regression test.
- Every provider adapter passes the shared **provider contract test suite**.
- Failure handling (retries, backoff, circuit breaker, fallback) is tested deterministically using the **Mock provider** and controlled clocks/randomness — never flaky live API calls in unit/CI tests.
- Concurrency-sensitive paths (rate limiting, budget reservations, circuit breaker half-open probes) require explicit concurrent tests.
- Never claim tests pass without executing them and quoting the actual outcome.

## Phase Discipline

- Complete and verify every acceptance criterion of the current phase before asking to proceed.
- Keep documentation (`docs/architecture.md`, `docs/api.md`, `docs/database.md`, `docs/environment.md`, `README.md`) in sync with code changes inside the same phase.
- Record non-obvious architectural trade-offs as numbered ADRs in `docs/adr/`.
