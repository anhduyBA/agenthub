# Demo rehearsal · Invoice Reader

Use synthetic data only. The API covers identity, listing, review, pairing, relay, runs,
SSE and the simulated ledger. The [full flow script](../scripts/e2e/README.md) rehearses
steps 2–7 without a browser. Filming still needs the public TLS staging server, Tâm's
Host CLI (or the temporary demo host) and Thạch's web app. The static OpenAPI mock
previews screens only. Record
the build, UTC time and run_id for each take. Never film pairing codes or keys.

## One successful task

1. Seed one developer (Duy), one renter and one admin on staging. Use separate
   browser profiles. Verify the simulated payment adapter and empty demo ledger.
   Put Duy's laptop on a phone hotspot and the renter on another network.
   Leave inbound ports closed.
2. As Duy, register invoice-reader and upload the [example manifest](manifest.example.yaml)
   as 0.1.0. Confirm pending and absent from the public catalog. As admin inspect
   the digest, execution limits, no connector scopes, retention and USD 5.00
   price. Approve with reason “Checked pasted invoice schema and seller disclosure”.
3. On the laptop map the approved digest to the invoice local process. Configure
   Duy's own model locally or explicitly label the offline fixture on screen.
   Pair via `agenthub host login` with a one-use code and start `agenthub host serve`.
   Show outbound WSS hello, heartbeat and the listing changing to online. Until the
   Host CLI lands use `python -m scripts.e2e.demo_host pair` and `serve`.
4. As renter, show author, version, price per success, zero declared retention days,
   refund terms, the 50% charge for cancelling after the host accepts, and
   **Developer can read task data**. Explain that model providers
   may see the text. Accept disclosure, rent and verify snapshot, fee and scopes.
5. Paste the text below. Submit once with a fresh Idempotency-Key. Note the
   run_id, simulated hold and SSE states offered → accepted → running. Show the
   same run_id on Duy's host without logging invoice contents.

   ```text
   Harbour Print Ltd
   INVOICE No: INV-2041
   Date: 2026-12-02
   Business cards x 500   HK$450.00
   A2 posters x 20   HK$800.00
   TOTAL HK$1,250.00
   ```

6. Confirm succeeded, INV-2041, HKD 1,250.00 and two line items. The service
   receipt is USD 5.00, separate from the invoice amount. Check one capture,
   USD 0.75 commission and USD 4.25 earnings before provider fees. Replay the
   same POST/key and confirm the same run_id, one execution and balanced entries.
7. Save redacted evidence. Rehearse failure #1 on a fresh run. Revoke the demo
   device afterwards and verify it cannot reconnect.

## Five acceptance scenarios from the platform plan

1. **Host goes offline before ACK → run not executed, no charge.** Use a single
   controlled host. Receive run.offer, disconnect before run.accept, then observe
   unavailable by the 10-second ACK limit plus network lag. Verify no process
   started, started_at is null, one hold and matching release, no capture or
   earnings. Replay the HTTP request with the same key. Follow-up races for the
   next phase include loss mid-run (interrupted), duplicate offer after reconnect
   and concurrent cancellation/result. Require one terminal outcome at most,
   no duplicate execution or charge.
2. **Drive consent.** Revoke scope, expire a capability and change the allowed
   folder. Check the next run cannot use the old permission and writes are denied.
3. **PSP and payout.** Replay, reorder and forge webhook signatures. Fail then
   retry payout. Verify signatures, reconciliation, one payout and balanced books.
4. **Host abuse and failures.** Inject another rental's progress/result, oversized
   data, CLI failure, timeout and off-allowlist broker access. Expect sanitized
   errors, audit, isolation and no capture for failed work.
5. **Full test-mode journey.** Publish → review → online → rent/configure →
   run → result → receipt → commission → dispute/refund. Check compensating
   entries and updated earnings. Requires broker and PSP test mode.

Only the pre-ACK part of #1 is the qualifier fault-test gate. The other cases
remain integration targets for the next phases.
