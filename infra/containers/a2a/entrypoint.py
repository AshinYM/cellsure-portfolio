#!/usr/bin/env python3
"""One AX image, one process per container: `entrypoint.py <service>` starts that service.

The container's settings come from the environment (ConfigMap/Secret). This script only picks
the module, fixes the bind address of the Agent-facing servers to loopback, and applies the
network settings (proxy bypass for loopback, corporate CA bundle) every Python HTTP client reads.
"""
import os
import signal
import sys

# service -> (python -m module, extra args). Modules are in ai-data/a2a. Ports: gateway 8780, mcp-agent 8765,
# mcp-intranet 8766, notify-mcp 8767, planner-agent 8790, dept-agent 8791; the last three services open none.
SERVICES = {
    'gateway': ('cellsure_ax.gateway', []),
    'mcp-agent': ('cellsure_ax.mcp_server', ['--host', '127.0.0.1', '--port', '8765']),
    'mcp-intranet': ('cellsure_ax.mcp_server', None),
    'notify-mcp': ('cellsure_ax.notify_mcp', ['--host', '127.0.0.1', '--port', '8767']),
    'planner-agent': ('cellsure_ax.planner_agent', []),
    'dept-agent': ('cellsure_ax.dept_agent', []),
    'notify-relay': ('cellsure_ax.notify_relay', []),
    'proposal-events': ('cellsure_ax.proposal_events', []),
    'run-worker': ('cellsure_ax.agent_runs', []),
    # One-shot (Kubernetes Job): builds var/pseudonym_terms.json, which the gateway needs before it starts.
    'pseudonym-build': ('cellsure_ax.pseudonym', None),
    # CELL-227 analysis server (8088, /explanation-audits and /monthly-causes). A flat module in ai-data/analysis.
    'explanation-audit': ('explanation_audit_service', []),
}
# Services whose module lives in ai-data/analysis (flat imports) and that also import cellsure_ax from /app.
ANALYSIS_SERVICES = {'explanation-audit'}
APP_ROOT = '/app'
# Services that idle (healthy, doing nothing) until the named setting is "true", e.g. while the IdP is undecided.
OPTIONAL = {'mcp-intranet': 'AX_MCP_INTRANET_ENABLED'}
LOOPBACK_NO_PROXY = ('127.0.0.1', 'localhost', '::1')


def intranet_args(env):
    if env.get('AX_MCP_AUTH') != 'oidc':
        raise SystemExit('mcp-intranet requires AX_MCP_AUTH=oidc (dev auth must not leave loopback).')
    port = env.get('AX_MCP_INTRANET_PORT', '8766')
    if not port.isdigit() or not 0 < int(port) < 65536:
        raise SystemExit(f'AX_MCP_INTRANET_PORT must be a TCP port, got {port!r}.')
    return ['--host', env.get('AX_MCP_INTRANET_HOST', '0.0.0.0'), '--port', port]


def pseudonym_args(env):
    user = env.get('AX_BOOTSTRAP_USER_ID', '')
    if not user.isdigit():
        raise SystemExit('pseudonym-build requires AX_BOOTSTRAP_USER_ID (numeric CellSure user who can list /users).')
    return ['build', '--user', user]


def network_env(env):
    """Return env updates for proxy bypass and CA trust; never overwrite unrelated settings."""
    updates = {}
    if env.get('HTTPS_PROXY') or env.get('HTTP_PROXY') or env.get('https_proxy') or env.get('http_proxy'):
        current = [h for h in (env.get('NO_PROXY') or env.get('no_proxy') or '').split(',') if h]
        merged = ','.join(current + [h for h in LOOPBACK_NO_PROXY if h not in current])
        updates.update(NO_PROXY=merged, no_proxy=merged)
    bundle = env.get('AX_CA_BUNDLE')
    if bundle and os.path.isfile(bundle):
        updates.update(SSL_CERT_FILE=bundle, REQUESTS_CA_BUNDLE=bundle, CURL_CA_BUNDLE=bundle)
    elif bundle:
        print(f'AX_CA_BUNDLE {bundle} not found; using the image trust store.', file=sys.stderr)
    return updates


def build_command(service, env):
    if service not in SERVICES:
        raise SystemExit(f'Unknown service {service!r}. Choose one of: {", ".join(sorted(SERVICES))}')
    module, args = SERVICES[service]
    if args is None:
        args = (intranet_args if service == 'mcp-intranet' else pseudonym_args)(env)
    return ['-m', module, *args], {**env, **network_env(env), **analysis_env(service, env)}


def analysis_env(service, env):
    """Put ai-data/analysis (AX_ANALYSIS_PATH, set by the image) and /app (cellsure_ax) on the import path."""
    if service not in ANALYSIS_SERVICES:
        return {}
    path = env.get('AX_ANALYSIS_PATH')
    if not path:
        raise SystemExit(f'{service} requires AX_ANALYSIS_PATH (the image sets /app/analysis).')
    return {'PYTHONPATH': f'{path}:{APP_ROOT}'}


def idle():
    while True:
        signal.pause()


def main(argv, env, exec_fn=os.execve, idle_fn=idle):
    if len(argv) != 1:
        raise SystemExit(f'usage: entrypoint.py <{"|".join(sorted(SERVICES))}>')
    switch = OPTIONAL.get(argv[0])
    if switch and env.get(switch) != 'true':
        print(f'{argv[0]} is disabled ({switch}!=true); idling.', file=sys.stderr, flush=True)
        return idle_fn()
    python_args, new_env = build_command(argv[0], env)
    exec_fn(sys.executable, [sys.executable, *python_args], new_env)


if __name__ == '__main__':
    main(sys.argv[1:], dict(os.environ))
