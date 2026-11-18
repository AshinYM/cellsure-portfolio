#!/usr/bin/env python3
"""Emit durable deployment problem/recovery events; external delivery is explicit opt-in."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def scope_for(report):
    return report['context'] + '/' + report['namespace']


def pod_checks(signals, previous):
    previous_counts = {s['uid']: s['restarts'] for s in previous or []}
    checks = []
    for service in ['frontend', 'backend']:
        current = [s for s in signals or [] if s.get('service') == service]
        new_restart = any(s['uid'] in previous_counts and s['restarts'] > previous_counts[s['uid']]
                          for s in current)
        new_oom = any(s['oom_killed'] and s['restarts'] > previous_counts.get(s['uid'], -1)
                      for s in current)
        for name, bad in [('restarts', new_restart), ('oom', new_oom)]:
            state = ('FAIL' if bad else 'PASS') if current else 'UNKNOWN'
            checks.append({'name': service + '-' + name, 'state': state})
    return checks


def evaluate(report, previous):
    scope = scope_for(report)
    if previous and (previous.get('cellsure_ops_watch') != 1 or previous.get('scope') != scope):
        raise ValueError('Existing state is not owned by this monitor scope.')
    old = previous.get('checks', {}) if previous else {}
    previous_signals = previous.get('pod_signals') if previous else None
    extra = pod_checks(report['pod_signals'], previous_signals) if 'pod_signals' in report else []
    states, events = {}, []
    for item in [*report['checks'], *extra]:
        name, state = item['name'], item['state']
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,120}', name) or state not in {'PASS', 'FAIL', 'UNKNOWN'}:
            raise ValueError('Invalid sanitized deployment check.')
        if name in states:
            raise ValueError('Duplicate check name.')
        states[name] = state
        if old.get(name) == state or (name not in old and state == 'PASS'):
            continue
        key = json.dumps([scope, previous.get('at') if previous else None,
                          name, old.get(name), state])
        events.append({'id': hashlib.sha256(key.encode()).hexdigest(),
                       'at': report['at'], 'scope': scope, 'check': name,
                       'state': state, 'type': 'recovered' if state == 'PASS' else 'problem'})
    return {'events': events, 'state': {'cellsure_ops_watch': 1,
            'scope': scope, 'at': report['at'], 'checks': states,
            'pod_signals': report.get('pod_signals') if report.get('pod_signals') is not None
                           else previous_signals}}


def load_state(path):
    if path.is_symlink():
        raise ValueError('State symlinks are not allowed.')
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text())
        if not isinstance(state, dict) or state.get('cellsure_ops_watch') != 1:
            raise ValueError('Unrelated state file.')
        return state
    except (ValueError, OSError) as error:
        raise ValueError('Cannot read an owned monitor state file.') from error


def save_state(path, state):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent,
                                     prefix='.cellsure-watch-', delete=False) as out:
        temporary = Path(out.name)
        json.dump(state, out)
        out.write('\n')
    try:
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def stdout_event(event):
    print(json.dumps(event, ensure_ascii=False), flush=True)
    return True


def latency_checks(checks, limit):
    if limit is None:
        return []
    result = []
    for item in checks:
        if item['name'] not in {'frontend-http', 'api-auth', 'backend-readiness'}:
            continue
        elapsed = item.get('elapsed_ms')
        state = 'UNKNOWN'
        if item['state'] == 'PASS' and isinstance(elapsed, (int, float)):
            state = 'FAIL' if elapsed > limit else 'PASS'
        result.append({'name': item['name'] + '-latency', 'state': state})
    return result


def cycle(report, path, sink=stdout_event):
    previous = load_state(path)
    result = evaluate(report, previous)
    for event in result['events']:
        if not sink(event):
            return {'delivery_ok': False, 'events': result['events']}
    save_state(path, result['state'])
    return {'delivery_ok': True, 'events': result['events']}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def webhook_sink(environment_name):
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,100}', environment_name):
        raise ValueError('Use an environment variable name for the webhook URL.')
    url = os.environ.get(environment_name, '')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('Webhook requires an HTTPS URL without user credentials or fragments.')
    def send(event):
        request = Request(url, data=json.dumps(event).encode(),
                          headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with build_opener(NoRedirect).open(request, timeout=10) as response:
                return 200 <= response.status < 300
        except (OSError, URLError, ValueError):
            return False
    return send


def main():
    import deployment_check
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--watch', action='store_true', help='Run continuously in the foreground.')
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--latency-ms', type=int, help='Optional team-defined per-probe threshold.')
    parser.add_argument('--webhook-env', help='Explicit delivery opt-in; otherwise JSON events go to stdout only.')
    args, remaining = parser.parse_known_args()
    _, check_args = deployment_check.arguments(remaining)
    excluded = set()
    if not (check_args.argo_app and check_args.gitops_revision):
        excluded.add('argocd')
    if not check_args.readiness_path:
        excluded.add('backend-readiness')
    if not 10 <= args.interval <= 3600:
        parser.error('Interval must be between 10 and 3600 seconds.')
    if args.latency_ms is not None and args.latency_ms <= 0:
        parser.error('Latency threshold must be positive.')
    try:
        sink = webhook_sink(args.webhook_env) if args.webhook_env else stdout_event
        while True:
            report = deployment_check.observe(check_args)
            report['checks'] = [c for c in report['checks'] if c['name'] not in excluded]
            report['checks'] += latency_checks(report['checks'], args.latency_ms)
            result = cycle(report, args.state, sink)
            if not result['delivery_ok']:
                print('{"monitor":"delivery_unavailable","state_advanced":false}', flush=True)
            if not args.watch:
                return 0 if result['delivery_ok'] else 2
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    except (ValueError, OSError):
        parser.exit(2, 'Monitor input/state unavailable; no raw diagnostics or webhook URL printed.\n')


if __name__ == '__main__':
    raise SystemExit(main())
