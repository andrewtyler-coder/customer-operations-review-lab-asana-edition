"""Read-only spike adapter from the review queue to Asana's hosted MCP server.

Implements the minimum of the Model Context Protocol (Streamable HTTP
transport) needed to read account tasks and custom fields from
https://mcp.asana.com/v2/mcp with an OAuth access token.

Scope discipline is structural, not by convention: the client refuses any
tool that is not on an explicit read allowlist before any HTTP request is
made, so this module cannot mutate a workspace even if asked to. Write
adapters are out of scope for the spike; see docs/PORTABILITY.md for the
acceptance checklist a write adapter would still have to pass.

Authentication follows Asana's published integration guide: a pre-registered
MCP app (developer console), the standard OAuth code flow with PKCE, and the
`resource` parameter pinning the token to the MCP server. Tokens issued for
MCP apps work only with the MCP server, not with the REST API. Dynamic
client registration is not supported by Asana's V2 server.
"""
from dataclasses import dataclass
import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request

AUTHORIZATION_URL = 'https://app.asana.com/-/oauth_authorize'
TOKEN_URL = 'https://app.asana.com/-/oauth_token'
DEFAULT_SERVER_URL = 'https://mcp.asana.com/v2/mcp'
MCP_RESOURCE = 'https://mcp.asana.com/v2'
PROTECTED_RESOURCE_METADATA = 'https://mcp.asana.com/v2/.well-known/oauth-protected-resource'
PROTOCOL_VERSION = '2025-06-18'

# Tools observed in Asana's MCP Tools Reference (2026-11) that only read.
# Anything not listed here is refused by default; a live tools/list may
# expose additional read tools, which stay blocked until a human reviews
# and extends this list.
READ_ONLY_TOOLS = frozenset({
    'search_objects',
    'search_tasks',
    'get_task',
    'get_tasks',
    'get_my_tasks',
    'get_task_stories',
    'get_notifications',
    'get_project',
    'get_projects',
})


class OAuthError(Exception):
    """The authorization server rejected a token request."""


class McpError(Exception):
    """The MCP server returned a JSON-RPC error or an unreadable response."""


class WriteToolBlocked(ValueError):
    """A caller asked for a tool that is not on the read-only allowlist."""


def generate_pkce_pair():
    """Return (code_verifier, code_challenge) for an S256 PKCE flow."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode()
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


def build_authorization_url(client_id, redirect_uri, state, code_challenge,
                            resource=MCP_RESOURCE):
    """Build the user-consent URL. The resource parameter pins the resulting
    token to the MCP server, per Asana's integration guide."""
    params = {
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'resource': resource,
        'state': state,
        'code_challenge': code_challenge,
        'code_challenge_method': 'S256',
    }
    return AUTHORIZATION_URL + '?' + urllib.parse.urlencode(params)


