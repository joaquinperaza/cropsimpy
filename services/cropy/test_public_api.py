"""Public HTTP contract. No Cloudflare keys, network access or GPU required."""
import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from gemini import GeminiQuota
from public_api import App, CHAT, HOST, IDE, ORIGIN, QUEUE, SESSION, Sessions, TTL, verify
from policy import Rejected

IP = "192.0.2.12"
HEADERS = {"origin": ORIGIN, "host": HOST, "cf-connecting-ip": IP,
           "x-forwarded-proto": "https", "content-type": "application/json"}


class PublicAPI(IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 5000000
        self.gateway = Mock()
        self.gateway.request.return_value = {"text": "soybean"}
        self.sessions = Sessions(b"x"*32, lambda: self.now)
        self.app = App(self.gateway, self.sessions)
        self.auth = "Bearer " + self.sessions.issue(IP)["token"]

    async def call(self, path=CHAT, body=None, method="POST", headers=None, peer="127.0.0.1", extra=()):
        pairs = [*{**HEADERS, **(headers or {})}.items(), *extra]
        scope = {"method": method, "path": path, "client": (peer, 1212),
                 "headers": [(k.encode(), v.encode()) for k, v in pairs]}
        events, queue = [], asyncio.Queue()
        await queue.put({"type": "http.request", "body": json.dumps(body or {}).encode()})

        async def send(event):
            events.append(event)
        await self.app(scope, queue.get, send)
        return events[0]["status"], json.loads(events[1]["body"] or b"{}"), dict(events[0]["headers"])

    async def test_cloudflare_address_only_and_no_untrusted_upstream(self):
        for headers in [{"origin": "https://other.example"}, {"host": "127.0.0.1"},
                        {"x-forwarded-proto": "http"}, {"cf-connecting-ip": "a,b"}]:
            self.assertIn((await self.call(headers=headers))[0], (400, 403))
        self.assertEqual((await self.call(extra=[("cf-connecting-ip", IP)]))[0], 400)
        with patch("public_api.socket.gethostbyname", return_value="10.0.0.3"):
            self.assertEqual((await self.call(peer="10.0.0.5"))[0], 403)
            headers = {"x-forwarded-for": "1.2.3.4", "x-real-ip": "1.2.3.4", "authorization": self.auth}
            self.assertEqual((await self.call(peer="10.0.0.3", headers=headers))[0], 200)
        self.gateway.request.assert_called_once()
        self.assertEqual(self.gateway.request.call_args.args[0], IP)

    async def test_authentication_precedes_all_chat_work(self):
        for auth in ("", "invalid", self.auth+"x", "Bearer "+self.sessions.issue("192.0.2.44")["token"]):
            self.assertEqual((await self.call(headers={"authorization": auth}))[0], 401)
        self.now += TTL
        self.assertEqual((await self.call(headers={"authorization": self.auth}))[0], 401)
        self.assertEqual((await self.call(path="/health"))[0], 404)
        self.assertEqual((await self.call(path="/v1/chat/completions"))[0], 404)
        self.assertEqual((await self.call(method="GET"))[0], 405)
        self.gateway.request.assert_not_called()

    async def test_gemini_quota_returns_provider_backoff_without_a_session_ban(self):
        quota = GeminiQuota(12.3)
        self.gateway.request.side_effect = [quota, {"text": "Ready."}]
        auth = {"authorization": self.auth}
        code, body, headers = await self.call(headers=auth)
        self.assertEqual((code, body), (429, {"error": str(quota)}))
        self.assertEqual(headers[b"retry-after"], b"13")
        self.assertIn(b"retry-after", headers[b"access-control-expose-headers"].lower())
        self.assertEqual((await self.call(headers=auth))[:2], (200, {"text": "Ready."}))
        self.assertFalse(self.sessions.attempts)

    async def test_preflight_and_refresh_are_scoped(self):
        status, _, headers = await self.call(method="OPTIONS")
        self.assertEqual(status, 204)
        self.assertEqual(headers[b"access-control-allow-origin"], ORIGIN.encode())
        sid = self.sessions.validate(IP, self.auth)
        self.now += TTL+1
        with patch("public_api.verify") as check:
            code, reply, headers = await self.call(SESSION, {"token": "proof"}, headers={"authorization": self.auth})
            check.assert_called_once_with("proof", IP)
        self.assertEqual((code, reply["expires_in"]), (200, TTL))
        self.assertEqual(self.sessions.validate(IP, "Bearer "+reply["token"]), sid)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.now += 1200
        self.assertNotEqual(self.sessions.validate(IP, "Bearer "+self.sessions.issue(IP, self.auth)["token"]), sid)

    async def test_queue_only_reports_current_verified_session_without_using_quota(self):
        headers = {"authorization": self.auth}
        self.assertEqual((await self.call(QUEUE, method="OPTIONS"))[0], 204)
        self.assertEqual((await self.call(QUEUE))[0], 401)
        self.assertEqual((await self.call(QUEUE, {"session": "other"}, headers=headers))[0], 400)
        self.assertEqual((await self.call(QUEUE, headers={**headers, "cf-connecting-ip":"192.0.2.3"}))[0], 401)
        self.gateway.position.assert_not_called()
        for place in (None, 10, 1, 0, None):
            self.gateway.position.return_value = place
            code, result, hdrs = await self.call(QUEUE, headers=headers)
            self.assertEqual((code, result), (200, {"position": place}))
            self.assertEqual(hdrs[b"cache-control"], b"no-store")
            self.gateway.position.assert_called_with(IP, self.sessions.validate(IP, self.auth))
        self.gateway.policy.check.assert_not_called()
        self.gateway.request.assert_not_called()
        self.assertFalse(self.sessions.attempts)

    async def test_no_session_without_valid_challenge(self):
        with patch("public_api.verify", side_effect=Rejected(403, "verification failed")) as check:
            for _ in range(60):
                self.assertEqual((await self.call(SESSION, {"token": "bad"}))[0], 403)
            code, body, headers = await self.call(SESSION, {"token": "bad"})
            self.assertNotIn("token", body)
            self.assertEqual(code, 429)
            self.assertEqual(headers[b"retry-after"], b"60")
            self.assertEqual(check.call_count, 60)
        self.gateway.request.assert_not_called()

    async def test_classroom_verification_and_refresh_share_no_ip_quota(self):
        with patch("public_api.verify"):
            identities = set()
            for _ in range(20):
                status, reply, _ = await self.call(SESSION, {"token": "proof"})
                self.assertEqual(status, 200)
                sid = self.sessions.validate(IP, "Bearer "+reply["token"])
                self.gateway.policy.check.assert_called_with("session:" + sid)
                identities.add(sid)
            self.assertEqual(len(identities), 20)
            self.now += TTL + 1
            owner = self.sessions.validate(IP, self.auth, grace=1200)
            def blocked(subject):
                if subject == "session:" + owner:
                    raise Rejected(429, "This session is paused.", 1337)
            self.gateway.policy.check.side_effect = blocked
            status, _, headers = await self.call(SESSION, {"token": "proof"},
                                                headers={"authorization": self.auth})
            self.assertEqual((status, headers[b"retry-after"]), (429, b"1337"))
            self.assertEqual((await self.call(SESSION, {"token": "proof"}))[0], 200)

    async def test_siteverify_hostname_and_action_are_mandatory(self):
        with patch("public_api.KEYS") as keys, patch("public_api.http.client.HTTPConnection") as client:
            (keys/"turnstile").read_text.return_value = "fake"
            response = client.return_value.getresponse.return_value
            response.status = 200
            expected = {"success": True, "hostname": IDE, "action": "cropy"}
            for changes in ({"hostname": "untrusted"}, {"action": "wrong"}, {"success": False}):
                response.read.return_value = json.dumps({**expected, **changes}).encode()
                with self.assertRaises(Rejected):
                    verify("test", IP)
            response.read.return_value = json.dumps(expected).encode()
            verify("test", IP)

    async def test_attachment_and_proof_bounds(self):
        self.assertEqual((await self.call(SESSION, {"token": "x"*2049}))[0], 400)
        self.assertEqual((await self.call(SESSION, {"token": "x"*8500}))[0], 413)
        self.assertEqual((await self.call(headers={"content-type": "text/plain"}))[0], 415)
        self.gateway.request.assert_not_called()
