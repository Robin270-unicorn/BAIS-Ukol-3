"""Replay tool calls from recorded real-model runs; no LLM needed."""
import json
from pathlib import Path
from travel_agent.request import TripRequest
from travel_agent.tools import TravelTools
from travel_agent.schemas import RESULT_SCHEMA
from travel_agent.validation import validate


def verify(path):
    events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    assert [e['sequence'] for e in events] == list(range(1,len(events)+1)), 'Trace sequence gap'
    start, end = events[0],events[-1]
    assert start['event'] == 'run_start' and end['event'] == 'run_end', 'Incomplete trace'
    assert start['model']['provider'] in ('ollama','llama-cpp'), 'Not a real local-model trace'
    tools = TravelTools(TripRequest.parse(start['input']),start['injected_failures'])
    pending, actions, responses, used, errors, built = {},{},set(),set(),0,None
    for event in events:
        step = event.get('step')
        if event['event'] == 'model_response':
            raw = event['response']
            text = raw['message']['content'] if 'message' in raw else raw['choices'][0]['message']['content']
            actions[step] = json.loads(text)
            responses.add(step)
        elif event['event'] == 'action':
            assert actions[step] == event['action'], 'Action differs from the model response'
        elif event['event'] == 'tool_call':
            assert step in responses, 'Tool call without a model response'
            assert actions[step] == {'tool':event['name'],'arguments':event['arguments']}
            pending[step] = tools.execute(event['name'],event['arguments'])
            used.add(event['name'])
        elif event['event'] == 'tool_result':
            assert pending.pop(step) == event['result'], 'Tool result differs from replay'
            errors += int(not event['result']['ok'])
            if event['name'] == 'build_itinerary' and event['result']['ok']:
                built = event['result']['data']
    result = end['result']
    validate(result,RESULT_SCHEMA)
    assert not pending and result['status'] == 'success' and result['itinerary'] == built
    assert len(used) == 5, 'Expected all five tools in the submitted successful runs'
    budget = built['budget']
    print(f'{path.name}: OK; {len(responses)} model responses, {len(used)} tools, '
          f'{errors} tool error(s); EUR {budget["total_eur"]}/{budget["limit_eur"]}')
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths',nargs='*',type=Path)
    args = parser.parse_args()
    paths = args.paths or sorted((Path(__file__).resolve().parent/'traces').glob('*.jsonl'))
    if not paths:
        parser.error('No trace files found.')
    for path in paths:
        verify(path)
