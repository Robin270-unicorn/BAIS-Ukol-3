"""CLI: python plan.py examples/lisbon.json --output results/lisbon.json"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from travel_agent.agent import Trace, run_agent
from travel_agent.llm import LocalModel


def main():
    parser = argparse.ArgumentParser(description='Homework 3: local LLM travel agent with simulated travel tools.')
    parser.add_argument('input',type=Path,help='Trip request JSON file')
    parser.add_argument('--provider',choices=['ollama','llama-cpp'],default='ollama')
    parser.add_argument('--model',default='qwen2.5:1.5b')
    parser.add_argument('--base-url',help='Local server root URL, without /api/chat or /v1')
    parser.add_argument('--timeout',type=int,default=60,help='Per model request, seconds (1-300)')
    parser.add_argument('--max-steps',type=int,default=16,help='Model decisions (1-30)')
    parser.add_argument('--trace',type=Path,help='New JSONL trace file; existing paths are refused')
    parser.add_argument('--output',type=Path,help='Save the final JSON result')
    parser.add_argument('--fail-once',choices=['search_hotels'],help='Inject one empty supplier result to demonstrate replanning')
    args = parser.parse_args()
    if not 1 <= args.max_steps <= 30 or not 1 <= args.timeout <= 300:
        parser.error('max-steps must be 1-30 and timeout must be 1-300')
    trace = None
    try:
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
        trace_path = args.trace or Path('results') / (datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.jsonl')
        if args.output and args.output.resolve() in (trace_path.resolve(),args.input.resolve()):
            raise ValueError('--output must differ from the input and trace paths')
        trace = Trace(trace_path)
        model = LocalModel(args.provider,args.model,args.base_url,args.timeout)
        result = run_agent(data,model,trace,args.max_steps,[args.fail_once] if args.fail_once else [])
        rendered = json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(rendered+'\n',encoding='utf-8')
        print(rendered)
        print(f'Trace: {trace_path}',file=sys.stderr)
        return {'success':0,'needs_clarification':2,'error':1}[result['status']]
    except (OSError,ValueError) as exc:
        print(f'Error: {exc}',file=sys.stderr)
        return 1
    finally:
        if trace:
            trace.close()


if __name__ == '__main__':
    sys.exit(main())
