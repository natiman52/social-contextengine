import json


def parse_json_payload(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
        if raw.endswith("```"):
            raw = raw[: raw.rfind("```")]
    data = json.loads(raw.strip())
    if not isinstance(data, dict):
        raise ValueError("Model output was not a JSON object")
    return data
