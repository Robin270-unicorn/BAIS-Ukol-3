"""Small validator for the JSON Schema subset used by this project."""
import math


class ValidationError(ValueError):
    pass


def validate(value, schema, path='$'):
    if 'oneOf' in schema:
        matches = 0
        for variant in schema['oneOf']:
            try:
                validate(value, variant, path)
                matches += 1
            except ValidationError:
                pass
        if matches != 1:
            raise ValidationError(f'{path}: must match exactly one allowed action')
        return
    kind = schema.get('type')
    valid_type = {
        'object': lambda: isinstance(value, dict),
        'array': lambda: isinstance(value, list),
        'string': lambda: isinstance(value, str),
        'integer': lambda: type(value) is int,
        'number': lambda: type(value) in (int, float) and math.isfinite(value),
        'boolean': lambda: type(value) is bool,
        'null': lambda: value is None,
    }
    if kind and not valid_type[kind]():
        raise ValidationError(f'{path}: expected {kind}')
    if 'const' in schema and value != schema['const']:
        raise ValidationError(f'{path}: expected {schema["const"]!r}')
    if 'enum' in schema and value not in schema['enum']:
        raise ValidationError(f'{path}: allowed values: {schema["enum"]}')
    if isinstance(value, dict):
        properties = schema.get('properties', {})
        for key in schema.get('required', []):
            if key not in value:
                raise ValidationError(f'{path}: missing {key}')
        for key, item in value.items():
            if key in properties:
                validate(item, properties[key], f'{path}.{key}')
            elif schema.get('additionalProperties') is False:
                raise ValidationError(f'{path}: unexpected field {key}')
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0) or len(value) > schema.get('maxItems', float('inf')):
            raise ValidationError(f'{path}: invalid number of items')
        if schema.get('uniqueItems') and len({repr(item) for item in value}) != len(value):
            raise ValidationError(f'{path}: duplicate items')
        for i, item in enumerate(value):
            validate(item, schema.get('items', {}), f'{path}[{i}]')
    if isinstance(value, str) and len(value.strip()) < schema.get('minLength', 0):
        raise ValidationError(f'{path}: text cannot be empty')
    if type(value) in (int, float):
        if value < schema.get('minimum', -float('inf')) or value > schema.get('maximum', float('inf')):
            raise ValidationError(f'{path}: number outside allowed range')


def obj(properties, required=None):
    return {'type': 'object', 'properties': properties,
            'required': list(properties) if required is None else required,
            'additionalProperties': False}


TEXT = {'type': 'string', 'minLength': 1}
MONEY = {'type': 'integer', 'minimum': 0}

