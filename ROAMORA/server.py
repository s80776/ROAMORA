"""Roamora local website + contact email service (Python 3.10+, no dependencies).

Set SMTP environment variables or copy .env.example to .env.
This is a local/development server. Deploy behind a production HTTPS server
and add public-facing anti-spam protections before publishing.
"""
from contextlib import contextmanager
from datetime import date, time
from email.message import EmailMessage
from email.utils import formataddr
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote
import argparse
import json
import os
import re
import smtplib
import sqlite3
import secrets
import ssl
import threading
import time as clock

ROOT = Path(__file__).resolve().parent
ISLANDS = {key: 'Pulau ' + key.title() for key in
           ('redang', 'perhentian', 'tioman', 'kapas', 'pangkor', 'mabul')}
SUBJECTS = {'General enquiry', 'Website feedback', 'Island information', 'Travel operator enquiry'}
EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}$")
RATE_LOCK = threading.Lock()
REQUESTS = {}
DB_PATH = ROOT / '.roamora' / 'enquiries.sqlite3'
STATUSES = {
    'reviewing': ('In review', 'The Roamora team is reviewing your enquiry.'),
    'answered': ('Answered', 'The Roamora team has responded to your enquiry. Please check your inbox for our reply.'),
    'closed': ('Closed', 'Your enquiry has been closed. You can reply to this email if you need further assistance.'),
}



def load_env():
    """Allow a private .env for local setup; external environment takes priority."""
    file = ROOT / '.env'
    if file.is_file():
        for line in file.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def validate(data):
    if not isinstance(data, dict):
        raise ValueError('Invalid form data.')
    def field(name, limit):
        value = data.get(name, '')
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError('Please check the form fields.')
        return value.strip()
    values = {k: field(k, maxlen) for k, maxlen in {
        'name':100, 'email':254, 'subject':80, 'island':30,
        'preferred_date':10, 'preferred_time':5, 'message':4000,
        'consent':10, 'website':200}.items()}
    if values['website']:
        raise ValueError('Unable to accept this form.')
    if len(values['name']) < 2 or '\n' in values['name'] or '\r' in values['name']:
        raise ValueError('Please enter a valid full name.')
    if not EMAIL.fullmatch(values['email']):
        raise ValueError('Please enter a valid email address.')
    if values['subject'] not in SUBJECTS:
        raise ValueError('Please select a subject.')
    if values['island'] and values['island'] not in ISLANDS:
        raise ValueError('Please select a valid island.')
    if len(values['message']) < 10:
        raise ValueError('Please enter at least 10 characters in your message.')
    if values['consent'] != 'yes':
        raise ValueError('Please agree to the contact consent.')
    try:
        if values['preferred_date']:
            date.fromisoformat(values['preferred_date'])
        if values['preferred_time']:
            time.fromisoformat(values['preferred_time'])
    except ValueError:
        raise ValueError('Please enter a valid preferred date or time.') from None
    return values


def config():
    host = os.getenv('ROAMORA_SMTP_HOST', '').strip()
    admin = os.getenv('ROAMORA_ADMIN_EMAIL', '').strip()
    user = os.getenv('ROAMORA_SMTP_USER', '').strip()
    password = os.getenv('ROAMORA_SMTP_PASSWORD', '')
    sender = os.getenv('ROAMORA_FROM_EMAIL', '').strip() or user
    mode = os.getenv('ROAMORA_SMTP_MODE', 'starttls').strip().lower()
    port = int(os.getenv('ROAMORA_SMTP_PORT', '465' if mode == 'ssl' else '587'))
    if not (host and EMAIL.fullmatch(admin) and EMAIL.fullmatch(sender) and user and password
            and mode in {'ssl', 'starttls'} and 1 <= port <= 65535):
        raise ValueError('Email service is not configured yet.')
    return host, port, mode, admin, sender, user, password


