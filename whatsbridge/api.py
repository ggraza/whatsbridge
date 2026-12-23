import frappe

from whatsbridge.zender import ZenderClient, ZenderError, get_log_status


@frappe.whitelist()
def get_whatsapp_accounts():
    try:
        accounts = ZenderClient.from_settings().get_accounts()
    except ZenderError as e:
        frappe.throw(frappe.utils.escape_html(str(e)), title=frappe._("WhatsBridge"))

    fields = ("id", "phone", "label", "display_name", "status", "is_enabled")
    return [{field: account.get(field) for field in fields} for account in accounts]


@frappe.whitelist()
def get_whatsapp_groups():
    """Groups of the account saved in WhatsBridge Settings."""
    frappe.only_for("System Manager")

    try:
        groups = ZenderClient.from_settings().get_groups()
    except ZenderError as e:
        frappe.throw(frappe.utils.escape_html(str(e)), title=frappe._("WhatsBridge"))

    fields = ("group_jid", "subject", "participants_count", "inbox_enabled")
    return [{field: group.get(field) for field in fields} for group in groups]


@frappe.whitelist()
def send_test_message(account, recipient, message):
    try:
        result = ZenderClient.from_settings(account=account).send(recipient, "text", body=message)
    except ZenderError as e:
        return {"ok": False, "error": str(e)}

    return {
        "ok": get_log_status(result) != "Failed",
        "id": result.get("id"),
        "status": result.get("status"),
        "error": result.get("error_message") or result.get("failure_reason"),
    }
