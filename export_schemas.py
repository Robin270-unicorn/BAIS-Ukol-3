"""Export runtime schemas for inspection or external validation."""
import json
from pathlib import Path
from travel_agent.request import REQUEST_SCHEMA
from travel_agent.agent import action_schema
from travel_agent.schemas import RESULT_SCHEMA


if __name__ == '__main__':
    folder = Path(__file__).resolve().parent/'schemas'
    folder.mkdir(exist_ok=True)
    for name,schema in [('request',REQUEST_SCHEMA),('action',action_schema()),('result',RESULT_SCHEMA)]:
        schema = {'$schema':'https://json-schema.org/draft/2020-12/schema',**schema}
        (folder/f'{name}.schema.json').write_text(json.dumps(schema,indent=2)+'\n',encoding='utf-8')
    print('Exported request, action and result JSON schemas.')
