"""Five allowlisted tools with fictional lookup data and a checked day planner."""
from copy import deepcopy
import json
from pathlib import Path
from .request import TripRequest
from .validation import obj, TEXT, MONEY, validate, ValidationError

CATALOG_PATH = Path(__file__).resolve().parent.parent / 'data' / 'catalog.json'


class ToolError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.payload = {'code': code, 'message': message, **details}


TOOL_SPECS = {
    'get_weather': {
        'description': 'Look up simulated daily weather for the requested dates.',
        'parameters': obj({}),
    },
    'search_flights': {
        'description': 'Find simulated round-trip flights Prague to destination. Price is for one adult including baggage.',
        'parameters': obj({'max_price_eur': {'type':'integer','minimum':1}}),
    },
    'search_hotels': {
        'description': 'Find simulated lodging by nightly price cap. On empty primary results replan using backup supplier.',
        'parameters': obj({'max_nightly_eur': {'type':'integer','minimum':1},
                           'supplier': {'type':'string','enum':['primary','backup']}}),
    },
    'search_activities': {
        'description': 'Find simulated activities matching the user interests. indoor_only false returns both indoor and outdoor.',
        'parameters': obj({'indoor_only': {'type':'boolean'}}),
    },
    'build_itinerary': {
        'description': 'Assemble a day-by-day itinerary from previously returned IDs. Checks dates, weather, pace, dietary needs and total budget.',
        'parameters': obj({'flight_id':TEXT, 'hotel_id':TEXT,
                           'activity_ids':{'type':'array','items':TEXT,'minItems':1,'maxItems':7,'uniqueItems':True}}),
    },
}