@contextmanager
def enquiry_db():
    """Private minimal storage: reference, recipient and delivery/status only."""
    DB_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS enquiries (
            reference TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        DB_PATH.chmod(0o600)
    except OSError:
        pass
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def save_enquiry(email):
    reference = 'RMA-' + secrets.token_hex(8).upper()
    with enquiry_db() as db:
        db.execute('INSERT INTO enquiries (reference, email, status) VALUES (?, ?, ?)',
                   (reference, email, 'pending'))
    return reference


def set_enquiry_status(reference, status):
    with enquiry_db() as db:
        db.execute('UPDATE enquiries SET status=?, updated_at=CURRENT_TIMESTAMP WHERE reference=?',
                   (status, reference))


def get_enquiry(reference):
    with enquiry_db() as db:
        return db.execute('SELECT email, status FROM enquiries WHERE reference=?',
                          (reference.upper(),)).fetchone()


def configure_message(recipient, sender, reply_to, subject, content):
    message = EmailMessage()
    message['From'] = formataddr(('Roamora', sender))
    message['To'] = recipient
    message['Reply-To'] = reply_to
    message['Subject'] = subject
    message.set_content(content)
    return message


def messages(values, admin, sender):
    reference = values.get('reference', 'Not assigned')
    island = ISLANDS.get(values['island'], 'Not specified')
    preferred = f"{values['preferred_date'] or 'Not specified'} / {values['preferred_time'] or 'Not specified'} (MYT)"
    receipt = '\n'.join([
        f"Enquiry reference: {reference}", f"Name: {values['name']}", f"Email: {values['email']}",
        f"Subject: {values['subject']}", f"Island: {island}",
        f"Preferred date/time: {preferred}", '', 'Message:', values['message']
    ])
    first = configure_message(admin, sender, values['email'],
        f'Roamora contact: {values["subject"]} [{reference}]',
        'A new enquiry was submitted on the Roamora website.\n\n' + receipt +
        '\n\nReply to this email to contact the visitor directly. '
        f'For a status notification, run: python server.py notify {reference} reviewing')
    # Fixed wording prevents visitor-provided text or spam links being echoed
    # to an unverified address. The reference is generated by the server.
    second = configure_message(values['email'], sender, admin,
        f'Roamora — enquiry received [{reference}]',
        'Thank you for contacting Roamora!\n\n'
        'Your enquiry has been received.\n'
        f'Enquiry reference: {reference}\nStatus: Received\n\n'
        'We will send related status updates to this email address. '
        'You can reply directly to our emails if you have further questions.\n\n'
        'This acknowledgement is not a confirmed booking. '
        'If you did not send an enquiry, you may ignore this email.\n\n'
        'Best regards,\nThe Roamora Team')
    return first, second


def status_message(reference, recipient, admin, sender, status):
    label, body = STATUSES[status]
    return configure_message(recipient, sender, admin,
        f'Roamora — enquiry update [{reference}]',
        f'Your Roamora enquiry has an update.\n\n'
        f'Enquiry reference: {reference}\nStatus: {label}\n\n{body}\n\n'
        'You can reply directly to this email for further assistance.\n\n'
        'Best regards,\nThe Roamora Team')


def send_email(values):
    """Deliver admin message first. Report partial success without duplicate sending."""
    host, port, mode, admin, sender, user, password = config()
    first, second = messages(values, admin, sender)
    admin_sent = sender_sent = False
    context = ssl.create_default_context()
    try:
        connection = (smtplib.SMTP_SSL(host, port, timeout=15, context=context)
                      if mode == 'ssl' else smtplib.SMTP(host, port, timeout=15))
        with connection as smtp:
            if mode == 'starttls':
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
            smtp.login(user, password)
            refused = smtp.send_message(first)
            admin_sent = not bool(refused)
            if admin_sent:
                refused = smtp.send_message(second)
                sender_sent = not bool(refused)
    except (OSError, smtplib.SMTPException):
        # Credentials, recipient addresses and SMTP diagnostic text never reach the browser.
        print('SMTP delivery error; check email configuration and provider logs.')
    return admin_sent, sender_sent


def notify_status(reference, status):
    """Admin-only local command, using the originally submitted recipient."""
    if status not in STATUSES:
        raise ValueError('Unknown enquiry status.')
    reference = reference.upper()
    record = get_enquiry(reference)
    if not record or record[1] in {'pending', 'failed'}:
        raise ValueError('No successfully submitted enquiry matches this reference.')
    recipient, previous = record
    if previous == status:
        raise ValueError('This status has already been sent.')
    host, port, mode, admin, sender, user, password = config()
    message = status_message(reference, recipient, admin, sender, status)
    context = ssl.create_default_context()
    connection = (smtplib.SMTP_SSL(host, port, timeout=15, context=context)
                  if mode == 'ssl' else smtplib.SMTP(host, port, timeout=15))
    with connection as smtp:
        if mode == 'starttls':
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        smtp.login(user, password)
        if smtp.send_message(message):
            raise ValueError('The email provider refused the notification.')
    set_enquiry_status(reference, status)


def rate_allowed(ip):
    now = clock.monotonic()
    with RATE_LOCK:
        expired = [k for k, v in REQUESTS.items() if now - v[-1] > 600]
        for key in expired:
            del REQUESTS[key]
        recent = [v for v in REQUESTS.get(ip, []) if now-v < 600]
        if len(recent) >= 5:
            return False
        REQUESTS[ip] = recent + [now]
        return True


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def permitted(self):
        """Serve only website assets; never expose SMTP configuration or backend files."""
        path = unquote(urlsplit(self.path).path)
        try:
            target = (ROOT / path.lstrip('/')).resolve()
            parts = target.relative_to(ROOT).parts
        except ValueError:
            return False
        if target.is_dir():
            return target == ROOT or (len(parts) == 1 and parts[0] in ISLANDS)
        if not parts or any(p.startswith('.') for p in parts):
            return False
        if len(parts) == 1:
            return target.suffix == '.html'
        if parts[0] in ISLANDS:
            return len(parts) == 2 and target.suffix.lower() in {'.html','.jpg','.jpeg','.png','.webp','.mp4'}
        if parts[0] in {'css', 'js', 'vendor'}:
            return target.suffix.lower() in {'.css','.js','.map','.woff','.woff2'}
        return False

    def do_GET(self):
        if not self.permitted():
            self.send_error(404)
            return
        super().do_GET()

    def do_HEAD(self):
        if not self.permitted():
            self.send_error(404)
            return
        super().do_HEAD()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        super().end_headers()

    def result(self, status, message, admin_sent=False, sender_sent=False):
        body = json.dumps({'message':message, 'admin_sent':admin_sent,
                           'sender_sent':sender_sent}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if urlsplit(self.path).path != '/api/contact':
            self.result(404, 'Not found.')
            return
        origin = self.headers.get('Origin')
        if origin and (urlsplit(origin).netloc != self.headers.get('Host') or urlsplit(origin).scheme not in {'http', 'https'}):
            self.result(403, 'Invalid request origin.')
            return
        if self.headers.get_content_type() != 'application/json':
            self.result(415, 'Please submit using the Roamora form.')
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0 or size > 16000:
                raise ValueError
        except ValueError:
            self.result(413, 'Invalid request size.')
            return
        try:
            values = validate(json.loads(self.rfile.read(size).decode('utf-8')))
        except (ValueError, UnicodeError) as error:
            self.result(400, str(error) if not isinstance(error, json.JSONDecodeError) else 'Invalid form data.')
            return
        try:
            config()
        except (ValueError, TypeError):
            self.result(503, 'Email service is not configured. Please contact the website administrator.')
            return
        if not rate_allowed(self.client_address[0]):
            self.result(429, 'Too many enquiries. Please try again in 10 minutes.')
            return
        try:
            reference = save_enquiry(values['email'])
        except (OSError, sqlite3.Error):
            self.result(503, 'The enquiry service is temporarily unavailable. Please try again later.')
            return
        values['reference'] = reference
        admin_sent, sender_sent = send_email(values)
        try:
            set_enquiry_status(reference, 'received' if admin_sent else 'failed')
        except (OSError, sqlite3.Error):
            print('Unable to save enquiry status; check local database.')

        if admin_sent and sender_sent:
            self.result(200, 'Thank you! Your enquiry was accepted by the email server and a confirmation was sent to your email address. Reference: ' + reference, True, True)
        elif admin_sent:
            self.result(502, 'Your enquiry was accepted for admin, but we could not send your confirmation email. Please do not submit it again. Reference: ' + reference, True, False)
        else:
            self.result(502, 'The email service could not confirm delivery. Please try again later.')


if __name__ == '__main__':
    load_env()
    parser = argparse.ArgumentParser(description='Roamora website and email notifications')
    commands = parser.add_subparsers(dest='command')
    notify = commands.add_parser('notify', help='send a status email to an existing enquiry')
    notify.add_argument('reference')
    notify.add_argument('status', choices=STATUSES)
    args = parser.parse_args()
    if args.command == 'notify':
        try:
            notify_status(args.reference, args.status)
            print('Status notification accepted by the email server.')
        except (ValueError, OSError, smtplib.SMTPException, sqlite3.Error):
            print('Could not send status notification. Check the reference, current status and email settings.')
            raise SystemExit(1)
        raise SystemExit(0)
    host = os.environ.get('ROAMORA_HOST', '127.0.0.1')
    port = int(os.environ.get('ROAMORA_PORT', '8000'))
    print(f'Roamora: http://{host}:{port}')
    ThreadingHTTPServer((host, port), Handler).serve_forever()
