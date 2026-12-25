# Trust boundaries and threats

These are design requirements. The M0 mock has no security boundary and uses synthetic data.
A renter and developer may be adversarial. TLS terminates at the platform. The relay
and the seller's computer can see task data. A model provider may process it too.

| STRIDE | Attack across boundary | Required control and verification |
| --- | --- | --- |
| Spoofing | Guess or reuse pairing code, steal device bearer | Issue short-lived single-use codes to authenticated developers, rate-limit attempts, consume atomically. Store a verifier per device, use OS key storage and TLS. Replay a spent code and revoke a live session. Both must fail, including reconnect. |
| Tampering | Substitute a version or send another rental's result | Pin approved digest, host, rental, lease, deadline and seq. Reject forged, stale, duplicate or oversized frames before effects. Validate output before capture. Test cross-device results and late ACK. |
| Repudiation | Admin disputes approval or seller denies a price | Record actor, time, version, digest, decision and reason in append-only audit. Persist disclosure acceptance and price snapshot. Trace request_id, rental_id and run_id without payloads. Replay a review and verify one decision. |
| Information disclosure | Renter B reads A's SSE stream or seller retains invoices | Authorize every read, resume and artifact URL. Expire artifacts. Require explicit pre-rental notice that the developer can read and copy task and tool data. Retention is self-reported. Use synthetic invoices and redact prompt, output and tokens from logs. Test cross-rental reads. |
| Denial of service | Flood relay or keep a lease forever | Limit frame bytes, queue depth, concurrency, rate and runtime. Expire offers and detect missed heartbeats. Disconnect one host and confirm others still work. |
| Elevation of privilege | Self-approve a listing, inject a command or use broker as proxy | Resolve roles server-side, deny by default, test developer/admin isolation. Bind local executable outside manifest. Broker uses vault-backed OAuth and checks run, rental, tool, scope, resource, expiry and revocation on every allowlisted call. Deny arbitrary URLs and writes. |
| Tampering / repudiation | Replay a capture, forge PSP callback or edit balances | Serialize terminal transitions, deduplicate provider events and settlement by run. Require verified signatures, balanced immutable postings and compensating reversals. Reconcile before payout and block on mismatch. Test duplicate and reordered events. |

Revocation closes WSS and invalidates leases and future grants. It cannot retract data
already copied. Approval verifies published terms, not the integrity of a remote computer.
A dishonest host can ignore cancellation or fabricate results. Limit exposure with
low-sensitivity tasks, audit, complaints, refunds and suspension.
