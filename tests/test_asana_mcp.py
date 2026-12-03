"""Offline tests for the read-only Asana MCP spike adapter.

Every test uses an injected fake transport; nothing here touches the
network or a real workspace. Live-connection proof is recorded separately
in docs/ASANA_MCP_SPIKE.md.
"""
import base64
import hashlib
import json
import unittest
import urllib.parse

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asana_mcp
from asana_mcp import (
    AsanaMcpClient,
    McpError,
    OAuthError,
    WriteToolBlocked,
    build_authorization_url,
    exchange_code_for_token,
    generate_pkce_pair,
    refresh_access_token,
    task_to_account_record,
    unwrap_data,
)


class FakeTransport:
    """Records requests and replays canned (status, headers, body) responses."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, headers, body):
        self.requests.append((url, headers, body))
        if not self.responses:
            raise AssertionError('Unexpected HTTP call; no canned response left')
        return self.responses.pop(0)


def json_response(message, status=200):
    return status, {'Content-Type': 'application/json'}, json.dumps(message).encode()


def sse_response(messages, status=200):
    events = ''.join(f'data: {json.dumps(m)}\n\n' for m in messages)
    return status, {'Content-Type': 'text/event-stream'}, events.encode()


class PkceTests(unittest.TestCase):
    def test_challenge_is_sha256_of_verifier(self):
        verifier, challenge = generate_pkce_pair()
        expected = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(challenge, expected)
        self.assertNotEqual(verifier, challenge)

    def test_pairs_are_unique(self):
        self.assertNotEqual(generate_pkce_pair(), generate_pkce_pair())


class AuthorizationUrlTests(unittest.TestCase):
    def test_url_carries_resource_and_pkce_params(self):
        url = build_authorization_url('client-1', 'http://localhost:8080/callback',
                                      'state-1', 'challenge-1')
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertTrue(url.startswith(asana_mcp.AUTHORIZATION_URL))
        self.assertEqual(params['client_id'], ['client-1'])
        self.assertEqual(params['resource'], [asana_mcp.MCP_RESOURCE])
        self.assertEqual(params['code_challenge'], ['challenge-1'])
        self.assertEqual(params['code_challenge_method'], ['S256'])
        self.assertEqual(params['response_type'], ['code'])


class TokenExchangeTests(unittest.TestCase):
    def test_exchange_posts_code_and_verifier(self):
        transport = FakeTransport([json_response({'access_token': 'tok', 'refresh_token': 'ref'})])
        result = exchange_code_for_token('cid', 'secret', 'http://localhost:8080/callback',
                                         'code-1', 'verifier-1', transport=transport)
        self.assertEqual(result['access_token'], 'tok')
        url, _headers, body = transport.requests[0]
        self.assertEqual(url, asana_mcp.TOKEN_URL)
        fields = urllib.parse.parse_qs(body.decode())
        self.assertEqual(fields['grant_type'], ['authorization_code'])
        self.assertEqual(fields['code'], ['code-1'])
        self.assertEqual(fields['code_verifier'], ['verifier-1'])

    def test_refresh_uses_refresh_grant(self):
        transport = FakeTransport([json_response({'access_token': 'tok2'})])
        refresh_access_token('cid', 'secret', 'ref-1', transport=transport)
        fields = urllib.parse.parse_qs(transport.requests[0][2].decode())
        self.assertEqual(fields['grant_type'], ['refresh_token'])
        self.assertEqual(fields['refresh_token'], ['ref-1'])

    def test_error_response_raises(self):
        transport = FakeTransport([json_response({'error': 'invalid_grant'}, status=400)])
        with self.assertRaises(OAuthError):
            exchange_code_for_token('cid', 'secret', 'uri', 'code', 'ver', transport=transport)


def handshake_responses(tools):
    return [
        json_response({'jsonrpc': '2.0', 'id': 1,
                       'result': {'protocolVersion': asana_mcp.PROTOCOL_VERSION,
                                  'serverInfo': {'name': 'asana'}}}),
        json_response({}, status=202),
        json_response({'jsonrpc': '2.0', 'id': 2,
                       'result': {'tools': [{'name': name} for name in tools]}}),
    ]


class ClientProtocolTests(unittest.TestCase):
    def test_initialize_and_list_tools(self):
        transport = FakeTransport(handshake_responses(['get_task', 'create_task']))
        client = AsanaMcpClient('token', transport=transport)
        session = client.open_read_only_session()
        self.assertEqual(session.read_tools_usable, ['get_task'])
        self.assertEqual(session.unrecognized_tools, ['create_task'])
        # Authorization header on every request, including the notification.
        for _url, headers, _body in transport.requests:
            self.assertEqual(headers['Authorization'], 'Bearer token')

    def test_sse_stream_response_is_parsed(self):
        replies = [
            {'jsonrpc': '2.0', 'method': 'notifications/progress', 'params': {}},
            {'jsonrpc': '2.0', 'id': 1, 'result': {'protocolVersion': '2025-06-18'}},
        ]
        transport = FakeTransport([sse_response(replies), json_response({}, status=202)])
        client = AsanaMcpClient('token', transport=transport)
        result = client.initialize()
        self.assertEqual(result['protocolVersion'], '2025-06-18')

    def test_json_rpc_error_raises(self):
        transport = FakeTransport([
            json_response({'jsonrpc': '2.0', 'id': 1,
                           'error': {'code': -32601, 'message': 'Method not found'}}),
        ])
        client = AsanaMcpClient('token', transport=transport)
        with self.assertRaises(McpError):
            client.initialize()

    def test_http_failure_raises(self):
        transport = FakeTransport([(401, {'Content-Type': 'application/json'}, b'{}')])
        client = AsanaMcpClient('token', transport=transport)
        with self.assertRaises(McpError):
            client.initialize()


class ReadOnlyGuardTests(unittest.TestCase):
    def test_write_tool_is_blocked_before_any_http(self):
        transport = FakeTransport([])
        client = AsanaMcpClient('token', transport=transport)
        for write_tool in ('create_task', 'update_task', 'delete_task',
                           'create_project', 'add_comment'):
            with self.assertRaises(WriteToolBlocked):
                client.call_tool(write_tool, {})
        self.assertEqual(transport.requests, [])

    def test_unrecognized_tool_is_blocked_by_default(self):
        transport = FakeTransport([])
        client = AsanaMcpClient('token', transport=transport)
        with self.assertRaises(WriteToolBlocked):
            client.call_tool('some_future_tool', {})

    def test_read_tool_passes_arguments(self):
        payload = {'gid': '123', 'name': 'Task', 'custom_fields': []}
        responses = handshake_responses(['get_task']) + [
            json_response({'jsonrpc': '2.0', 'id': 3,
                           'result': {'content': [{'type': 'text',
                                                   'text': json.dumps(payload)}]}}),
        ]
        transport = FakeTransport(responses)
        client = AsanaMcpClient('token', transport=transport)
        client.open_read_only_session()
        result = client.read_tool_json('get_task', {'task_id': '123'})
        self.assertEqual(result['gid'], '123')
        call_body = json.loads(transport.requests[-1][2].decode())
        self.assertEqual(call_body['method'], 'tools/call')
        self.assertEqual(call_body['params']['name'], 'get_task')
        self.assertEqual(call_body['params']['arguments'], {'task_id': '123'})


class UnwrapDataTests(unittest.TestCase):
    def test_envelope_is_unwrapped(self):
        self.assertEqual(unwrap_data({'data': {'gid': '1'}}), {'gid': '1'})

    def test_list_envelope_is_left_to_caller(self):
        payload = {'data': [{'gid': '1'}]}
        self.assertIs(unwrap_data(payload), payload)

    def test_plain_payload_passes_through(self):
        payload = {'gid': '1'}
        self.assertIs(unwrap_data(payload), payload)


class TaskMappingTests(unittest.TestCase):
    def test_maps_custom_fields_with_display_values(self):
        task = {
            'gid': 'task-1',
            'name': 'Acme quarterly review',
            'custom_fields': [
                {'gid': 'cf-1', 'name': 'health', 'display_value': 'green'},
                {'gid': 'cf-2', 'name': 'renewal date', 'display_value': None},
                {'gid': 'cf-3', 'name': 'notes', 'display_value': ''},
            ],
        }
        record = task_to_account_record(task, account_id='account-1', period='2030-Q1')
        self.assertEqual(record['gid'], 'task-1')
        self.assertEqual(record['account_id'], 'account-1')
        self.assertEqual(record['period'], '2030-Q1')
        self.assertEqual(record['custom_fields'],
                         {'health': 'green', 'renewal date': None, 'notes': None})

    def test_missing_gid_is_rejected(self):
        with self.assertRaises(ValueError):
            task_to_account_record({'name': 'no identity'}, 'account-1', '2030-Q1')

    def test_mapped_records_feed_the_review_queue(self):
        import workflow
        task = {'gid': 'task-1', 'name': 'Review',
                'custom_fields': [{'name': 'health', 'display_value': None}]}
        record = task_to_account_record(task, 'account-1', '2030-Q1')
        queue = workflow.TeammateReviewQueue([record])
        self.assertIn('task-1', queue.tasks)


if __name__ == '__main__':
    unittest.main()
