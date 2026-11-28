"""Validated trip input; prices are whole EUR for one adult."""
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from .validation import validate, obj, TEXT, ValidationError

INTERESTS = ['culture', 'history', 'nature', 'food']
REQUEST_SCHEMA = obj({
    'origin': TEXT, 'destination': TEXT, 'start_date': TEXT, 'end_date': TEXT,
    'budget_eur': {'type': 'integer', 'minimum': 1},
    'pace': {'type': 'string', 'enum': ['relaxed', 'balanced', 'busy']},
    'interests': {'type': 'array', 'items': {'type': 'string', 'enum': INTERESTS},
                  'minItems': 1, 'maxItems': 4, 'uniqueItems': True},
    'dietary': {'type': 'string', 'enum': ['any', 'vegetarian', 'vegan', 'gluten_free']},
})


@dataclass(frozen=True)
class TripRequest:
    origin: str
    destination: str
    start_date: str
    end_date: str
    budget_eur: int
    pace: str
    interests: list
    dietary: str

    @classmethod
    def parse(cls, data):
        validate(data, REQUEST_SCHEMA)
        data = dict(data)
        aliases = {'lisbon': 'Lisbon', 'lisabon': 'Lisbon', 'rome': 'Rome',
                   'rim': 'Rome', 'řím': 'Rome', 'prague': 'Prague', 'praha': 'Prague'}
        for key in ('origin', 'destination'):
            data[key] = aliases.get(data[key].strip().lower(), data[key].strip())
        try:
            start, end = date.fromisoformat(data['start_date']), date.fromisoformat(data['end_date'])
        except ValueError as exc:
            raise ValidationError('Use valid ISO dates: YYYY-MM-DD.') from exc
        if not 1 <= (end - start).days <= 6:
            raise ValidationError('Choose a trip of 2 to 7 days (1 to 6 nights).')
        return cls(**data)

    @property
    def nights(self):
        return (date.fromisoformat(self.end_date) - date.fromisoformat(self.start_date)).days

    @property
    def dates(self):
        start = date.fromisoformat(self.start_date)
        return [(start + timedelta(days=i)).isoformat() for i in range(self.nights + 1)]

    def to_dict(self):
        return asdict(self)

