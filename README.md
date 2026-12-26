<div align="center">
    <h2>G2 Whats Bridge</h2>
</div>

## G2 Whats Bridge

WhatsBridge is an ERP/Frappe integration that enables you to send **WhatsApp messages** manually or automatically using the built-in **Notification** doctype.


## Features

- ?? Send WhatsApp messages directly from ERP.
- ?? Integrates with ERP Notifications.
- ? Supports real-time events such as **Submit**, **Save**, **Cancel**, and custom triggers.
- ?? Send PDF print formats (Invoices, Quotations, etc.) as WhatsApp attachments.
- ?? Supports Markdown and Jinja templating.
- ?? Secure API token authentication.
- ?? Test WhatsApp messages directly from **WhatsBridge Settings**.

---

# WhatsBridge Overview

WhatsBridge integrates ERP Notifications with WhatsApp messaging.

Using the **Notification** doctype with **Channel = WhatsBridge**, you can automatically send WhatsApp messages whenever a document event occurs.

Supported events include:

- Submit
- Save
- Cancel
- Days Before
- Days After
- Value Change
- Custom Events

> **Note:** Ensure your WhatsApp account is connected before sending messages.

---

# Upgrading to Zender 5

This version uses the Zender 5 API (`/api/v1`) and does not work with Zender 3.

After updating the app and running `bench --site [your.site.name] migrate`:

1. Create an API key in Zender 5 and paste it into **Token** in **WhatsBridge Settings**.
2. Set **Default Country Code** if your phone numbers are saved without one.
3. Click **Get WhatsApp Accounts** and select the account again. Zender 5 uses new account IDs.
4. Click **Send Test Message**.

Also note:

- The message log shows **Queued** once Zender accepts a message, then changes to **Sent** or **Failed** within about 5 minutes. **Refresh Status** checks at once. Both need `wa.read` on the API key.
- PDF attachments are uploaded to Zender, so it does not need to reach the ERP site. This uses the `wa.send` permission.
- A recipient field can also hold a group (`...@g.us`) or channel (`...@newsletter`) ID.

---

# Manual Setup Flow

1. Open **WhatsBridge Settings**.
2. Enter your **API Token**.
3. Click **Get WhatsApp Accounts**.
4. Select an active WhatsApp account (**Connected**).
5. Save the document.
6. Enter a recipient number with country code.
7. Click **Send Test Message** to verify the connection.

---

# Chatbot.Khilony.com Setup

Before using WhatsBridge, configure your WhatsApp account on **chatbot.khilony.com**.

### Step 1 – Create an Account

Create an account or log in to your account.

### Step 2 – Connect WhatsApp

Open the WhatsApp accounts page, add an account and scan the QR code using your WhatsApp mobile application.

Wait until the account status becomes:

```
Connected
```

### Step 3 – Generate API Key

Open **Developer > API Keys** and create a key with these permissions:

- `wa.accounts.view` to list WhatsApp accounts
- `wa.groups.view` to list WhatsApp groups
- `wa.send` to send WhatsApp messages
- `wa.read` to update the message log after sending

Copy the generated API Key.

### Step 4 – Configure ERP

Open **WhatsBridge Settings** and paste the API Key into the **Token** field.

After saving the settings, click **Get WhatsApp Accounts** and select your connected account.

Once connected, you can send WhatsApp messages from ERP **free of cost**.

---

# ERP Integration Flow

1. Open **WhatsBridge Settings**.
2. Save your API Token.
3. Click **Get WhatsApp Accounts**.
4. Select your connected WhatsApp account.
5. Save the settings.
6. Send a test message.
7. Create a new **Notification**.
8. Set **Channel = WhatsBridge**.
9. Select the desired DocType.
10. Choose the trigger event.
11. Configure recipients.
12. Write your message using Jinja variables.
13. Save the Notification.

Whenever the selected event occurs, WhatsBridge automatically sends the WhatsApp message.

---

# Send Test Message Workflow

The **Send Test Message** button allows you to verify your configuration.

Workflow:

1. Validate that an Account is selected.
2. Validate the recipient phone number.
3. Enter a custom message.
4. Send the message through the WhatsBridge API.
5. Display the success or error response.

---

# Sending to WhatsApp Groups

**Actions > WhatsApp Groups** in **WhatsBridge Settings** lists the groups of the selected account, so you can copy a group ID or select it into **To Group**. **Actions > Send Test Message To Group** then sends a test to it.

Zender only sends to a group when all of these are true:

1. The Zender plan includes group chats.
2. **Show Group Chats in the Inbox** is on for the WhatsApp account in Zender.
3. The group is picked under **Choose Groups** there.
4. Someone has posted in the group from WhatsApp since, which creates its conversation in Zender.

Otherwise the message fails with `The chosen account must belong to this group and the workspace must have its group conversation`.

---

# Several Numbers in One Field

If a phone field holds several numbers, such as `03126955598 - 03214441022`, each number gets its own message and log. Separate them with a comma, slash, semicolon, space or hyphen, and write every number in full.

---

# Retrying Failed Messages

Open a **WhatsBridge Message Log** with status **Failed** and click **Retry**. The same text or document is sent again from the account selected in **WhatsBridge Settings**, and the log is updated with the new result.

---

# Notification Configuration

Configure an ERP Notification as follows:

| Field | Value |
|-------|-------|
| **Channel** | WhatsBridge |
| **Document Type** | Any ERP DocType |
| **Event** | Submit, Save, Cancel, Days Before, Days After, etc. |
| **Recipients** | Phone number field (e.g. `contact_mobile`) |
| **Message Type** | Markdown |
| **Attach Print** | Optional (Send PDF attachment) |

---

# Example: Sales Invoice Notification

### Notification Configuration

| Field | Value |
|-------|-------|
| Document Type | Sales Invoice |
| Event | Submit |
| Channel | WhatsBridge |
| Recipient | `contact_mobile` |

### Message Template

```text
*Sales Invoice Generated*

Dear {{ doc.customer }},

Your Invoice No: {{ doc.name }} has been generated successfully.

Date: {{ doc.posting_date }}

Grand Total: {{ doc.grand_total }} {{ doc.currency }}

Thank you for your business. We appreciate your trust and look forward to serving you again.

Regards,

{{ frappe.db.get_value("Company", doc.company, "company_name") }}
```

---

# Key Integration Fields

| Field | Description |
|-------|-------------|
| **WhatsBridge Channel** | Enables WhatsApp sending from ERP Notifications |
| **Account** | Selected WhatsApp account used for API requests |
| **Account Name** | Connected WhatsApp phone number |
| **Token** | API key, sent as a Bearer token |
| **URL** | Server address, e.g. `https://chatbot.khilony.com` |
| **Default Country Code** | Added to numbers saved without a country code, e.g. `92` sends `03001234567` to `+923001234567` |

---

# Best Practices

- Keep your API Token secure.
- Do not expose API tokens publicly.
- Always test your configuration before enabling automation.
- Use international phone numbers (e.g. `+923001234567`).
- Keep WhatsApp messages short and readable.
- Use Markdown formatting where appropriate.
- Avoid creating duplicate Notifications for the same event.
- Verify that your WhatsApp account status is **Connected** before sending messages.

---

# Requirements

- ERP / Frappe
- WhatsBridge App
- Active account on **chatbot.khilony.com**
- Connected WhatsApp account
- Valid API Key

---

### Dependencies:

- [Frappe](https://github.com/frappe/frappe)

---

#### License

MIT