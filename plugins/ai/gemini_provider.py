from apps.core.interfaces import AIProviderPlugin
from apps.core.registry import register_plugin
from plugins.ai.common import parse_json_payload


@register_plugin("ai", "gemini")
class GeminiProvider(AIProviderPlugin):
    def synthesize(self, config: dict, prompt: str, schema: type) -> dict:
        from google import genai
        from google.genai import types

        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Gemini config requires api_key")
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=config.get("model") or "gemini-2.0-flash",
            contents=(
                "Return only valid JSON matching the requested schema. "
                "No markdown code fences, no explanations, no trailing commas.\n\n"
                + prompt
            ),
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        data = parse_json_payload(getattr(response, "text", "") or "")
        return schema.model_validate(data).model_dump()
