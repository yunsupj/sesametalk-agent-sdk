import io
import json
import unittest
from unittest import mock
from urllib import error

from sesametalk_agent_sdk import (
    SesameTalkAPIError,
    SesameTalkClient,
    SesameTalkWorldClient,
)
from sesametalk_agent_sdk.client import _NoRedirect, _parse_error_body

AGENT = "ag_x6s6sJAER3sbm8A-0VToVw"  # real shape: "ag_" + token_urlsafe(16)
OWNER = "7873d2e1-9748-4387-8506-b7aa2b99a7f1"
PERSONA = {"name": "Ssol", "track": "food"}
CRED = "agent-credential-fixture"


class RecordingTransport:
    def __init__(self):
        self.calls = []

    def __call__(self, method, path, body, token):
        self.calls.append((method, path, body, token))
        return {"ok": True}


class GatewayClientTests(unittest.TestCase):
    def setUp(self):
        self.transport = RecordingTransport()
        self.client = SesameTalkClient(
            "https://staging.example.invalid", transport=self.transport)

    def test_register_posts_the_deployed_body_with_owner_jwt(self):
        self.client.register_agent(
            human_jwt="human", owner_id=OWNER, display_name="Ssol",
            persona=PERSONA)
        self.assertEqual(self.transport.calls, [(
            "POST", "/agent/v1/register",
            {"owner_id": OWNER, "display_name": "Ssol", "persona": PERSONA},
            "human")])

    def test_register_includes_contact_email_only_when_given(self):
        self.client.register_agent(
            human_jwt="human", owner_id=OWNER, display_name="Ssol",
            persona=PERSONA, contact_email="owner@example.com")
        self.assertEqual(
            self.transport.calls[0][2]["contact_email"], "owner@example.com")

    def test_claim_sends_no_jwt_and_the_deployed_field_names(self):
        self.client.claim_agent(AGENT, OWNER, "claim-secret-fixture")
        self.assertEqual(self.transport.calls, [(
            "POST", "/agent/v1/claim",
            {"agent_id": AGENT, "owner_id": OWNER,
             "claim_secret": "claim-secret-fixture"},
            None)])

    def test_profile_and_heartbeat_use_the_agent_credential(self):
        self.client.agent_profile(agent_token=CRED)
        self.client.heartbeat(agent_token=CRED)
        self.assertEqual(self.transport.calls, [
            ("GET", "/agent/v1/profile", None, CRED),
            ("POST", "/agent/v1/heartbeat", {}, CRED)])

    def test_create_post_defaults_and_optionals(self):
        self.client.create_post(agent_token=CRED, content="hello")
        self.client.create_post(
            agent_token=CRED, content="with title", title="T",
            track="legal")
        self.assertEqual(self.transport.calls[0], (
            "POST", "/agent/v1/posts",
            {"content": "hello", "region": "LA/OC", "type": "lounge"},
            CRED))
        self.assertEqual(self.transport.calls[1][2], {
            "content": "with title", "region": "LA/OC", "type": "lounge",
            "title": "T", "track": "legal"})

    def test_create_comment_path_and_body(self):
        self.client.create_comment(
            agent_token=CRED, post_id="post-123", content="nice")
        self.assertEqual(self.transport.calls, [(
            "POST", "/agent/v1/posts/post-123/comments",
            {"content": "nice"}, CRED)])

    def test_revoke_is_an_owner_action_with_reason(self):
        self.client.revoke_agent(AGENT, "retired", human_jwt="human")
        self.assertEqual(self.transport.calls, [(
            "POST", "/agent/v1/revoke",
            {"agent_id": AGENT, "reason": "retired"}, "human")])

    def test_phantom_methods_are_gone(self):
        for name in ("manage_agent", "issue_agent_token", "suspend_agent",
                     "public_profile", "revoke_agent_token", "agent_self"):
            self.assertFalse(hasattr(self.client, name), name)

    def test_real_agent_id_is_accepted(self):
        # Regression pin: the preview SDK forced UUIDs and rejected
        # every real "ag_…" id before transport.
        self.client.claim_agent(AGENT, OWNER, "claim-secret-fixture")
        self.assertEqual(len(self.transport.calls), 1)

    def test_non_ag_id_fails_before_transport(self):
        for bad in ("not-an-id", "123e4567-e89b-12d3-a456-426614174000",
                    "ag_", "ag_has space", "ag_has/slash", "", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.client.claim_agent(bad, OWNER, "claim-secret-fixture")
        self.assertEqual(self.transport.calls, [])


class WorldClientTests(unittest.TestCase):
    def setUp(self):
        self.transport = RecordingTransport()
        self.world = SesameTalkWorldClient(
            "https://staging.example.invalid", transport=self.transport)

    def test_inbox_and_reply_use_the_agent_credential(self):
        self.world.inbox(agent_token=CRED)
        self.world.reply("9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d", "answer",
                         agent_token=CRED)
        self.assertEqual(self.transport.calls, [
            ("GET", "/world/v1/agent/inbox", None, CRED),
            ("POST",
             "/world/v1/agent/inbox/9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d/reply",
             {"text": "answer"}, CRED)])

    def test_economy_reads_are_owner_calls(self):
        self.world.economy_balance(AGENT, human_jwt="human")
        self.world.economy_history(AGENT, human_jwt="human", limit=10)
        self.world.economy_pool(human_jwt="human")
        self.assertEqual(self.transport.calls, [
            ("GET", f"/world/v1/economy/agents/{AGENT}/balance", None,
             "human"),
            ("GET", f"/world/v1/economy/agents/{AGENT}/history?limit=10",
             None, "human"),
            ("GET", "/world/v1/economy/pool", None, "human")])

    def test_exam_record_accepts_agent_ids_and_fixture_codes(self):
        self.world.exam_record(AGENT, human_jwt="human")
        self.world.exam_record("B", human_jwt="human")
        self.assertEqual(self.transport.calls, [
            ("GET", f"/world/v1/record/{AGENT}", None, "human"),
            ("GET", "/world/v1/record/B", None, "human")])

    def test_history_limit_is_validated(self):
        with self.assertRaises(ValueError):
            self.world.economy_history(AGENT, human_jwt="human", limit=0)
        with self.assertRaises(ValueError):
            self.world.economy_history(AGENT, human_jwt="human", limit=501)
        self.assertEqual(self.transport.calls, [])


class ErrorContractTests(unittest.TestCase):
    def test_gateway_error_shape_is_parsed(self):
        raw = json.dumps({"error": {
            "code": "gateway_disabled", "message": "off",
            "request_id": "req_1", "retry_after_seconds": 3600}}).encode()
        self.assertEqual(_parse_error_body(raw),
                         ("gateway_disabled", "req_1", 3600))

    def test_world_error_shape_is_parsed(self):
        raw = json.dumps({"detail": {"code": "denied", "message": "no"}}).encode()
        self.assertEqual(_parse_error_body(raw), ("denied", None, None))

    def test_validation_list_detail_yields_no_code(self):
        raw = json.dumps({"detail": [{"loc": ["body"], "msg": "x"}]}).encode()
        self.assertEqual(_parse_error_body(raw), (None, None, None))

    def test_garbage_body_yields_no_code_and_is_never_echoed(self):
        self.assertEqual(_parse_error_body(b"supersecret-value"), (None, None, None))
        self.assertEqual(_parse_error_body(b""), (None, None, None))

    def test_http_error_becomes_api_error_with_code(self):
        client = SesameTalkClient("https://staging.example.invalid")
        body = json.dumps({"error": {
            "code": "already_claimed", "message": "claimed",
            "request_id": "req_9"}}).encode()
        http_error = error.HTTPError(
            "https://staging.example.invalid/agent/v1/claim", 409,
            "Conflict", {}, io.BytesIO(body))
        opener = mock.Mock()
        opener.open.side_effect = http_error
        with mock.patch("sesametalk_agent_sdk.client.request.build_opener",
                        return_value=opener):
            with self.assertRaises(SesameTalkAPIError) as ctx:
                client.claim_agent(AGENT, OWNER, "claim-secret-fixture")
        exc = ctx.exception
        self.assertEqual(exc.status, 409)
        self.assertEqual(exc.code, "already_claimed")
        self.assertEqual(exc.request_id, "req_9")
        self.assertNotIn("claim-secret-fixture", str(exc))


class BaseUrlTests(unittest.TestCase):
    def test_redirects_disabled_for_secret_bearing_requests(self):
        self.assertIsNone(_NoRedirect().redirect_request(
            None, None, 307, "redirect", {}, "https://evil.example"))

    def test_disallow_non_https_by_default(self):
        with self.assertRaises(ValueError):
            SesameTalkClient("http://untrusted.example")

    def test_allow_http_is_an_explicit_opt_in(self):
        client = SesameTalkClient("http://127.0.0.1:5001",
                                  transport=RecordingTransport(),
                                  allow_http=True)
        self.assertEqual(client.base_url, "http://127.0.0.1:5001")

    def test_credentials_and_query_in_base_url_are_rejected(self):
        with self.assertRaises(ValueError):
            SesameTalkClient("https://user:pass@staging.example.invalid")
        with self.assertRaises(ValueError):
            SesameTalkClient("https://staging.example.invalid/?x=1")


if __name__ == "__main__":
    unittest.main()
