from apps.core.interfaces import AIProviderPlugin
from apps.core.registry import register_plugin
from plugins.ai.common import parse_json_payload


@register_plugin("ai", "grok")
class GrokProvider(AIProviderPlugin):
    def synthesize(self, config: dict, prompt: str, schema: type) -> dict:
        from openai import OpenAI

        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Grok config requires api_key")
        client = OpenAI(
            api_key=api_key,
            base_url=config.get("base_url") or "https://api.x.ai/v1",
        )
        completion = client.chat.completions.create(
            model=config.get("model") or "grok-4-latest",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Return only valid JSON matching the requested schema. "
                        "No markdown code fences, no explanations, no trailing commas."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "draft_bundle",
                    "schema": schema.model_json_schema(),
                    "strict": False,
                },
            },
        )
        content = completion.choices[0].message.content or ""
        data = parse_json_payload(content)
        return schema.model_validate(data).model_dump()
