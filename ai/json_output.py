"""Read JSON output envelopes without inventing missing scientific fields."""
import json
import re


def parse_output(schema, content):
    if isinstance(content, list):
        content = '\n'.join(block.get('text', '') for block in content
                            if isinstance(block, dict) and block.get('type') == 'text')
    if not isinstance(content, str):
        raise ValueError('Model response must contain text')
    content = content.strip()
    fence = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n?```', content, flags=re.S | re.I)
    if fence:
        content = fence[1].strip()
    # Strict JSON and field validation: malformed formulas or absent fields must
    # be regenerated, never silently replaced with an empty abstract.
    value = json.loads(content)
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object')
    return schema.model_validate(value)
