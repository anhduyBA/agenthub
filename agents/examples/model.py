"""Developer-local model configuration shared by the two examples."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def remaining_seconds():
    deadline = datetime.fromisoformat(os.environ["AGENTHUB_DEADLINE_AT"])
    seconds = (deadline - datetime.now(timezone.utc)).total_seconds()
    if seconds <= 0:
        raise TimeoutError
    return min(seconds, 60.0)


def chat_json(messages):
    timeout = remaining_seconds()
    if os.getenv("AGENTHUB_FAKE_MODEL") == "1":
        fixtures = Path(__file__).with_name("fake_model.json")
        return json.loads(fixtures.read_text(encoding="utf8"))[messages[-1]["content"]]

    # Lazy import keeps offline tests free of model SDKs and network calls.
    from litellm import completion

    response = completion(
        model=os.environ["AGENTHUB_MODEL"],
        api_key=os.environ["AGENTHUB_MODEL_KEY"],
        messages=messages,
        temperature=0,
        max_tokens=2048,
        timeout=timeout,
        num_retries=0,
        response_format={"type": "json_object"},
    )
    return json.loads(response.choices[0].message.content)
