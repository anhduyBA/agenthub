# Review API integration

Run from repository root in the same environment as the [validator](../review/README.md).

```powershell
python -m pip install ./services/review -r services/api/requirements.txt httpx pytest
python -m pytest services/api/tests -q
$env:AGENTHUB_DEMO_ADMIN_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m uvicorn review_demo:app --app-dir services/api --host 127.0.0.1
```

Local demo only. Use that environment value as a Bearer token in your HTTP client.
GET /v1/admin/versions returns the pending invoice version. POST
/v1/admin/versions/{id}/review with a UUID Idempotency-Key and
`{"decision":"approved","reason":"Checked price and disclosure"}` or rejected.
GET /v1/agents and GET /v1/agents/{id} expose approved versions only.
The version ID and agent ID are different. Restart resets demo data.

## Tân's integration points

* The normal app.main:app has an empty store and fails closed. Replace the
  current_principal dependency with Identity's verified account. Never trust
  client role headers. Keep the admin check on both review routes.
* Replace app.state.review_store with a Listing interface for pending and decide.
  Persist one immutable audit row per version (join to immutable digest), reviewer,
  reason, timestamp and key in the same transaction as the conditional change
  from pending. Enforce uniqueness across workers. The stub lock is process-local.
* Remove catalog_stub registration when Catalog lands. Filter both list and detail
  to the newest approved version by submission order. Resolve online via presence.
  A pending/rejected update must never hide the last approved version. Rental
  must independently check eligibility. The demo only seeds the connector-free
  invoice. Do not activate Drive until broker and consent are implemented.
