import io
import json
from unittest.mock import patch

from django.test import SimpleTestCase

from common.ai import (
    AIProviderError,
    AIResponseFormatError,
    AnthropicProvider,
    HttpProvider,
    _extract_json,
    complete_json,
)


class AIResponseTests(SimpleTestCase):
    @patch("common.ai.urlrequest.urlopen")
    def test_anthropic_text_blocks_can_wrap_a_json_suggestion(self, urlopen):
        provider = AnthropicProvider("https://demo.example.test/v1", "test", "model")
        body = {
            "content": [
                {"type": "thinking", "text": '{"text": "Discard this reasoning"}'},
                {"type": "text", "text": "Here is the refined note:\n```json\n"},
                {"type": "text", "text": '{"text": "Confirm the seal.\\nRecord the count."}\n```'},
            ]
        }
        urlopen.return_value = io.BytesIO(json.dumps(body).encode())
        result, _ = provider.complete("Refine the note.", "Check seal and count")
        self.assertEqual(result, {"text": "Confirm the seal.\nRecord the count."})

    def test_parser_skips_leading_reasoning_and_rejects_ambiguous_objects(self):
        content = '<think>{"text": "Example"}</think>\n{"text": "Confirm the seal."}'
        self.assertEqual(_extract_json(content), {"text": "Confirm the seal."})
        for invalid in (
            'The response is {"text": "First"} or {"text": "Second"}',
            '[{"text": "Array"}]',
            '{"text": "Unfinished',
        ):
            with self.subTest(content=invalid), self.assertRaises(AIResponseFormatError):
                _extract_json(invalid)

    @patch("common.ai.get_provider")
    @patch("common.ai.urlrequest.urlopen")
    def test_chat_refinement_retries_malformed_json_with_the_original_text(self, urlopen, get_provider):
        get_provider.return_value = HttpProvider("https://demo.example.test/v1", "test", "model")
        contents = ['{"text": "Unfinished', '{"text": "Check that the seal is intact."}']
        urlopen.side_effect = [
            io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
            for content in contents
        ]

        user = '{"existing_text": "check seal"}'
        self.assertEqual(complete_json("Refine the note.", user), ({"text": "Check that the seal is intact."}, "http"))
        self.assertEqual(urlopen.call_count, 2)
        first, retry = [json.loads(call.args[0].data)["messages"] for call in urlopen.call_args_list]
        self.assertEqual(first[1], retry[1])
        self.assertEqual(retry[1]["content"], user)
        self.assertIn("only compact JSON", retry[0]["content"])

    @patch("common.ai.get_provider")
    def test_retry_is_bounded_and_skips_transport_errors(self, get_provider):
        provider = get_provider.return_value
        provider.complete.side_effect = AIResponseFormatError("Unreadable")
        with self.assertRaises(AIResponseFormatError):
            complete_json("Refine the note.", "Check seal.")
        self.assertEqual(provider.complete.call_count, 2)

        provider.complete.reset_mock()
        provider.complete.side_effect = AIProviderError("Provider unavailable")
        with self.assertRaises(AIProviderError):
            complete_json("Refine the note.", "Check seal.")
        self.assertEqual(provider.complete.call_count, 1)
