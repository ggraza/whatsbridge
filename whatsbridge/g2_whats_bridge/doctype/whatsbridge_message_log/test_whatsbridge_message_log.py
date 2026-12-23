# Copyright (c) 2026, G2Virtu.com and Contributors
# See license.txt

import json
from unittest.mock import patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from whatsbridge.g2_whats_bridge.doctype.whatsbridge_message_log.whatsbridge_message_log import (
	refresh_status,
	retry,
	update_queued_messages,
)


def make_response(status_code, body):
	response = requests.Response()
	response.status_code = status_code
	response._content = json.dumps(body).encode()
	return response


class TestWhatsBridgeMessageLog(FrappeTestCase):
	def setUp(self):
		settings = frappe.get_single("WhatsBridge Settings")
		settings.update({"message_url": "https://zender.test", "token": "KEY", "account": "7"})
		settings.save()

		patcher = patch("whatsbridge.zender.requests.request")
		self.request = patcher.start()
		self.addCleanup(patcher.stop)
		self.request.return_value = make_response(202, {"data": {"id": 901, "status": "queued"}})

	def make_log(self, **values):
		return frappe.get_doc(
			{
				"doctype": "WhatsBridge Message Log",
				"recipient": "923014435688-1582285708@g.us",
				"status": "Failed",
				"account": "1776640660c4ca42",
				"message_type": "text",
				"message": "Employee IN Alert",
				**values,
			}
		).insert()

	def test_retry_text(self):
		log = self.make_log()
		self.assertEqual(retry(log.name), "Queued")
		self.assertEqual(
			self.request.call_args.kwargs["json"],
			{
				"group": "923014435688-1582285708@g.us",
				"wa_account_id": 7,
				"type": "text",
				"body": "Employee IN Alert",
			},
		)
		log.reload()
		self.assertEqual((log.status, log.account), ("Queued", "7"))

		# It is no longer failed, so it cannot be sent twice
		self.assertRaises(frappe.ValidationError, retry, log.name)
		self.assertEqual(self.request.call_count, 1)

	def test_retry_document(self):
		log = self.make_log(
			recipient="+923001234567", message_type="document", document_url="http://erp.test/files/a b.pdf"
		)
		self.assertEqual(retry(log.name), "Queued")
		payload = self.request.call_args.kwargs["json"]
		self.assertEqual(payload["type"], "media")
		self.assertEqual(payload["media_url"], "https://erp.test/files/a%20b.pdf")

	def test_retry_that_fails_again(self):
		self.request.return_value = make_response(
			422, {"error": {"code": "wa_group_not_available", "message": "No group conversation."}}
		)
		log = self.make_log()
		self.assertEqual(retry(log.name), "Failed")
		log.reload()
		self.assertIn("No group conversation. (HTTP 422)", log.response)

	def test_retry_needs_permission(self):
		log = self.make_log()
		frappe.set_user("Guest")
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertRaises(frappe.PermissionError, retry, log.name)
		self.request.assert_not_called()

	def make_queued_log(self, **values):
		return self.make_log(status="Queued", sent_on=frappe.utils.now(), response='{"id": 18}', **values)

	def test_refresh_status(self):
		log = self.make_queued_log()
		self.request.return_value = make_response(200, {"data": {"id": 18, "status": "pending"}})
		self.assertEqual(refresh_status(log.name), "Queued")

		self.request.return_value = make_response(200, {"data": {"id": 18, "status": "delivered"}})
		self.assertEqual(refresh_status(log.name), "Sent")
		self.assertEqual(self.request.call_args.args, ("GET", "https://zender.test/api/v1/messages/18"))
		log.reload()
		self.assertEqual(log.status, "Sent")

	def test_scheduled_update(self):
		old = self.make_queued_log()
		old.db_set("sent_on", frappe.utils.add_days(frappe.utils.now(), -2))
		without_id = self.make_queued_log()
		without_id.db_set("response", "")
		log = self.make_queued_log()

		self.request.return_value = make_response(200, {"data": {"id": 18, "status": "failed"}})
		update_queued_messages()

		for doc, status in ((old, "Queued"), (without_id, "Queued"), (log, "Failed")):
			doc.reload()
			self.assertEqual(doc.status, status)

	def test_scheduled_update_stops_without_permission(self):
		self.make_queued_log()
		self.make_queued_log()
		self.request.return_value = make_response(403, {"error": {"message": "Missing ability."}})
		update_queued_messages()
		self.assertEqual(self.request.call_count, 1)
