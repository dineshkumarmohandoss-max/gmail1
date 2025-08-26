import os
import pickle
import base64
from datetime import datetime
from email.mime.text import MIMEText
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Gmail API scope to read/send/label emails
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']

# --------------------------------------
# Step 1: Authenticate Gmail API
# --------------------------------------
def authenticate_gmail():
    creds = None
    token_path = 'token.pickle'

    if os.path.exists(token_path):
        with open(token_path, 'rb') as token:
            creds = pickle.load(token)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                'credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, 'wb') as token:
            pickle.dump(creds, token)

    service = build('gmail', 'v1', credentials=creds)
    return service

# --------------------------------------
# Step 2: Get or Create Label
# --------------------------------------
def get_or_create_label(service, label_name):
    response = service.users().labels().list(userId='me').execute()
    labels = response.get('labels', [])

    for label in labels:
        if label['name'].lower() == label_name.lower():
            return label['id']

    label_obj = {
        'name': label_name,
        'labelListVisibility': 'labelShow',
        'messageListVisibility': 'show',
    }
    label = service.users().labels().create(userId='me', body=label_obj).execute()
    return label['id']

# --------------------------------------
# Step 3: Read Unread Emails from Specific Label
# --------------------------------------
def read_inbox(service, label_id):
    results = service.users().messages().list(
        userId='me',
        labelIds=[label_id],
        q='is:unread'
    ).execute()

    messages = results.get('messages', [])
    emails = []

    for msg in messages:
        msg_data = service.users().messages().get(userId='me', id=msg['id']).execute()
        headers = msg_data['payload']['headers']

        email_obj = {
            'id': msg['id'],
            'subject': next((h['value'] for h in headers if h['name'] == 'Subject'), "(No Subject)"),
            'from': next((h['value'] for h in headers if h['name'] == 'From'), ""),
            'body': msg_data.get('snippet', '')
        }
        emails.append(email_obj)

    return emails

# --------------------------------------
# Step 4: Detect Content & Build Auto Response (FAQ Based)
# --------------------------------------
def detect_response(body_text):
    body_text = body_text.lower()

    # Invoice related queries
    if "invoice" in body_text:
        return (
            "🧾 Invoice Information:\n"
            "- You can receive an invoice for your booked flight.\n"
            "- Free of charge up to 90 days after the ticket is used.\n"
            "- After 90 days, CHF 30.00 per confirmation (max 5).\n"
            "- In most countries, your e-ticket confirmation itself is valid as an invoice.\n"
            "- For Greece, India, Italy, and Spain, special invoices can be issued."
        )

    # Booking & rebooking
    elif "reconfirm" in body_text or "availability" in body_text or "rebook" in body_text or "change booking" in body_text:
        return (
            "📌 Booking & Rebooking Info:\n"
            "- Reconfirmation of SWISS flights is not required.\n"
            "- You can check availability and fares without booking.\n"
            "- Rebooking is possible online only for active tickets with simple routes.\n"
            "- Name or passenger number changes are not possible online.\n"
            "- Rebookings must be done at least 3 hours before departure."
        )

    # Fare conditions / tariff
    elif "fare" in body_text or "tariff" in body_text or "economy" in body_text:
        return (
            "✈️ Fare Categories:\n"
            "Economy: B, E, G, H, K, L, M, Q, S, T, U, V, W, Y\n"
            "Business: C, D, J, P, Z\n"
            "First: A, F\n"
            "Fare conditions are displayed during booking in English."
        )

    # Cancellation & refund
    elif "cancel" in body_text or "refund" in body_text or "cancellation" in body_text:
        return (
            "🛑 Cancellation Policy:\n"
            "- Flex tickets: cancel up to 24 hours before departure, no penalty.\n"
            "- Standard tickets: cancellation fees 100–250 CHF depending on timing.\n"
            "- Economy tickets: cancellation fees 150–350 CHF depending on timing.\n"
            "- 24-hour cancellation: Full refund if cancelled within 24h of booking.\n"
            "- Refunds depend on fare type and cancellation time."
        )

    # Payment & credit card
    elif "payment" in body_text or "credit card" in body_text or "powerpay" in body_text:
        return (
            "💳 Payment & Invoice Options:\n"
            "- Card payments require security code (AMEX: 4-digit front, others: 3-digit back).\n"
            "- All payment data is encrypted per PCI DSS standards.\n"
            "- 'Pay per Invoice' available only for flights from Switzerland/Liechtenstein.\n"
            "- POWERPAY invoices issued within 24–48h; due in 15 days.\n"
            "- Reminder fees: CHF 15 (1st), CHF 25 (2nd).\n"
            "- Partial payments allowed (10%–100%)."
        )

    else:
        return (
            "Thank you for contacting us. Please specify if your query is about:\n"
            "- Invoice\n- Booking / Rebooking\n- Fares\n- Cancellation / Refunds\n- Payment\n"
            "so I can provide accurate assistance."
        )

# --------------------------------------
# Step 5: Send Reply Email
# --------------------------------------
def send_reply(service, to, subject, body):
    message = MIMEText(body)
    message['to'] = to
    message['subject'] = subject

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    message_body = {'raw': raw}

    service.users().messages().send(userId='me', body=message_body).execute()

# --------------------------------------
# Step 6: Move Email to Processed Label
# --------------------------------------
def mark_as_processed(service, email_id, from_label_id, to_label_id):
    service.users().messages().modify(
        userId='me',
        id=email_id,
        body={
            'removeLabelIds': [from_label_id],
            'addLabelIds': [to_label_id]
        }
    ).execute()

# --------------------------------------
# Step 7: Main Function
# --------------------------------------
def main():
    service = authenticate_gmail()

    agent_label_id = get_or_create_label(service, 'agent_inbox')
    processed_label_id = get_or_create_label(service, 'processed_by_agent')

    emails = read_inbox(service, agent_label_id)

    print(f"\n📬 Found {len(emails)} unread email(s) in 'agent_inbox'...\n")

    for email in emails:
        from_email = email['from']
        if "<" in from_email:
            from_email = from_email.split("<")[1].strip(">")

        to = from_email
        subject = "Re: " + email['subject']
        body = detect_response(email['body'])

        send_reply(service, to, subject, body)
        mark_as_processed(service, email['id'], agent_label_id, processed_label_id)

        print(f"✅ Replied to: {to} | Subject: {subject}")

    print("\n✅ All matching emails have been processed.\n")

# Run the script
if __name__ == '__main__':
    main()