class TravelTools:
    def __init__(self, request: TripRequest, fail_once=None):
        self.request = request
        self.catalog = json.loads(CATALOG_PATH.read_text(encoding='utf-8'))
        self.observations = {}
        self.fail_once = set(fail_once or [])
        self.unavailable_suppliers = set()

    def city(self):
        if self.request.destination not in self.catalog['cities']:
            raise ToolError('NO_RESULTS', 'No fixture data for this destination.',
                            supported_destinations=list(self.catalog['cities']),
                            next_step='Ask the user to choose a supported destination.')
        return self.catalog['cities'][self.request.destination]

    def execute(self, name, arguments):
        try:
            if name not in TOOL_SPECS:
                raise ToolError('UNKNOWN_TOOL', 'Choose an allowlisted tool.')
            validate(arguments, TOOL_SPECS[name]['parameters'])
            if name in self.fail_once and (name != 'search_hotels' or arguments['supplier'] == 'primary'):
                self.fail_once.remove(name)
                if name == 'search_hotels':
                    self.unavailable_suppliers.add('primary')
                raise ToolError('NO_RESULTS', 'Injected empty primary hotel supplier response.',
                                available_suppliers=['backup'],
                                next_step='Replan: search_hotels with supplier backup and a sufficient nightly cap.')
            result = getattr(self, name)(**arguments)
            self.observations[name] = deepcopy(result)
            return {'ok': True, 'data': result}
        except ValidationError as exc:
            return {'ok': False, 'error': {'code':'BAD_INPUT','message':str(exc)}}
        except ToolError as exc:
            return {'ok': False, 'error': exc.payload}

    def get_weather(self):
        conditions = self.city()['weather']
        return {'simulated':True, 'days':[
            {'date':day,'condition':conditions[i % len(conditions)]}
            for i, day in enumerate(self.request.dates)]}

    def search_flights(self, max_price_eur):
        city = self.city()
        if self.request.origin != 'Prague':
            raise ToolError('NO_RESULTS', 'Only departure from Prague is supported.',
                            next_step='Ask whether departure from Prague is acceptable.')
        items = [deepcopy(f) for f in city['flights'] if f['return_price_eur'] <= max_price_eur]
        if not items:
            raise ToolError('NO_RESULTS', 'No flights under the price cap.',
                            minimum_price_eur=min(f['return_price_eur'] for f in city['flights']),
                            next_step='Increase the cap within the total budget, or ask the user to change the budget.')
        return {'simulated':True,'origin':self.request.origin,'destination':self.request.destination,
                'outbound_date':self.request.start_date,'return_date':self.request.end_date,
                'assumed_arrival':'08:00','assumed_return_departure':'21:00','items':items}

    def search_hotels(self, max_nightly_eur, supplier):
        if supplier in self.unavailable_suppliers:
            raise ToolError('NO_RESULTS','This supplier remains unavailable for this run.',
                            available_suppliers=['backup'],next_step='Choose supplier backup.')
        items = [deepcopy(h) for h in self.city()['hotels'] if h['nightly_eur'] <= max_nightly_eur]
        if not items:
            raise ToolError('NO_RESULTS', 'No rooms under the nightly cap.',
                            minimum_nightly_eur=min(h['nightly_eur'] for h in self.city()['hotels']),
                            next_step='Raise the nightly cap within the total budget, or ask for a higher budget.')
        return {'simulated':True,'supplier':supplier,'nights':self.request.nights,'items':items}

    def search_activities(self, indoor_only):
        items = [deepcopy(a) for a in self.city()['activities']
                 if a['interest'] in self.request.interests and (a['indoor'] or not indoor_only)]
        if not items:
            raise ToolError('NO_RESULTS','No activities for this filter.',
                            next_step='Try indoor_only false; keep the requested interests.')
        return {'simulated':True,'items':items}

    def _previous_item(self, tool, identifier):
        for item in self.observations[tool]['items']:
            if item['id'] == identifier:
                return deepcopy(item)
        raise ToolError('BAD_INPUT', f'ID {identifier!r} was not returned by {tool}.',
                        next_step='Use IDs from successful tool results.')

    def build_itinerary(self, flight_id, hotel_id, activity_ids):
        required = ['get_weather','search_flights','search_hotels','search_activities']
        missing = [name for name in required if name not in self.observations]
        if missing:
            raise ToolError('BAD_INPUT','Fetch the missing tool observations first.',missing_tools=missing)
        req, cat = self.request, self.catalog
        flight = self._previous_item('search_flights',flight_id)
        hotel = self._previous_item('search_hotels',hotel_id)
        activities = [self._previous_item('search_activities',i) for i in activity_ids]
        meal = cat['meals'][req.dietary]
        transport = cat['local_transport_daily_eur']
        day_count = len(req.dates)
        fixed = flight['return_price_eur'] + hotel['nightly_eur'] * req.nights
        fixed += (meal['daily_eur'] + transport) * day_count + cat['reserve_eur']
        if fixed > req.budget_eur:
            cheapest_flight = min(self.observations['search_flights']['items'],key=lambda f:f['return_price_eur'])
            cheapest_hotel = min(self.observations['search_hotels']['items'],key=lambda h:h['nightly_eur'])
            raise ToolError('BUDGET_EXCEEDED','Selected transport and lodging exceed the total budget.',
                            fixed_cost_eur=fixed,budget_eur=req.budget_eur,
                            suggested_flight_id=cheapest_flight['id'],suggested_hotel_id=cheapest_hotel['id'],
                            next_step='Replan with cheaper returned options, broaden the lodging search, or ask for more budget.')
        remaining = req.budget_eur - fixed
        capacity = {'relaxed':1,'balanced':2,'busy':3}[req.pace]
        used, days, skipped = set(), [], []
        for weather in self.observations['get_weather']['days']:
            events = []
            for activity in activities:
                if len(events) >= capacity:
                    break
                if activity['id'] in used:
                    continue
                if weather['condition'] == 'rain' and not activity['indoor']:
                    continue
                if activity['price_eur'] > remaining:
                    continue
                used.add(activity['id'])
                remaining -= activity['price_eur']
                events.append({'time':['10:00','14:00','17:00'][len(events)],**activity})
            days.append({'date':weather['date'],'weather':weather['condition'],'activities':events,
                         'free_time':'Unscheduled time for rest; no extra paid activities are assumed.',
                         'meals':{'dietary':req.dietary,**meal},
                         'local_transport_eur':transport,
                         'day_total_eur':sum(a['price_eur'] for a in events)+meal['daily_eur']+transport})
        if not used:
            raise ToolError('NO_RESULTS','None of the selected activities fits both weather and remaining budget.',
                            next_step='Choose free indoor activities from search_activities, or ask to change constraints.')
        for activity in activities:
            if activity['id'] not in used:
                skipped.append({'id':activity['id'],'reason':'No suitable time slot, weather or remaining budget.'})
        activity_cost = sum(a['price_eur'] for d in days for a in d['activities'])
        breakdown = {'round_trip_flight_eur':flight['return_price_eur'],
                     'lodging_eur':hotel['nightly_eur'] * req.nights,
                     'food_eur':meal['daily_eur']*day_count,'local_transport_eur':transport*day_count,
                     'activities_eur':activity_cost,'reserve_eur':cat['reserve_eur']}
        total = sum(breakdown.values())
        plan = {'destination':req.destination,'origin':req.origin,'start_date':req.start_date,
                'end_date':req.end_date,'travelers':1,'currency':'EUR','simulated':True,
                'preferences':{'pace':req.pace,'interests':req.interests,'dietary':req.dietary},
                'flight':flight,'hotel':{**hotel,'nights':req.nights},'days':days,
                'budget':{'limit_eur':req.budget_eur,'breakdown':breakdown,'total_eur':total,
                          'remaining_eur':req.budget_eur-total,'within_budget':total<=req.budget_eur},
                'skipped_activities':skipped,
                'assumptions':['Fictional teaching data; no bookings or live quotes.',
                  'One adult; whole EUR; return flight and lodging include assumed fees.',
                  'Arrive at 08:00 on day one; return flight at 21:00 on the last day.',
                  'Daily transport allowance includes simulated airport transfers.',
                  'Meal allowance covers three meals per day; no extra purchases assumed.',
                  'Reserve is included in the total. Weather cycles are synthetic, not forecasts.']}
        validate_plan(plan,req)
        return plan


def validate_plan(plan, request):
    """Domain checks before an itinerary is allowed to leave the agent."""
    if [day['date'] for day in plan['days']] != request.dates:
        raise ToolError('INVALID_PLAN','Itinerary does not cover exactly the requested dates.')
    amounts = plan['budget']['breakdown']
    total = sum(amounts.values())
    if any(type(v) is not int or v < 0 for v in amounts.values()):
        raise ToolError('INVALID_PLAN','Costs must be nonnegative whole EUR.')
    if total != plan['budget']['total_eur'] or total > request.budget_eur:
        raise ToolError('INVALID_PLAN','Budget check failed.')
    seen = set()
    for day in plan['days']:
        if len(day['activities']) > {'relaxed':1,'balanced':2,'busy':3}[request.pace]:
            raise ToolError('INVALID_PLAN','Pace limit exceeded.')
        if day['meals']['dietary'] != request.dietary:
            raise ToolError('INVALID_PLAN','Dietary preference not respected.')
        for activity in day['activities']:
            if activity['id'] in seen or activity['interest'] not in request.interests:
                raise ToolError('INVALID_PLAN','Repeated activity or mismatched interest.')
            if day['weather'] == 'rain' and not activity['indoor']:
                raise ToolError('INVALID_PLAN','Outdoor activity scheduled in rain.')
            seen.add(activity['id'])

