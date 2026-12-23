# Developer-hosted examples

Invoice Reader lives in invoice-extractor. The second example drafts support replies.
Both use one shared local process entry point. Install the [validator](../../services/review/README.md)
and contract test requirements. Run from the repository root.

```powershell
$env:AGENTHUB_FAKE_MODEL = '1'
Get-Content agents/examples/invoice-extractor/eval/cases.jsonl -First 1 |
  ConvertFrom-Json | Select-Object -ExpandProperty input | ConvertTo-Json |
  python agents/examples/sample_host.py invoice-extractor
python -m pytest agents/examples -q
```

The offline model matches the exact synthetic invoice text or support message in
the eval cases. Unknown input fails closed. For live use, unset AGENTHUB_FAKE_MODEL,
install `python -m pip install -r agents/examples/requirements-live.txt` and inject
AGENTHUB_MODEL (LiteLLM provider/model ID with JSON mode) and AGENTHUB_MODEL_KEY
from the developer's local secret store. Only use a provider account authorized
for this use. The developer pays and the configured provider receives the input.

## Adapter handoff to Tâm

Map the approved digest locally to the argv array
`[python, <absolute path to agents/examples/local_process.py>, invoice-extractor]`
or replace the final argument with support-reply. No shell. Pass only validated
input JSON on stdin, close stdin and parse one UTF-8 JSON object from stdout.
Set AGENTHUB_RUN_ID and AGENTHUB_DEADLINE_AT as in [Run v1](../../docs/run-protocol-v1.md).
The process checks expiry, caps the provider timeout, and handles SIGTERM/SIGINT.
The adapter owns hard cancellation, temporary cwd cleanup and the concurrency
limit. sample_host.py rehearses these responsibilities for one invocation with
a generated run_id. Its stdout safety limit is 256 KiB. The real host must
also check the complete encoded WSS frame against that limit. On Windows the
sample uses a Job Object, on POSIX a separate process group. It only runs the
trusted examples. It has no relay or pairing logic. Never pass host credentials
to the agent. Both manifests use zero host retention for task contents.
