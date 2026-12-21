# Architecture Decision Records (ADRs)

ADRs capture significant architectural choices, the context that drove them, considered alternatives, and their consequences.

## Index

| ID | Title | Status |
| --- | --- | --- |
| [0001](0001-modular-monolith.md) | Start with a Modular Monolith Architecture | Accepted |
| [0002](0002-provider-abstraction-and-resilience.md) | Unified Async Provider Abstraction & Resilience Pipeline | Accepted |
| [0003](0003-api-key-hashing-and-auth.md) | Developer API Key Format, HMAC Hashing & Dual Auth Model | Accepted |
| [0004](0004-redis-rate-limiting-and-budgets.md) | Redis Rate Limiting & Two-Phase PostgreSQL Budget Ledger | Accepted |

## ADR Template

When adding a new ADR (`NNNN-short-kebab-title.md`):

```markdown
# ADR-NNNN: Title

- **Status**: Proposed | Accepted | Superseded by ADR-XXXX
- **Date**: YYYY-MM-DD

## Context
What problem or force requires a decision?

## Decision
What did we decide to do?

## Alternatives Considered
What other options were evaluated and why were they rejected?

## Consequences
Positive outcomes, trade-offs, and follow-up obligations.
```