def _form_post(url, fields, transport):
    body = urllib.parse.urlencode(fields).encode()
    status, _headers, payload = transport(url, {
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
    }, body)
    try:
        data = json.loads(payload.decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise OAuthError(f'Non-JSON token response (HTTP {status})') from exc
    if status != 200 or 'access_token' not in data:
        raise OAuthError(f'Token request failed (HTTP {status}): '
                         f'{data.get("error", "no access_token in response")}')
    return data


def exchange_code_for_token(client_id, client_secret, redirect_uri, code,
                            code_verifier, transport=None):
    """Exchange an authorization code for an MCP-scoped access token.
    Access tokens expire after one hour; keep the refresh token."""
    transport = transport or _urllib_transport
    return _form_post(TOKEN_URL, {
        'grant_type': 'authorization_code',
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': redirect_uri,
        'code': code,
        'code_verifier': code_verifier,
    }, transport)


def refresh_access_token(client_id, client_secret, refresh_token, transport=None):
    transport = transport or _urllib_transport
    return _form_post(TOKEN_URL, {
        'grant_type': 'refresh_token',
        'client_id': client_id,
        'client_secret': client_secret,
        'refresh_token': refresh_token,
    }, transport)


def _urllib_transport(url, headers, body):
    """Real HTTP transport. Tests inject their own so nothing here needs
    the network. Returns (status, headers, body_bytes)."""
    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()


def _parse_stream_body(content_type, payload):
    """Parse a Streamable HTTP response body: either one JSON document or an
    SSE stream whose data lines carry JSON-RPC messages. Returns a list of
    decoded messages."""
    text = payload.decode()
    if 'text/event-stream' not in (content_type or ''):
        try:
            return [json.loads(text)]
        except ValueError as exc:
            raise McpError('Non-JSON MCP response') from exc
    messages = []
    data_lines = []
    for line in text.splitlines():
        if line.startswith('data:'):
            data_lines.append(line[len('data:'):].strip())
        elif line.strip() == '':
            if data_lines:
                messages.append(json.loads('\n'.join(data_lines)))
                data_lines = []
    if data_lines:
        messages.append(json.loads('\n'.join(data_lines)))
    return messages


@dataclass
class ToolSession:
    """What a live session actually exposed, for the spike record."""
    server: str
    protocol_version: str
    available_tools: list
    read_tools_usable: list
    unrecognized_tools: list


class AsanaMcpClient:
    """Minimal read-only MCP client for Asana's V2 server.

    The client speaks JSON-RPC 2.0 over the Streamable HTTP transport. It
    exposes only read operations; call_tool raises WriteToolBlocked for any
    tool name outside READ_ONLY_TOOLS before a request is sent.
    """

    def __init__(self, access_token, server_url=DEFAULT_SERVER_URL, transport=None):
        self.server_url = server_url
        self.access_token = access_token
        self.transport = transport or _urllib_transport
        self._next_id = 0

    def _rpc(self, method, params=None):
        self._next_id += 1
        message = {'jsonrpc': '2.0', 'id': self._next_id, 'method': method}
        if params is not None:
            message['params'] = params
        status, headers, payload = self.transport(self.server_url, {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        }, json.dumps(message).encode())
        if status != 200:
            raise McpError(f'MCP request failed (HTTP {status})')
        for reply in _parse_stream_body(headers.get('Content-Type', ''), payload):
            if reply.get('id') == message['id']:
                if 'error' in reply:
                    raise McpError(f"JSON-RPC error {reply['error'].get('code')}: "
                                   f"{reply['error'].get('message')}")
                return reply.get('result', {})
        raise McpError('No JSON-RPC response matched the request id')

    def _notify(self, method):
        message = {'jsonrpc': '2.0', 'method': method}
        self.transport(self.server_url, {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        }, json.dumps(message).encode())

    def initialize(self):
        result = self._rpc('initialize', {
            'protocolVersion': PROTOCOL_VERSION,
            'capabilities': {},
            'clientInfo': {'name': 'customer-operations-review-lab-spike',
                           'version': '0.1.0'},
        })
        self._notify('notifications/initialized')
        return result

    def list_tools(self):
        return self._rpc('tools/list').get('tools', [])

    def open_read_only_session(self):
        """Initialize and return a ToolSession describing what the server
        exposed, splitting the tool list into usable reads and names this
        adapter does not recognize (which stay blocked)."""
        self.initialize()
        tools = self.list_tools()
        names = sorted(tool.get('name', '') for tool in tools)
        return ToolSession(
            server=self.server_url,
            protocol_version=PROTOCOL_VERSION,
            available_tools=names,
            read_tools_usable=[name for name in names if name in READ_ONLY_TOOLS],
            unrecognized_tools=[name for name in names if name not in READ_ONLY_TOOLS],
        )

    def call_tool(self, name, arguments=None):
        if name not in READ_ONLY_TOOLS:
            raise WriteToolBlocked(
                f'{name!r} is not on the read-only allowlist; this spike '
                'adapter never calls write tools')
        return self._rpc('tools/call', {'name': name, 'arguments': arguments or {}})

    def read_tool_json(self, name, arguments=None):
        """Call a read tool and decode its first text content block as JSON.
        Asana's MCP tools return structured payloads as text content."""
        result = self.call_tool(name, arguments)
        for block in result.get('content', []):
            if block.get('type') == 'text':
                try:
                    return json.loads(block.get('text', ''))
                except ValueError:
                    return {'raw_text': block.get('text', '')}
        return result


def unwrap_data(payload):
    """Asana's MCP tools wrap object payloads in a `data` envelope; list
    payloads carry `data` as a list. Return the unwrapped object (or the
    payload unchanged when there is no envelope)."""
    if isinstance(payload, dict) and isinstance(payload.get('data'), dict):
        return payload['data']
    return payload


def task_to_account_record(task, account_id, period):
    """Map one Asana task (as returned by get_task/get_tasks) into the local
    account_tasks contract shape. Custom-field values come from each field's
    display_value; empty values stay null, matching the fixture contract.
    The caller supplies account_id and period because those are portfolio
    facts the workspace does not reliably carry."""
    if not isinstance(task, dict) or not task.get('gid'):
        raise ValueError('Task payload has no gid; cannot form a record identity')
    custom_fields = {}
    for field in task.get('custom_fields') or []:
        name = field.get('name')
        if not name:
            continue
        value = field.get('display_value')
        custom_fields[name] = value if value not in ('', None) else None
    return {
        'gid': task['gid'],
        'account_id': account_id,
        'name': task.get('name', ''),
        'period': period,
        'custom_fields': custom_fields,
    }
