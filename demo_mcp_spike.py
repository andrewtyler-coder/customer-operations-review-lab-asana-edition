"""Live read-only spike against Asana's hosted MCP server.

Usage:
    ASANA_MCP_ACCESS_TOKEN=... python3 demo_mcp_spike.py
    python3 demo_mcp_spike.py --selftest

With a token, the script opens a session on https://mcp.asana.com/v2/mcp,
lists the tools the server exposed, reads the caller's own tasks, and maps
one task into the local account-record contract. Output is counts and
structural facts only: no task names, field values, or workspace content
are printed, so the run can be quoted in the spike report without leaking
workspace data.

--selftest runs the same mapping path against a canned in-memory MCP
server, so the entry point is runnable with no credentials and no network.
It proves the client mechanics, not a live connection.
"""
import json
import os
import sys

import asana_mcp
from asana_mcp import AsanaMcpClient, task_to_account_record, unwrap_data


def fake_server_transport(_url, _headers, body):
    """Minimal in-memory MCP server: one task with one custom field."""
    message = json.loads(body.decode())
    if 'id' not in message:
        return 202, {'Content-Type': 'application/json'}, b'{}'
    method = message['method']
    if method == 'initialize':
        result = {'protocolVersion': asana_mcp.PROTOCOL_VERSION,
                  'serverInfo': {'name': 'selftest-double'}}
    elif method == 'tools/list':
        result = {'tools': [{'name': 'get_my_tasks'}, {'name': 'get_task'},
                            {'name': 'create_task'}]}
    elif method == 'tools/call' and message['params']['name'] == 'get_my_tasks':
        result = {'content': [{'type': 'text', 'text': json.dumps({
            'data': [{'gid': 'selftest-task-1'}]})}]}
    elif method == 'tools/call' and message['params']['name'] == 'get_task':
        result = {'content': [{'type': 'text', 'text': json.dumps({
            'gid': 'selftest-task-1',
            'name': 'Selftest review task',
            'custom_fields': [
                {'gid': 'cf-1', 'name': 'health', 'display_value': 'green'},
                {'gid': 'cf-2', 'name': 'renewal date', 'display_value': None},
            ]})}]}
    else:
        return 200, {'Content-Type': 'application/json'}, json.dumps(
            {'jsonrpc': '2.0', 'id': message['id'],
             'error': {'code': -32601, 'message': f'unsupported: {method}'}}).encode()
    return 200, {'Content-Type': 'application/json'}, json.dumps(
        {'jsonrpc': '2.0', 'id': message['id'], 'result': result}).encode()


def run_spike(client, label):
    session = client.open_read_only_session()
    print(f'[{label}] server: {session.server}')
    print(f'[{label}] tools exposed: {len(session.available_tools)}; '
          f'usable read tools: {len(session.read_tools_usable)}; '
          f'unrecognized (stay blocked): {len(session.unrecognized_tools)}')
    listing = client.read_tool_json('get_my_tasks', {'completed_since': 'now'})
    tasks = listing.get('data') or listing.get('tasks') or []
    print(f'[{label}] tasks returned: {len(tasks)}')
    if not tasks:
        print(f'[{label}] no tasks to map; proof stops at listing')
        return
    gid = tasks[0]['gid']
    task = unwrap_data(client.read_tool_json('get_task', {'task_id': gid}))
    record = task_to_account_record(task, account_id='spike-account', period='spike')
    filled = sum(1 for value in record['custom_fields'].values() if value)
    print(f'[{label}] mapped one task: gid present={bool(record["gid"])}; '
          f'custom fields={len(record["custom_fields"])} ({filled} with values)')


def main():
    if '--selftest' in sys.argv:
        run_spike(AsanaMcpClient('selftest-token', transport=fake_server_transport),
                  'selftest')
        return
    token = os.environ.get('ASANA_MCP_ACCESS_TOKEN')
    if not token:
        raise SystemExit('Set ASANA_MCP_ACCESS_TOKEN, or run with --selftest')
    run_spike(AsanaMcpClient(token), 'live')


if __name__ == '__main__':
    main()
