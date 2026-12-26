# Copyright (c) 2026, G2Virtu.com and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, now

from whatsbridge.zender import ZenderClient, ZenderError, deliver, get_log_status, split_recipients


class WhatsBridgeMessageLog(Document):
	pass


@frappe.whitelist()
def retry(name):
	"""Send a failed message again and record the new result in the same log.

	The account now selected in WhatsBridge Settings is used, since the one in
	the log may no longer exist. If the recipient holds several numbers, this log
	keeps the first and every other number gets a log of its own.
	"""
	# Locked, so that two clicks cannot both see Failed and send twice
	log = frappe.get_doc("WhatsBridge Message Log", name, for_update=True)
	log.check_permission("write")

	if log.status != "Failed":
		frappe.throw(_("Only failed messages can be sent again."))

	if log.message_type != "text" and not log.document_url:
		frappe.throw(_("This log has no document to send."))

	settings = frappe.get_single("WhatsBridge Settings")
	document_url = log.document_url if log.message_type != "text" else None

	first, *others = split_recipients(log.recipient)

	send_log(log, settings, first, document_url)
	log.save()

	for recipient in others:
		other = frappe.copy_doc(log)
		send_log(other, settings, recipient, document_url)
		other.insert(ignore_permissions=True)
		frappe.msgprint(_("{0}: {1} ({2})").format(recipient, _(other.status), other.name))

	return log.status


def send_log(log, settings, recipient, document_url):
	log.recipient = log.title = recipient
	log.status, log.response = deliver(settings, recipient, log.message, document_url)
	log.account = settings.account
	log.sent_on = now()


@frappe.whitelist()
def refresh_status(name):
	"""Ask Zender what became of a queued message."""
	log = frappe.get_doc("WhatsBridge Message Log", name)
	log.check_permission("write")

	if log.status != "Queued":
		return log.status

	try:
		return update_status(ZenderClient.from_settings(), log.name, log.response)
	except ZenderError as e:
		frappe.throw(frappe.utils.escape_html(str(e)), title=_("WhatsBridge"))


def update_queued_messages():
	"""Scheduled: bring recently queued logs up to date with Zender."""
	logs = frappe.get_all(
		"WhatsBridge Message Log",
		filters={"status": "Queued", "sent_on": (">", add_days(now(), -1))},
		fields=["name", "response"],
		order_by="sent_on desc",
		limit=100,
	)
	if not logs:
		return

	try:
		client = ZenderClient.from_settings()
	except ZenderError:
		return

	for log in logs:
		if not get_message_id(log.response):
			continue
		try:
			update_status(client, log.name, log.response)
		except ZenderError as e:
			# Carry on past a log whose message is unknown. Anything else, such as a
			# key without wa.read, would fail the same way for all of them.
			if e.status_code != 404:
				return


def update_status(client, name, response):
	message_id = get_message_id(response)
	if not message_id:
		raise ZenderError(_("This log has no Zender message ID."))

	message = client.get_message(message_id)
	status = get_log_status(message)

	if status != "Queued":
		frappe.db.set_value(
			"WhatsBridge Message Log",
			name,
			{"status": status, "response": json.dumps(message, indent=2)},
		)

	return status


def get_message_id(response):
	"""Zender's message ID, from the response stored when it was accepted."""
	try:
		return int(json.loads(response)["id"])
	except (KeyError, TypeError, ValueError):
		return None
