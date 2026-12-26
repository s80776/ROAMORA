import os
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import json


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ('href','src','poster') and value:
                self.links.append(value)


class RoamoraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(server, 'DB_PATH', Path(self.tmp.name)/'private'/'enquiries.sqlite3')
        patcher.start()
        self.addCleanup(patcher.stop)

    def valid_data(self):
        return {'name':'Sample Visitor','email':'visitor@example.com',
                'subject':'Island information','island':'redang',
                'preferred_date':'2027-01-01','preferred_time':'10:30',
                'message':'Please share information about the island.',
                'consent':'yes','website':''}

    def test_internal_links(self):
        for page in ROOT.rglob('*.html'):
            links = Links()
            links.feed(page.read_text(encoding='utf-8'))
            for url in links.links:
                u = urlsplit(url)
                if u.scheme or u.netloc or not u.path or u.path.startswith('/api/'):
                    continue
                self.assertTrue((page.parent / unquote(u.path)).exists(), f'{page}: {url}')

    def test_all_destinations(self):
        for name in server.ISLANDS:
            folder = ROOT / name
            files = [f for f in folder.iterdir() if f.suffix.lower() in {'.jpg','.jpeg'}]
            self.assertEqual(len(files), 5)
            text = (folder / 'index.html').read_text(encoding='utf-8')
            self.assertEqual(text.count('class="card operator-card'),5)
            self.assertEqual(text.count('https://youtu.be/'),1)

    def test_email_recipients_and_body(self):
        values = server.validate(self.valid_data())
        values['reference'] = 'RMA-TEST'
        admin, visitor = server.messages(values,'admin@example.com','smtp@example.com')
        self.assertEqual(admin['To'],'admin@example.com')
        self.assertEqual(admin['Reply-To'],'visitor@example.com')
        self.assertIn('10:30',admin.get_content())
        self.assertIn('Pulau Redang',admin.get_content())
        self.assertEqual(visitor['To'],'visitor@example.com')
        self.assertIn('enquiry has been received',visitor.get_content())
        self.assertIn('RMA-TEST',visitor.get_content())
        self.assertIn('RMA-TEST',admin.get_content())
        self.assertEqual(visitor['Reply-To'],'admin@example.com')
        self.assertIn('Status: Received',visitor.get_content())
        self.assertNotIn(values['message'],visitor.get_content())

    def test_six_islands_only(self):
        self.assertEqual(set(server.ISLANDS), {'redang','perhentian','tioman','kapas','pangkor','mabul'})
        self.assertEqual((ROOT/'explore.html').read_text().count('class="col searchable"'), 6)
        self.assertEqual((ROOT/'agencies.html').read_text().count('class="directory-island"'), 6)

    def test_status_notification_uses_saved_recipient(self):
        reference = server.save_enquiry('visitor@example.com')
        server.set_enquiry_status(reference, 'received')
        cfg=('smtp.example.com',587,'starttls','admin@example.com',
             'smtp@example.com','smtp@example.com','fake-test-password')
        with patch.object(server,'config',return_value=cfg), patch.object(server.smtplib,'SMTP') as mock:
            conn=mock.return_value.__enter__.return_value
            conn.send_message.return_value={}
            server.notify_status(reference, 'reviewing')
            message = conn.send_message.call_args.args[0]
            self.assertEqual(message['To'], 'visitor@example.com')
            self.assertEqual(message['Reply-To'], 'admin@example.com')
            self.assertIn(reference, message.get_content())
            self.assertIn('Status: In review', message.get_content())
            self.assertEqual(server.get_enquiry(reference)[1], 'reviewing')
            with self.assertRaises(ValueError):
                server.notify_status(reference, 'reviewing')
            conn.send_message.return_value={'visitor@example.com':(550,b'test')}
            with self.assertRaises(ValueError):
                server.notify_status(reference, 'closed')
            self.assertEqual(server.get_enquiry(reference)[1], 'reviewing')
            with self.assertRaises(ValueError):
                server.notify_status('RMA-DOESNOTEXIST', 'closed')


    def test_invalid_inputs(self):
        for key, value in [('email','bad'),('name','bad\nheader'),('website','spam'),
                           ('island','unknown'),('consent',''),('message','Hi'),
                           ('preferred_time','88:88')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                server.validate({**self.valid_data(),key:value})

    def test_smtp_success_and_partial_failure(self):
        values=server.validate(self.valid_data())
        cfg=('smtp.example.com',587,'starttls','admin@example.com',
             'smtp@example.com','smtp@example.com','fake-test-password')
        with patch.object(server,'config',return_value=cfg), patch.object(server.smtplib,'SMTP') as mock:
            conn=mock.return_value.__enter__.return_value
            conn.send_message.return_value={}
            self.assertEqual(server.send_email(values),(True,True))
            self.assertEqual(conn.send_message.call_count,2)
            conn.send_message.side_effect=[{}, {'visitor@example.com':(550,b'test')}]
            self.assertEqual(server.send_email(values),(True,False))

    def test_http_form_and_protected_credentials(self):
        http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        base=f'http://127.0.0.1:{http.server_port}'
        def post(data):
            req=Request(base+'/api/contact',data=json.dumps(data).encode(),
                        headers={'Content-Type':'application/json'},method='POST')
            try:
                with urlopen(req) as res:
                    return res.status,json.load(res)
            except HTTPError as res:
                return res.code,json.load(res)
        try:
            with urlopen(base+'/explore.html') as res: self.assertEqual(res.status,200)
            for private in ['/.env.example','/server.py','/tests/test_roamora.py','/.roamora/enquiries.sqlite3']:
                with self.assertRaises(HTTPError) as error: urlopen(base+private)
                self.assertEqual(error.exception.code,404)
            self.assertEqual(post({})[0],400)
            with patch.object(server,'config',side_effect=ValueError): self.assertEqual(post(self.valid_data())[0],503)
            with patch.object(server,'config',return_value=('mock',)), patch.object(server,'send_email',return_value=(True,True)):
                status,result=post(self.valid_data())
                self.assertEqual(status,200)
                self.assertTrue(result['admin_sent'] and result['sender_sent'])
                ref = result['message'].split('Reference: ')[1]
                self.assertEqual(server.get_enquiry(ref), ('visitor@example.com','received'))
            with patch.object(server,'config',return_value=('mock',)), patch.object(server,'send_email',return_value=(True,False)):
                status,result=post(self.valid_data())
                self.assertEqual(status,502)
                self.assertTrue(result['admin_sent'])
                self.assertFalse(result['sender_sent'])
        finally:
            http.shutdown()
            http.server_close()
            thread.join()

if __name__ == '__main__':
    unittest.main()
