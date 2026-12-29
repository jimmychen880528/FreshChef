"""不需 DB、不呼叫付費模型或寄信：HTTP 請求及 SMTP 傳輸均用測試替身。"""
import os,json,io,base64,unittest
from contextlib import contextmanager
from unittest.mock import patch,MagicMock
from backend.integrations.llm import openai_compat as ai
from backend.integrations.mail import smtp as mail
from backend.kernel.errors import APIError

ENV={'AI_ENABLED':'1','AI_BASE_URL':'https://example.invalid/v1','AI_TEXT_MODEL':'text-test','AI_VISION_MODEL':'vision-test','AI_API_KEY':'dummy-test',
     'SMTP_HOST':'smtp.example.invalid','SMTP_FROM':'from@example.invalid','SMTP_USER':'test-user','SMTP_PASSWORD':'test-password'}
def encoded(content,reason='stop'):
    return json.dumps({'choices':[{'message':{'content':content},'finish_reason':reason}]}).encode()

class IntegrationRules(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,ENV,clear=True);self.env.start();self.addCleanup(self.env.stop)
    @contextmanager
    def http(self,raw):
        opener=MagicMock()
        opener.open.return_value.__enter__.return_value=io.BytesIO(raw)
        with patch.object(ai,'build_opener',return_value=opener):
            yield opener
    def test_disabled_no_network(self):
        os.environ['AI_ENABLED']='0'
        with patch.object(ai,'build_opener') as mock,self.assertRaises(APIError) as exc:
            ai.generate('test',{})
        self.assertEqual(exc.exception.status,503);mock.assert_not_called()
    def test_text_wire_request(self):
        with self.http(encoded('{"ok":true}')) as opener:
            self.assertEqual(ai.generate('test',{'fixture':True}),({'ok':True},'text-test'))
            request=opener.open.call_args.args[0]
            self.assertEqual(request.full_url,ENV['AI_BASE_URL']+'/chat/completions')
            self.assertEqual(request.get_header('Authorization'),'Bearer dummy-test')
            data=json.loads(request.data)
            self.assertEqual(data['max_tokens'],4096);self.assertEqual(data['model'],'text-test')
            self.assertEqual(json.loads(data['messages'][1]['content']),{'fixture':True})
            self.assertEqual(opener.open.call_args.kwargs['timeout'],30)
    def test_vision_wire_request(self):
        os.environ.update(AI_JSON_MODE='1',AI_TOKEN_LIMIT_FIELD='max_completion_tokens',AI_MAX_OUTPUT_TOKENS='512')
        with self.http(encoded('{"ok":true}')) as opener:
            ai.generate('test',{'mode':'food'},('image/jpeg',b'synthetic'))
            data=json.loads(opener.open.call_args.args[0].data)
            self.assertEqual(data['model'],'vision-test');self.assertEqual(data['max_completion_tokens'],512)
            self.assertEqual(data['response_format'],{'type':'json_object'})
            url=data['messages'][1]['content'][1]['image_url']['url']
            self.assertEqual(base64.b64decode(url.split(',')[1]),b'synthetic')
    def test_invalid_provider_settings(self):
        for changes in [{'AI_BASE_URL':'http://outside.example.invalid/v1'},{'AI_BASE_URL':'https://user:secret@example.invalid/v1'},
                        {'AI_BASE_URL':'https://example.invalid/v1/chat/completions'},{'AI_TIMEOUT_SECONDS':'0'},
                        {'AI_MAX_OUTPUT_TOKENS':'999999'},{'AI_TOKEN_LIMIT_FIELD':'invalid'},{'AI_JSON_MODE':'maybe'}]:
            with self.subTest(changes=changes),patch.dict(os.environ,changes),patch.object(ai,'build_opener') as mock,self.assertRaises(APIError):
                ai.generate('test',{})
            mock.assert_not_called()
    def test_invalid_model_output(self):
        for raw in (b'not-json',b'{}',encoded('[]'),encoded('{"x":NaN}'),encoded('{"x":1,"x":2}'),
                    encoded('{"ok":true}','length'),encoded('{"ok":true}','content_filter'),b'x'*(ai.MAX_RESPONSE+1)):
            with self.subTest(length=len(raw)),self.http(raw),self.assertRaises(APIError) as exc:
                ai.generate('test',{})
            self.assertEqual(exc.exception.status,503)
    def test_transport_error_never_retries(self):
        with patch.object(ai,'build_opener') as make:
            make.return_value.open.side_effect=TimeoutError('dummy secret must not leak')
            with self.assertRaises(APIError) as exc:ai.generate('test',{})
            self.assertEqual(exc.exception.status,503)
            self.assertNotIn('secret',str(exc.exception));make.return_value.open.assert_called_once()
    def test_smtp_starttls(self):
        with patch.object(mail.smtplib,'SMTP') as ctor,patch.object(mail.smtplib,'SMTP_SSL') as ssl_ctor:
            smtp=ctor.return_value.__enter__.return_value;smtp.send_message.return_value={}
            mail.send_reset('test@example.invalid','SYNTHETIC-TOKEN')
            ctor.assert_called_once_with('smtp.example.invalid',587,timeout=10);ssl_ctor.assert_not_called()
            self.assertEqual([c[0] for c in smtp.method_calls],['starttls','login','send_message'])
            msg=smtp.send_message.call_args.args[0]
            self.assertEqual(msg['To'],'test@example.invalid');self.assertIn('SYNTHETIC-TOKEN',msg.get_content())
    def test_smtp_implicit_tls(self):
        os.environ.update(SMTP_SECURITY='ssl',SMTP_PORT='465')
        with patch.object(mail.smtplib,'SMTP_SSL') as ctor,patch.object(mail.smtplib,'SMTP') as plain:
            smtp=ctor.return_value.__enter__.return_value;smtp.send_message.return_value={}
            mail.send_mail('test@example.invalid','test','synthetic')
            self.assertEqual(ctor.call_args.args,('smtp.example.invalid',465));plain.assert_not_called()
            smtp.starttls.assert_not_called();smtp.login.assert_called_once()
    def test_smtp_no_fallback_after_tls_fail(self):
        with patch.object(mail.smtplib,'SMTP') as ctor:
            smtp=ctor.return_value.__enter__.return_value
            smtp.starttls.side_effect=mail.smtplib.SMTPException('fail')
            with self.assertRaises(mail.smtplib.SMTPException):mail.send_reset('test@example.invalid','test')
            smtp.login.assert_not_called();smtp.send_message.assert_not_called()
    def test_smtp_config_and_privacy(self):
        self.assertNotIn('test-password',repr(mail.smtp_config()))
        for changes in [{'SMTP_SECURITY':'none'},{'SMTP_PORT':'0'},{'SMTP_PASSWORD':''},{'SMTP_FROM':'bad\nheader@example.invalid'}]:
            with self.subTest(changes=changes),patch.dict(os.environ,changes),patch.object(mail.smtplib,'SMTP') as ctor,self.assertRaises(APIError):
                mail.send_reset('test@example.invalid','test')
            ctor.assert_not_called()
