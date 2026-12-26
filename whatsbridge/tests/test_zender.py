# Copyright (c) 2026, G2Virtu.com and Contributors
# See license.txt

import json
from unittest import TestCase
from unittest.mock import patch

import requests

from whatsbridge.zender import ZenderClient, ZenderError, get_log_status, get_target, split_recipients, to_e164


def make_response(status_code, body):
    response = requests.Response()
    response.status_code = status_code
    response._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return response


class TestZenderClient(TestCase):
    def setUp(self):
        patcher = patch("whatsbridge.zender.requests.request")
        self.request = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = ZenderClient("https://zender.test/", "KEY", account="7", default_country_code="92")

    def test_send_text(self):
        self.request.return_value = make_response(202, {"data": {"id": 901, "status": "queued"}})

        result = self.client.send("0300-1234567", "text", body="Hello")

        self.assertEqual(get_log_status(result), "Queued")
        args, kwargs = self.request.call_args
        self.assertEqual(args, ("POST", "https://zender.test/api/v1/messages/whatsapp"))
        self.assertEqual(
            kwargs["json"], {"to": "+923001234567", "wa_account_id": 7, "type": "text", "body": "Hello"}
        )
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer KEY")
        self.assertTrue(kwargs["headers"]["Idempotency-Key"])

    def test_send_status(self):
        self.request.return_value = make_response(202, {"data": {"status": "queued"}})
        self.client.send_status("text", body="News")
        self.assertEqual(
            self.request.call_args.kwargs["json"],
            {"status": True, "wa_account_id": 7, "type": "text", "body": "News"},
        )

    def test_retry_reuses_idempotency_key(self):
        self.request.side_effect = [
            requests.ConnectionError(),
            make_response(202, {"data": {"status": "queued"}}),
        ]
        self.client.send("+923001234567", "text", body="Hello")
        keys = [call.kwargs["headers"]["Idempotency-Key"] for call in self.request.call_args_list]
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0], keys[1])

    def test_validation_error(self):
        self.request.return_value = make_response(
            422,
            {
                "error": {
                    "code": "validation_failed",
                    "message": "The given data was invalid.",
                    "details": {"fields": {"to": ["The to field is required."]}},
                }
            },
        )
        with self.assertRaisesRegex(ZenderError, r"invalid\. The to field is required\. \(HTTP 422\)"):
            self.client.send("+923001234567", "text", body="Hello")

    def test_html_response_is_an_error(self):
        self.request.return_value = make_response(200, "<html></html>")
        with self.assertRaises(ZenderError):
            self.client.get_accounts()

    def test_accounts_follow_cursor(self):
        self.request.side_effect = [
            make_response(200, {"data": [{"id": 1}], "meta": {"next_cursor": "abc"}}),
            make_response(200, {"data": [{"id": 2}], "meta": {"next_cursor": None}}),
        ]
        self.assertEqual([a["id"] for a in self.client.get_accounts()], [1, 2])
        self.assertEqual(self.request.call_args.kwargs["params"], {"limit": 100, "cursor": "abc"})

    def test_groups_of_selected_account(self):
        self.request.return_value = make_response(
            200, {"data": [{"group_jid": "1@g.us"}], "meta": {"next_cursor": None}}
        )
        self.assertEqual(self.client.get_groups(), [{"group_jid": "1@g.us"}])
        self.assertEqual(
            self.request.call_args.args, ("GET", "https://zender.test/api/v1/whatsapp/accounts/7/groups")
        )

    def test_zender_3_account_is_refused(self):
        self.client.account = "1719850000abcdef"
        with self.assertRaisesRegex(ZenderError, "select the account again"):
            self.client.send("+923001234567", "text", body="Hello")
        self.request.assert_not_called()


class TestRecipients(TestCase):
    def test_e164(self):
        for phone, country_code, expected in (
            ("+92-3001234567", None, "+923001234567"),
            ("+44 20 7946 0958", "92", "+442079460958"),
            ("00923001234567", None, "+923001234567"),
            ("923001234567", None, "+923001234567"),
            ("923001234567", "+92", "+923001234567"),
            ("0300 1234567", "92", "+923001234567"),
            ("3001234567", "92", "+923001234567"),
        ):
            with self.subTest(phone=phone, country_code=country_code):
                self.assertEqual(to_e164(phone, country_code), expected)

    def test_unknown_country_is_refused(self):
        for phone in ("03001234567", "3001234567", "abc", "", None):
            with self.subTest(phone=phone), self.assertRaises(ZenderError):
                to_e164(phone)

    def test_split_recipients(self):
        for value, expected in (
            ("03126955598 - 03214441022 - 03214008090", ["03126955598", "03214441022", "03214008090"]),
            ("0306-7988825, +92 321 4441022", ["0306-7988825", "+92 321 4441022"]),
            ("03126955598/03214441022", ["03126955598", "03214441022"]),
            ("03126955598-03214441022", ["03126955598", "03214441022"]),
            ("03126955598 03214441022", ["03126955598", "03214441022"]),
            ("03126955598, 03126955598", ["03126955598"]),
            ("0306-7988825", ["0306-7988825"]),
            ("0306 - 7988825", ["0306 - 7988825"]),
            ("+92-3001234567", ["+92-3001234567"]),
            ("923014435688-1582285708@g.us", ["923014435688-1582285708@g.us"]),
            ("03126955598 / 1234567", ["03126955598 / 1234567"]),
        ):
            with self.subTest(value=value):
                self.assertEqual(split_recipients(value), expected)

    def test_groups_and_channels(self):
        self.assertEqual(get_target("120363000000000000@g.us"), {"group": "120363000000000000@g.us"})
        self.assertEqual(get_target("123@newsletter"), {"channel": "123@newsletter"})
