ROAMORA — Your Island Getaway Hub
=================================

Website directory for Malaysian islands. English content and original
teal/cream design retained, with Bootstrap 5.3.3 included locally.

FILE STRUCTURE
- index.html       Home
- explore.html     Search and state filter (6 islands)
- agencies.html    Travel agency, resort and service directory, grouped by island
- guide.html       Travel guide
- about.html       About Roamora
- contact.html     Contact form (real email service requires setup)
- island.html      Redirects the old island.html?name=Redang links
- redang/, perhentian/, tioman/, kapas/, pangkor/, mabul/
                   Each folder contains index.html and the island's 5 images.
                   Mabul also contains the web-optimised video.
- css/style.css    Roamora styling
- js/main.js       Search, form and legacy links
- vendor/bootstrap/   Local Bootstrap 5.3.3 with license
- server.py        Contact email server (Python 3.10 or later)
- .env.example     Sample private SMTP settings
- tests/           Server and link validation tests

PREVIEW (NO EMAIL)
1. Extract the entire ZIP, including the hidden .env.example file.
2. Open ROAMORA/index.html or use VS Code Live Server.
3. All local images and Bootstrap are accessible offline. External travel,
   Telegram, WhatsApp, TikTok and YouTube links require internet access.
4. The form will not send through a static HTML preview/Live Server.

ENABLE CONTACT EMAIL (ADMIN + VISITOR)
1. Install Python 3.10 or newer.
2. In the ROAMORA folder, copy .env.example to a new file named .env.
   Enter real ROAMORA_ADMIN_EMAIL: the inbox that receives enquiries.
   Enter your SMTP provider's host, port, mode, authenticated SMTP account,
   app password and authorised sender address.
   Gmail example: smtp.gmail.com, port 587, starttls, your Gmail address
   as SMTP_USER/FROM_EMAIL, and an app password (requires 2-Step Verification;
   provider/account settings determine whether app passwords are available).
   If using another SMTP provider, follow that provider's settings.
3. Open a terminal in ROAMORA and run:
       python server.py
   On some computers use python3 server.py instead.
4. Open http://127.0.0.1:8000/contact.html (NOT Live Server's port 5500).
5. Fill in the name, email, subject and message, and optionally island,
   preferred date and time. Tick consent and click Send message.
6. The admin gets the full enquiry with date/time and visitor Reply-To.
   The visitor gets a separate confirmation email at the exact address entered,
   including an enquiry reference. The preferred time
   is an enquiry preference, not a scheduled email or confirmed booking.
   SMTP acceptance does not guarantee inbox placement (check Spam/Junk).

SEND FOLLOW-UP STATUS NOTIFICATIONS (ADMIN)
1. When a contact submission succeeds, its reference is shown on the website
   and included in both emails.
2. Admin can reply directly to the incoming email to respond to the visitor.
   The Reply-To address automatically points to the visitor.
3. To send a separate status notification, open a terminal in the same
   ROAMORA folder, then use the reference from the admin email, for example:
       python server.py notify RMA-EXAMPLE reviewing
   Replace RMA-EXAMPLE with the real reference. Valid statuses:
       reviewing  — enquiry is being reviewed
       answered   — admin has replied to the enquiry
       closed     — enquiry is closed
   The notification is sent to the original form email address, not to a
   manually entered address. Use "answered" only after actually replying.
4. References, recipient addresses and statuses are stored locally in a
   private SQLite database at .roamora/enquiries.sqlite3. Keep this database
   private and available to the admin; delete old records when no longer needed.
   Do not publish it, share it in ZIPs or expose it as a static asset.

CONFIGURATION NOTES
- Do not put credentials into HTML or JavaScript or share .env.
- Email is not configured in this ZIP: real admin email and SMTP credentials
  must be supplied locally. No email was sent during development.
- The Python server is for local development. For the public internet, deploy
  a production web service with HTTPS, CAPTCHA/anti-spam, stronger rate limits
  and environment secrets. Static-only hosting cannot execute server.py.
- All directory links came from the supplied project source lists; their
  current availability, operator credentials and packages were not verified.
  Repeated or misplaced Tioman/Kapas/Pangkor entries were consolidated.
- Local assets came from the original ROAMORA.zip. Mabul video was encoded
  for web playback; keep the original ZIP for the full-resolution video.

RUN TESTS
    python -m unittest discover -s tests -v
