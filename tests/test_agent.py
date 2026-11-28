"""Domain and loop tests, independent of model availability."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from travel_agent.agent import Trace, run_agent, action_schema
from travel_agent.request import TripRequest
from travel_agent.tools import TravelTools, validate_plan, ToolError
from travel_agent.llm import ModelError

ROOT = Path(__file__).resolve().parent.parent


def sample(name='lisbon'):
    return json.loads((ROOT/'examples'/f'{name}.json').read_text(encoding='utf-8'))


def action(name, **args):
    return {'tool':name,'arguments':args}


def successful_actions():
    return [action('get_weather'),action('search_flights',max_price_eur=300),
            action('search_hotels',max_nightly_eur=100,supplier='primary'),
            action('search_activities',indoor_only=False),
            action('build_itinerary',flight_id='LIS-F1',hotel_id='LIS-H1',
                   activity_ids=['LIS-A1','LIS-A2','LIS-A3','LIS-A4','LIS-A5','LIS-A7'])]


class FakeModel:
    """Test double ONLY: production has no scripted/demo model fallback."""
    def __init__(self, actions):
        self.actions = iter(actions)
        self.calls = 0

    def metadata(self):
        return {'provider':'test-double'}

    def decide(self, messages, schema, trace, step):
        self.calls += 1
        value = next(self.actions)
        if isinstance(value,Exception):
            raise value
        return value


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.req = TripRequest.parse(sample())
        self.tools = TravelTools(self.req)

    def loaded(self):
        for item in successful_actions()[:-1]:
            result = self.tools.execute(item['tool'],item['arguments'])
            self.assertTrue(result['ok'],result)

    def test_plan_covers_dates_weather_pace_diet_and_exact_budget(self):
        self.loaded()
        plan = self.tools.execute(**{'name':'build_itinerary','arguments':successful_actions()[-1]['arguments']})['data']
        self.assertEqual([d['date'] for d in plan['days']],self.req.dates)
        # 185 flight + 130 lodging + 90 meals + 24 transport + 25 activities + 30 reserve.
        self.assertEqual(plan['budget']['total_eur'],484)
        self.assertEqual(plan['budget']['remaining_eur'],66)
        self.assertEqual(plan['budget']['breakdown']['lodging_eur'],130)
        self.assertEqual(plan['budget']['breakdown']['food_eur'],90)
        for day in plan['days']:
            self.assertLessEqual(len(day['activities']),2)
            self.assertEqual(day['meals']['dietary'],'vegetarian')
            if day['weather'] == 'rain':
                self.assertTrue(all(a['indoor'] for a in day['activities']))
        validate_plan(plan,self.req)

    def test_over_budget_is_an_error_not_a_successful_plan(self):
        data = sample()
        data['budget_eur'] = 200
        self.tools = TravelTools(TripRequest.parse(data))
        self.loaded()
        result = self.tools.execute('build_itinerary',successful_actions()[-1]['arguments'])
        self.assertEqual(result['error']['code'],'BUDGET_EXCEEDED')

    def test_fabricated_id_is_rejected(self):
        self.loaded()
        args = dict(successful_actions()[-1]['arguments'],hotel_id='invented')
        self.assertEqual(self.tools.execute('build_itinerary',args)['error']['code'],'BAD_INPUT')

    def test_planner_requires_all_observations(self):
        result = self.tools.execute('build_itinerary',successful_actions()[-1]['arguments'])
        self.assertEqual(len(result['error']['missing_tools']),4)

    def test_empty_lookup_gives_replanning_hint(self):
        result = self.tools.execute('search_hotels',{'max_nightly_eur':10,'supplier':'primary'})
        self.assertEqual(result['error']['code'],'NO_RESULTS')
        self.assertEqual(result['error']['minimum_nightly_eur'],65)

    def test_failed_supplier_stays_unavailable_and_schema_exposes_backup(self):
        tools = TravelTools(self.req,fail_once=['search_hotels'])
        args = {'max_nightly_eur':100,'supplier':'primary'}
        first = tools.execute('search_hotels',args)
        second = tools.execute('search_hotels',args)
        self.assertFalse(first['ok'])
        self.assertFalse(second['ok'])
        schema = action_schema({},[{'tool':'search_hotels',**first['error']}])
        hotel = next(c for c in schema['oneOf'] if c['properties']['tool']['const']=='search_hotels')
        self.assertEqual(hotel['properties']['arguments']['properties']['supplier']['enum'],['backup'])
        self.assertTrue(tools.execute('search_hotels',{**args,'supplier':'backup'})['ok'])

    def test_unknown_tool_and_invalid_arguments_are_bounded_errors(self):
        self.assertEqual(self.tools.execute('shell',{})['error']['code'],'UNKNOWN_TOOL')
        result = self.tools.execute('search_flights',{'max_price_eur':True})
        self.assertEqual(result['error']['code'],'BAD_INPUT')

    def test_tampered_plan_fails_domain_validation(self):
        self.loaded()
        plan = self.tools.execute('build_itinerary',successful_actions()[-1]['arguments'])['data']
        plan['budget']['total_eur'] = 1
        with self.assertRaises(ToolError):
            validate_plan(plan,self.req)

    def test_request_rejects_bad_dates_and_boolean_budget(self):
        for updates in [{'end_date':'2027-05-09'},{'start_date':'2027-02-30'},
                        {'budget_eur':True},{'dietary':'unsupported'}]:
            with self.subTest(updates=updates),self.assertRaises(ValueError):
                TripRequest.parse({**sample(),**updates})


class LoopTests(unittest.TestCase):
    def run_case(self, actions, data=None, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            trace = Trace(Path(directory)/'run.jsonl')
            model = FakeModel(actions)
            try:
                result = run_agent(sample() if data is None else data,model,trace,**kwargs)
            finally:
                trace.close()
            events = [json.loads(line) for line in trace.path.read_text(encoding='utf-8').splitlines()]
            return result,events,model

    def test_successful_run_uses_all_five_tools(self):
        result,events,_ = self.run_case(successful_actions())
        self.assertEqual(result['status'],'success')
        self.assertEqual(len({e['name'] for e in events if e['event']=='tool_call'}),5)
        self.assertEqual(events[-1]['event'],'run_end')

    def test_empty_supplier_observation_is_seen_then_backup_succeeds(self):
        actions = successful_actions()
        actions.insert(3,action('search_hotels',max_nightly_eur=100,supplier='backup'))
        result,events,_ = self.run_case(actions,fail_once=['search_hotels'])
        self.assertEqual(result['status'],'success')
        failed = [e for e in events if e['event']=='tool_result' and not e['result']['ok']]
        self.assertEqual(failed[0]['result']['error']['code'],'NO_RESULTS')

    def test_invalid_model_json_action_can_be_corrected(self):
        result,events,_ = self.run_case([{'tool':'shell','arguments':{}}]+successful_actions())
        self.assertEqual(result['status'],'success')
        self.assertTrue(any(e['event']=='action_error' for e in events))

    def test_missing_input_asks_without_contacting_model(self):
        result,_,model = self.run_case([],data={})
        self.assertEqual(result['status'],'needs_clarification')
        self.assertEqual(model.calls,0)

    def test_unsupported_city_can_ask_user_after_no_results(self):
        result,_,_ = self.run_case([action('get_weather'),action('ask_user',question='Choose Lisbon or Rome?')],data=sample('unsupported'))
        self.assertEqual(result['status'],'needs_clarification')

    def test_provider_failure_is_clean_terminal_output(self):
        result,_,_ = self.run_case([ModelError('offline')])
        self.assertEqual(result['status'],'error')
        self.assertEqual(result['code'],'MODEL_UNAVAILABLE')

    def test_step_limit_and_repeat_limit(self):
        repeat = action('search_flights',max_price_eur=1)
        result,_,_ = self.run_case([repeat]*4)
        self.assertEqual(result['code'],'REPEATED_ACTION')
        result,_,_ = self.run_case([action('get_weather')],max_steps=1)
        self.assertEqual(result['code'],'STEP_LIMIT')


if __name__ == '__main__':
    unittest.main()
