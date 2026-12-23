# Copyright (c) 2026, G2Virtu.com and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now

from whatsbridge.zender import deliver


class WhatsBridgeMessageLog(Document):
	pass


@frappe.whitelist()
def retry(name):
	"""Send a failed message again and record the new result in the same log.

	The account now selected in WhatsBridge Settings is used, since the one in
	the log may no longer exist.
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

	log.status, log.response = deliver(settings, log.recipient, log.message, document_url)
	log.account = settings.account
	log.sent_on = now()
	log.save()

	return log.status
