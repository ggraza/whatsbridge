// Copyright (c) 2026, G2Virtu.com and contributors
// For license information, please see license.txt

frappe.ui.form.on('WhatsBridge Message Log', {
    onload(frm) {
        // if (frappe.session.user !== "Administrator") {
            frm.set_read_only();
        // }
    },
    refresh(frm) {
        if (frm.is_new()) return;

        if (frm.doc.status === "Queued") {
            frm.add_custom_button(__("Refresh Status"), () => refresh_status(frm));
        }

        if (frm.doc.status !== "Failed") return;

        frm.add_custom_button(__("Retry"), () => {
            frappe.confirm(
                __("Send this message again to {0}?", [frappe.utils.escape_html(frm.doc.recipient || "")]),
                () => retry_message(frm)
            );
        });
    }
});

function refresh_status(frm) {
    frappe.call({
        method: "whatsbridge.g2_whats_bridge.doctype.whatsbridge_message_log.whatsbridge_message_log.refresh_status",
        args: { name: frm.doc.name },
        freeze: true,
        callback(r) {
            if (!r.message) return;

            frappe.show_alert({
                message: __("Status: {0}", [__(r.message)]),
                indicator: { Sent: "green", Failed: "red" }[r.message] || "orange"
            });
            frm.reload_doc();
        }
    });
}

function retry_message(frm) {
    frappe.call({
        method: "whatsbridge.g2_whats_bridge.doctype.whatsbridge_message_log.whatsbridge_message_log.retry",
        args: { name: frm.doc.name },
        freeze: true,
        freeze_message: __("Sending WhatsApp Message..."),
        callback(r) {
            if (!r.message) return;

            const failed = r.message === "Failed";
            frappe.show_alert({
                message: failed
                    ? __("Message failed again. See the Response field.")
                    : __("Message accepted (status: {0})", [r.message]),
                indicator: failed ? "red" : "green"
            });
            frm.reload_doc();
        }
    });
}
