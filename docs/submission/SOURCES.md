# Originality and resource disclosure

AgentHub · 24 December 2026 · Draft, to be confirmed by all five members before submission

## Made during the contest period

The repository starts on 16 December 2026, inside the registration and submission period
(20 October 2026 – 3 January 2027).

| Part | Made by the team | Owner |
|---|---|---|
| Contracts | Agent manifest v1alpha1, Run protocol v1, OpenAPI description, architecture records | Duy |
| Listing and review, sample agents, end-to-end scripts | API modules, prompts, normalisation and checking code, 12 synthetic test cases | Duy |
| Relay and task lifecycle | Device pairing, WSS sessions, leases, cancellation, live events, deployment and backup | Châu, with Duy |
| Accounts, rental, ledger | Database schema, fixed rental terms, double-entry ledger | Tân, with Duy |
| Developer host | `agenthub host` command: pairing, outbound session, reconnection, local process adapter | Tâm, with Duy |
| Marketplace screens | In development | Thạch |

**Work from before the contest:** none recorded in the repository. Each member must confirm this.

## AI coding tools

Claude (Anthropic) and Codex (OpenAI) wrote much of the code, tests and document drafts under the
team's direction. The team sets the scope, takes the design decisions and accepts the result.

## AI models used by the agents

| Model | Use | Where it runs | Licence |
|---|---|---|---|
| Qwen2.5 7B | Sample agents and planned demo | Developer's own machine, through Ollama | [Apache-2.0](https://qwenlm.github.io/blog/qwen2.5-llm) |
| Qwen2.5 3B and 1.5B | Comparison tests only | Same | Qwen Research License (3B), Apache-2.0 (1.5B) |
| Fixed test answers | Automated tests | No model call | Made by the team |

AgentHub itself calls no model. Each developer chooses a model and must hold the right to use it
commercially and in Hong Kong.

## Data

Only synthetic invoices and support messages written for this project. No customer data and no
outside dataset. The market figure in the proposal comes from a survey of over 340 Hong Kong SMEs
commissioned by Dah Sing Bank, as
[reported by Marketing-Interactive](https://www.marketing-interactive.com/skill-gaps-and-financial-uncertainty-hold-back-ai-adoption-for-hk-smes).

## Libraries in the API image

Versions were read from the images built on 24 December 2026. The repository gives version ranges, so a
later build can differ.

| Library | Version | Licence |
|---|---|---|
| FastAPI / Starlette / Uvicorn | 0.168.4 / 1.11.2 / 0.58.0 | MIT / BSD-3-Clause / BSD-3-Clause |
| Pydantic | 2.14.4 | MIT |
| SQLAlchemy / Alembic | 2.1.10 / 1.20.1 | MIT |
| psycopg | 3.3.2 | LGPL-3.0-only, used as an unmodified library |
| redis (Python client) | 7.1.0 | MIT |
| websockets | 16.1.1 | BSD-3-Clause |
| argon2-cffi | 25.1.0 | MIT |
| jsonschema, `format-nongpl` extra | 4.26.0 | MIT |
| PyYAML / rfc8785 | 6.0.5 / 0.1.4 | MIT / Apache-2.0 |

## Libraries in the web app

| Library | Version | Licence |
|---|---|---|
| Next.js / React / SWR / Tailwind CSS | 16.5.3 / 19.3.1 / 2.5.1 / 4.3.5 | MIT |
| yaml | 2.9.1 | ISC |
| Be Vietnam Pro font (Fontsource) | 5.3.1 | OFL-1.1 |

Used for tests only: Playwright, Vitest, pytest, Ruff, httpx, openapi-spec-validator, MinIO client. LiteLLM is an
optional tool on the developer's machine.

## Services and tools

PostgreSQL 16 with pgvector, Redis 7, MinIO, Caddy 2.10, Docker Compose, Jenkins, Ollama.
MinIO is deployed but the application does not use it yet. No paid API and no payment provider is
connected; payment is simulated.
