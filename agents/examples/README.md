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

## Serving them on AgentHub

[agenthub.host.toml](agenthub.host.toml) maps both manifests to `local_process.py`. Pair the machine and run
`agenthub host serve --config agents/examples/agenthub.host.toml`, see the
[host guide](../../packages/sdk-python/README.md). The process checks AGENTHUB_DEADLINE_AT, caps the
provider timeout, handles SIGTERM/SIGINT and reports two progress steps. The host owns hard
cancellation, the concurrency limit and the size of the encoded frame.

sample_host.py rehearses one invocation without a relay. It only runs these trusted examples, with a
256 KiB stdout limit. Both manifests use zero host retention for task contents.
