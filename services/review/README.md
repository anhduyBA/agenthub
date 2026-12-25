# Listing handoff to Tân

Install from the repository root with `python -m pip install ./services/review`.
The wheel bundles the shared manifest schema. Reinstall after schema changes.

```python
from agenthub_review import InvalidManifest, load_manifest, validate_manifest

manifest, digest = load_manifest("docs/manifest.example.yaml")
assert validate_manifest(manifest) == digest  # use this call for a decoded POST body
```

Map InvalidManifest to HTTP 422 with code invalid_manifest. Reject duplicate keys
at JSON ingress. Enforce a request size limit. Check slug ownership, store an
immutable (slug, version, digest, manifest) and create a pending review atomically.
Never overwrite a version. Digest covers the full document using RFC 8785.
Use inline Draft 2020-12 schemas without references and JSON-compatible YAML.
The demo accepts no connector grants. Reserve Drive descriptors for broker review.

Run `python -m pytest services/review -q`. The standalone checks.run_check helper
scores trusted local eval cases after host execution. It never executes seller code.
Keep detailed evaluation results local because they can contain output data.
