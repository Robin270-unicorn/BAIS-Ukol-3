"""Check both local API protocols without network or model downloads."""
import json
import unittest
from unittest.mock import patch
from travel_agent.llm import LocalModel, ModelError


class MemoryTrace:
    def __init__(self):
        self.events = []

    def write(self,event,**data):
        self.events.append((event,data))


class Response:
    def __init__(self,data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def read(self,*args):
        return json.dumps(self.data).encode()


class ModelProtocolTests(unittest.TestCase):
    def test_ollama_schema_and_response_are_used(self):
        trace = MemoryTrace()
        decision = {'tool':'get_weather','arguments':{}}
        schema = {'type':'object'}
        with patch('travel_agent.llm.urlopen',return_value=Response({'message':{'content':json.dumps(decision)}})) as send:
            answer = LocalModel().decide([],schema,trace,1)
        payload = json.loads(send.call_args.args[0].data)
        self.assertEqual(payload['format'],schema)
        self.assertFalse(payload['stream'])
        self.assertEqual(answer,decision)
        self.assertEqual([e[0] for e in trace.events],['model_request','model_response'])

    def test_llama_cpp_schema_and_response_are_used(self):
        decision = {'tool':'get_weather','arguments':{}}
        with patch('travel_agent.llm.urlopen',return_value=Response({'choices':[{'message':{'content':json.dumps(decision)}}]})) as send:
            answer = LocalModel(provider='llama-cpp').decide([],{'type':'object'},MemoryTrace(),1)
        request = send.call_args.args[0]
        self.assertTrue(request.full_url.endswith('/v1/chat/completions'))
        self.assertEqual(json.loads(request.data)['response_format']['type'],'json_schema')
        self.assertEqual(answer,decision)

    def test_unexpected_response_shape_is_a_model_error(self):
        with patch('travel_agent.llm.urlopen',return_value=Response({})),self.assertRaises(ModelError):
            LocalModel().decide([],{},MemoryTrace(),1)

    def test_invalid_model_json_is_reported_for_loop_repair(self):
        with patch('travel_agent.llm.urlopen',return_value=Response({'message':{'content':'not JSON'}})),self.assertRaises(ValueError):
            LocalModel().decide([],{},MemoryTrace(),1)
