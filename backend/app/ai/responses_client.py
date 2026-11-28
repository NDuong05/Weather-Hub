"""Small Responses transport using existing httpx; errors never expose remote bodies."""
import httpx

from backend.app.ai.config import AISettings


class AIConnectionError(Exception):
    def __init__(self, code, message, status_code=None, details=None):
        super().__init__(message)
        self.code, self.status_code = code, status_code
        self.details = details


class ResponsesClient:
    def __init__(self, settings: AISettings, *, transport=None, provider_preset="default"):
        self.settings = settings
        self.transport = transport
        self.provider_preset = provider_preset

    def create(self, *, input_items, tools, tool_choice, instructions):
        secret = self.settings.api_key
        if secret is None or not secret.get_secret_value().strip():
            raise AIConnectionError('missing_key', 'Set AI_API_KEY locally before live testing.')
        payload = dict(model=self.settings.model, reasoning={'effort': self.settings.reasoning_effort},
                       store=False, stream=False, max_output_tokens=self.settings.max_output_tokens,
                       include=['reasoning.encrypted_content'], instructions=instructions,
                       input=input_items, tools=tools, tool_choice=tool_choice, parallel_tool_calls=False)
        endpoint = '/responses'
        if self.provider_preset == 'gemini':
            endpoint = '/chat/completions'
            payload = self._gemini_payload(input_items, tools, tool_choice, instructions)
        elif self.provider_preset == 'groq':
            del payload['store'], payload['include']

        try:
            with httpx.Client(transport=self.transport, timeout=self.settings.timeout_seconds,
                              follow_redirects=False, trust_env=False) as client:
                response = client.post(self.settings.base_url+endpoint, json=payload,
                                       headers={'Authorization': 'Bearer '+secret.get_secret_value()})
        except httpx.TimeoutException:
            raise AIConnectionError('timeout', 'AI request timed out; no automatic retry.') from None
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError, ValueError) as exc:
            raise AIConnectionError('network_error', 'AI connection failed ('+type(exc).__name__+
                                    '); no automatic retry.') from None
        if not 200 <= response.status_code < 300:
            raise AIConnectionError('http_error', 'AI gateway rejected the request. Check credentials, '
                                    'model access, balance and Responses/tool compatibility.', response.status_code)
        try:
            body = response.json()
        except ValueError:
            raise AIConnectionError('invalid_response', 'AI gateway did not return JSON.') from None
        if self.provider_preset == 'gemini':
            body = self._gemini_output(body)
        if not isinstance(body, dict) or body.get('status') != 'completed' or not isinstance(body.get('output'), list):
            raise AIConnectionError('incomplete_response', 'AI response is incomplete or incompatible; probe did not pass.')
        if not all(isinstance(item,dict) for item in body['output']):
            raise AIConnectionError('invalid_response', 'AI output items are incompatible.')
        return body

    def _gemini_payload(self, items, tools, tool_choice, instructions):
        messages = [dict(role='system', content=instructions)]
        for item in items:
            if item.get('type') == 'function_call_output':
                messages.append(dict(role='tool', tool_call_id=item['call_id'], content=item['output']))
            elif item.get('type') == 'chat_message':
                messages.append(item['message'])
            elif 'role' in item:
                messages.append(item)
        functions = [
            dict(type='function', function={key: tool[key] for key in ('name', 'description', 'parameters')})
            for tool in tools
        ]
        effort = self.settings.reasoning_effort
        # Gemini counts thinking tokens against the completion cap, including when only a tool call is returned.
        thinking_budget = {'low': 1024, 'medium': 8192, 'high': 24576}[effort]
        return dict(model=self.settings.model, messages=messages, tools=functions, tool_choice=tool_choice,
                    reasoning_effort=effort, max_tokens=self.settings.max_output_tokens + thinking_budget)

    @staticmethod
    def _gemini_output(body):
        try:
            message = body['choices'][0]['message']
            raw_calls = message.get('tool_calls') or []
            # Preserve Gemini thought signatures carried on tool calls in subsequent requests.
            continuation = {key: message[key] for key in ('role', 'content', 'tool_calls') if key in message}
            output = [dict(type='chat_message', message=continuation)]
            output.extend(dict(type='function_call', call_id=call['id'], **call['function']) for call in raw_calls)
            usage = body.get('usage') or {}
            return dict(status='completed', model=body.get('model'), output=output,
                        usage=dict(input_tokens=usage.get('prompt_tokens', 0),
                                   output_tokens=usage.get('completion_tokens', 0),
                                   total_tokens=usage.get('total_tokens', 0)))
        except (IndexError, KeyError, TypeError, AttributeError):
            raise AIConnectionError('invalid_response', 'AI output items are incompatible.') from None
