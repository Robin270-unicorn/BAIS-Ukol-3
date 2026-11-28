"""Local HTTP clients. Model decisions are constrained by an action JSON schema."""
import json
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


class ModelError(RuntimeError):
    pass


class LocalModel:
    def __init__(self, provider='ollama', model='qwen2.5:1.5b', base_url=None, timeout=60):
        self.provider, self.model, self.timeout = provider, model, timeout
        self.base_url = (base_url or ('http://127.0.0.1:11434' if provider == 'ollama'
                                    else 'http://127.0.0.1:8080')).rstrip('/')

    def metadata(self):
        return {'provider':self.provider,'model':self.model,'base_url':self.base_url,
                'temperature':0,'timeout_seconds':self.timeout}

    def decide(self, messages, schema, trace, step):
        if self.provider == 'ollama':
            endpoint = self.base_url + '/api/chat'
            payload = {'model':self.model,'messages':messages,'format':schema,'stream':False,
                       'options':{'temperature':0,'seed':42,'num_predict':512,'num_ctx':8192}}
        else:
            endpoint = self.base_url + '/v1/chat/completions'
            payload = {'model':self.model,'messages':messages,'stream':False,'temperature':0,
                       'seed':42,'max_tokens':512,
                       'response_format':{'type':'json_schema','json_schema':{
                           'name':'agent_action','strict':True,'schema':schema}}}
        trace.write('model_request',step=step,endpoint=endpoint,payload=payload)
        request = Request(endpoint,data=json.dumps(payload).encode('utf-8'),
                          headers={'Content-Type':'application/json'},method='POST')
        try:
            with urlopen(request,timeout=self.timeout) as response:
                raw = json.loads(response.read(2_000_000))
        except HTTPError as exc:
            raise ModelError(f'Local model server returned HTTP {exc.code}; check model name and structured-output support.') from exc
        except (URLError,TimeoutError,OSError,ValueError) as exc:
            raise ModelError('Cannot read a response from the local model. Start Ollama and pull the model, or check --base-url.') from exc
        trace.write('model_response',step=step,response=raw)
        try:
            content = raw['message']['content'] if self.provider == 'ollama' else raw['choices'][0]['message']['content']
        except (KeyError,IndexError,TypeError) as exc:
            raise ModelError('Unexpected local model API response shape.') from exc
        return json.loads(content)

