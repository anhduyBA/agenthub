# ADR 0003 — Developer-hosted runtime

20/12/2026 · Duy · Proposed for team review. Supersedes [ADR 0002](0002-agent-runtime-contract.md)
and the execution and gateway responsibilities in ADR 0001.

## Decision

Keep FastAPI as a modular control plane. PostgreSQL owns immutable versions, rentals,
events, audit and the append-only double-entry ledger. Redis presence and leases are
temporary. The runner dispatches over an authenticated outbound WSS connection from
the developer's laptop or VM. It never starts seller code. The first adapter runs a
local process selected by host configuration. Developers supply and pay for models.

The developer can see inputs, outputs and returned tool data. Show this disclosure,
retention, requested scopes and price before rental. Pin the approved manifest digest
and these terms at purchase. Later, a credential broker holds OAuth secrets in a vault
and enforces consent per tool and run. Connector code stays on the developer host.

Charge a fixed amount only on a validated success. Simulate holds and settlement
for the demo. A later PSP integration handles payments and payouts. No stored-value
wallet. The default commission is configurable at 1500 basis points.

## Consequences

No inbound port or centralized model credentials. Laptop availability and seller
data handling remain risks. Expired offers release holds and cannot start work.
Review a new version for any change to terms. See [Run v1](../run-protocol-v1.md)
and the [threat model](../threat-model.md). The two legacy Word designs are historical.
