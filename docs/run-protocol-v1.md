# Run protocol v1

The [OpenAPI contract](../openapi/agenthub.v1.yaml) and [schemas](../packages/contracts/)
are versioned together. Validate JSON Schema 2020-12 with format checks. UTF-8 JSON,
one object per WSS text frame, maximum 256 KiB before parsing. Use UTC RFC 3339
timestamps and UUIDs. New permission, pricing or wire semantics require a new version.

## Terms and identifiers

* Developer registers a slug, submits a manifest, and receives a pending version.
  Digest = `sha256:` + lowercase SHA-256 hex of RFC 8785 canonical JSON. Validate
  embedded schemas as Draft 2020-12. No executable, secrets or remote references.
  Slug and version are immutable. Only approved versions can be displayed or rented.
* At rental, confirm disclosure **the developer can read task data**, show retention,
  model processing and refund policy. Pin version, digest, price in ISO 4217 minor
  units, fee_bps, disclosures and consented scopes. Demo rentals start active and
  become expired or revoked (no new runs). No grants in this slice.
* Every HTTP POST requires a caller-generated UUID Idempotency-Key. Scope by
  principal (pre-auth identity for login/pair), method and path. Replays of the
  same body return the original outcome. Different body → 409 idempotency_conflict.
  Login and pairing are exceptions: secrets are stored hashed, so a retry issues a
  new one or returns 409. Never resurrect revoked credentials. The control plane assigns run_id, lease_id
  and a separate stable dispatch idempotency_key. Never trust IDs supplied by an agent.
* Validate rental owner, active status, approved version, quota and input before
  reserving funds. Simulate a hold with balanced debit/credit entries on creation.
  On validated success capture once. For all other terminal states release once,
  except cancellation after the host accepted, which captures
  round_half_up(amountMinor × cancel_charge_percent / 100) and returns the rest to
  the payer in the same entry (BR-21, default 0, pinned on the rental). If that
  rounds to zero, release instead. The fee
  applies to the captured amount only.
  Use one transaction or a durable idempotent outbox keyed by run_id. Gross is
  amountMinor. Fee = round_half_up(gross × fee_bps / 10000), default 1500 bps.
  Developer gets gross minus fee and provider fee (zero in demo). Example USD 500
  cents → 75 + 425. Reverse with compensating entries. Never bill model usage.

## Session and ordering

The developer creates a one-use pairing code (POST /v1/hosts/pairing-codes, 10
minutes, at most 5 active), and the host exchanges it for a device bearer. Connect outbound
to `wss://<relay>/v1/hosts/session` with Authorization header. Never put tokens
in URLs. Revocation closes the session. Host sends host.hello with its assigned
host_id and digests, then host.heartbeat every 15 seconds. After three missed beats
(45 seconds), mark offline. A closed connection goes offline immediately. Reconnect
with a fresh hello. Check device ownership of every advertised version.
Send host.hello within 10 seconds. Digests that are not approved versions of the
device owner are ignored and reported with an error frame. One session per device:
a new one replaces the old. Close codes: 4403 revoked, 4408 hello or heartbeats
missing, 4409 replaced, 1008 bad hello or binary frame, 1009 frame too large.
A rejected upgrade returns HTTP 401 unauthorized or 403 device_revoked.

See [frame schema](../packages/contracts/run-message.v1.schema.json). All frames
carry v=1, type, event_id, run_id (null for session messages), seq and sent_at.
Run messages also bind lease_id. Use strictly increasing positive seq per sender
per run across reconnects, separate session counter for null run_id. Each sender
persists the last accepted sequence and event IDs. On exact duplicate return the
prior ACK without replaying effects. Reject conflicting or stale events with
invalid_sequence. Never acknowledge ACKs. Relay persists a separate increasing
SSE event ID per run, replays after Last-Event-ID and checks the renter on resume.
Error frames report a shared code and sanitized message and never authorize work.

## Dispatch and races

1. Relay sends run.offer to one eligible session, binding rental, digest, device,
   input and lease. offer_expires_at is at most 10 seconds from dispatch and no
   later than deadline_at. Relay clock governs both. Capabilities are empty now.
   Future opaque broker grants bind rental, run, tool, scope and expiry.
2. Host verifies digest, capacity, deadline and a durable run_id dedupe record.
   Send run.reject with a code or run.accept before expiry. The latter is the
   host ACK. Relay atomically commits acceptance for the live lease and returns
   run.ack referencing the accept event. **Launch only after this confirmation**
   on a still-valid session. A duplicate offer never launches a second process.
3. Host records start before spawning, emits run.started, optional run.progress,
   then run.result with output or run.failed with a shared code. Relay validates
   device, lease, state, seq, time and output schema before settlement. Return
   run.ack for committed host run events. Reject late or foreign results.
4. Relay sends run.cancel on renter cancellation. Host terminates the child and
   emits run.cancelled. Serialize cancellation and result at the relay. A committed
   cancel fences results even if its ACK is lost. On missing ACK stop the lease at
   deadline. No automatic retry of side effects. Log request_id/rental_id/run_id,
   never task payloads, credentials or raw provider exceptions.

[State graph](../packages/contracts/run-state.v1.schema.json) is authoritative.
Normal path is created → offered → accepted → running → succeeded or failed.
No eligible host, reject, disconnect before ACK or offer expiry → unavailable.
Hold failure → failed. A busy host also means unavailable (offer_rejected), with no
queue. Cancel → cancelled. After acceptance, deadline → timed_out
and session loss → interrupted (stop clock, fence lease, release in this demo).
Terminal states are immutable. Record one transition and one settlement outcome.
Presence is independent of the terminal state.

## Local process adapter

Host chooses an installed executable by digest, sets AGENTHUB_RUN_ID and
AGENTHUB_DEADLINE_AT (UTC), enforces timeoutSeconds and maxConcurrentRuns, and
owns a fresh temporary working directory per invocation. Send just the validated
input object on stdin and close it. AGENTHUB_DEADLINE_AT is expressed in the host's own clock,
derived from the durations in the offer. An agent may report progress with stderr lines
`AGENTHUB_PROGRESS {"percent": 40, "message": "..."}`. The host forwards at most one per
second as run.progress, so they must not contain task content. Require exit 0 and exactly one UTF-8 JSON
output object on stdout. Send redacted diagnostics to stderr. The host terminates
the process tree on cancel or timeout, reaps it and removes the directory even on
failure. Never forward relay bearer credentials. Map invalid output to invalid_output,
other process errors to adapter_failed, timeout to timed_out and cancel to cancelled.
