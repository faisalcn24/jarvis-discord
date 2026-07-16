"""Unit tests for the companion-app bridge (pure helpers + HTTP endpoints).

Run: python -m unittest test_bridge

The endpoint tests build the app with fake injected ask/post_log callables,
so no Discord, LLM, or speech-to-text code runs.
"""

import unittest

from aiohttp.test_utils import AioHTTPTestCase

from jarvis import bridge
from jarvis.bridge import BridgeUser, bearer_token, format_log_post, parse_tokens, strip_wake


class ParseTokensTests(unittest.TestCase):
    def test_single_entry(self):
        self.assertEqual(
            parse_tokens("abc:123:Alice"), {"abc": BridgeUser(123, "Alice")}
        )

    def test_multiple_entries_with_whitespace(self):
        tokens = parse_tokens(" abc:123:Alice , def:456:Bea Smith ")
        self.assertEqual(
            tokens,
            {"abc": BridgeUser(123, "Alice"), "def": BridgeUser(456, "Bea Smith")},
        )

    def test_malformed_entries_skipped(self):
        with self.assertLogs("jarvis.bridge", level="WARNING"):
            tokens = parse_tokens("no-colons,abc:notanumber:Bob,ok:1:Ann,:2:X,tok:3:")
        self.assertEqual(tokens, {"ok": BridgeUser(1, "Ann")})

    def test_empty_and_none(self):
        self.assertEqual(parse_tokens(""), {})
        self.assertEqual(parse_tokens(None), {})


class BearerTokenTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(bearer_token("Bearer abc123"), "abc123")
        self.assertEqual(bearer_token("bearer abc123"), "abc123")

    def test_invalid(self):
        self.assertIsNone(bearer_token(None))
        self.assertIsNone(bearer_token(""))
        self.assertIsNone(bearer_token("Basic abc123"))
        self.assertIsNone(bearer_token("Bearer "))
        self.assertIsNone(bearer_token("abc123"))


class StripWakeTests(unittest.TestCase):
    def test_strips_hey_jarvis(self):
        self.assertEqual(strip_wake("Hey Jarvis, what time is it", "jarvis"),
                         "what time is it")

    def test_strips_bare_jarvis(self):
        self.assertEqual(strip_wake("Jarvis! remind me later", "jarvis"),
                         "remind me later")

    def test_leaves_plain_text(self):
        self.assertEqual(strip_wake("hey there, how are you", "jarvis"),
                         "hey there, how are you")

    def test_wake_word_mid_sentence_untouched(self):
        self.assertEqual(strip_wake("tell jarvis I said hi", "jarvis"),
                         "tell jarvis I said hi")

    def test_only_wake_phrase_becomes_empty(self):
        self.assertEqual(strip_wake("hey jarvis", "jarvis"), "")


class FormatLogPostTests(unittest.TestCase):
    def test_format(self):
        self.assertEqual(
            format_log_post("Alice", "what time is it", "It is noon."),
            "**Alice:** what time is it\n**Jarvis:** It is noon.",
        )


class AskEndpointTests(AioHTTPTestCase):
    async def get_application(self):
        self.asked = []
        self.logged = []

        async def fake_ask(user, prompt):
            self.asked.append((user, prompt))
            return f"reply to {prompt}"

        async def fake_post_log(name, transcript, reply):
            self.logged.append((name, transcript, reply))

        return bridge.create_app(
            fake_ask, fake_post_log, {"tok": BridgeUser(123, "Alice")}
        )

    async def test_health_needs_no_auth(self):
        resp = await self.client.get("/v1/health")
        self.assertEqual(resp.status, 200)
        self.assertEqual(await resp.json(), {"status": "ok"})

    async def test_ask_rejects_missing_or_bad_token(self):
        resp = await self.client.post("/v1/ask", json={"text": "hi"})
        self.assertEqual(resp.status, 401)
        resp = await self.client.post(
            "/v1/ask", json={"text": "hi"}, headers={"Authorization": "Bearer nope"}
        )
        self.assertEqual(resp.status, 401)
        self.assertEqual(self.asked, [])

    async def test_ask_text_path(self):
        resp = await self.client.post(
            "/v1/ask",
            json={"text": "hey jarvis, what time is it"},
            headers={"Authorization": "Bearer tok"},
        )
        self.assertEqual(resp.status, 200)
        body = await resp.json()
        self.assertEqual(body["transcript"], "what time is it")
        self.assertEqual(body["reply"], "reply to what time is it")
        self.assertEqual(self.asked, [(BridgeUser(123, "Alice"), "what time is it")])
        self.assertEqual(
            self.logged, [("Alice", "what time is it", "reply to what time is it")]
        )

    async def test_ask_rejects_bad_bodies(self):
        headers = {"Authorization": "Bearer tok"}
        resp = await self.client.post("/v1/ask", data=b"garbage", headers=headers)
        self.assertEqual(resp.status, 400)
        resp = await self.client.post("/v1/ask", json={"text": "   "}, headers=headers)
        self.assertEqual(resp.status, 400)
        resp = await self.client.post("/v1/ask", json={"text": 5}, headers=headers)
        self.assertEqual(resp.status, 400)

    async def test_wake_phrase_only_is_not_dispatched(self):
        resp = await self.client.post(
            "/v1/ask",
            json={"text": "hey jarvis"},
            headers={"Authorization": "Bearer tok"},
        )
        self.assertEqual(resp.status, 200)
        body = await resp.json()
        self.assertEqual(body["transcript"], "")
        self.assertEqual(self.asked, [])


class AskFailureTests(AioHTTPTestCase):
    async def get_application(self):
        async def failing_ask(user, prompt):
            raise RuntimeError("model down")

        async def fake_post_log(name, transcript, reply):
            raise AssertionError("should not log a failed exchange")

        return bridge.create_app(
            failing_ask, fake_post_log, {"tok": BridgeUser(123, "Alice")}
        )

    async def test_ask_failure_returns_502(self):
        with self.assertLogs("jarvis.bridge", level="ERROR"):
            resp = await self.client.post(
                "/v1/ask",
                json={"text": "hello"},
                headers={"Authorization": "Bearer tok"},
            )
        self.assertEqual(resp.status, 502)
        self.assertIn("error", await resp.json())


if __name__ == "__main__":
    unittest.main()
