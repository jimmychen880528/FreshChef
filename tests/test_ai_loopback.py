"""真正 loopback HTTP 傳輸驗收；不連任何外部模型，不使用真實 token 或圖片。"""
import base64,json,os,threading,unittest
from http.server import BaseHTTPRequestHandler,HTTPServer
from unittest.mock import patch
from backend.integrations.llm import openai_compat as ai_provider
from backend.kernel.errors import APIError

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.path,data))
        if self.path=='/redirect/chat/completions':
            self.send_response(307);self.send_header('Location','/v1/chat/completions');self.end_headers();return
        content=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]}).encode()
        self.send_response(200);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)

class Loopback(unittest.TestCase):
    def setUp(self):
        self.server=HTTPServer(('127.0.0.1',0),Handler);self.server.requests=[]
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.base=f'http://127.0.0.1:{self.server.server_port}'
    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
    def test_text_and_image_http(self):
        with patch.dict(os.environ,{'AI_ENABLED':'1','AI_BASE_URL':self.base+'/v1','AI_TEXT_MODEL':'synthetic','AI_VISION_MODEL':'synthetic-vision'},clear=True):
            self.assertEqual(ai_provider.generate('test',{'x':'測試'})[0],{'ok':True})
            self.assertEqual(ai_provider.generate('test',{},('image/jpeg',b'test-bytes'))[1],'synthetic-vision')
        self.assertEqual(len(self.server.requests),2)
        self.assertEqual(self.server.requests[0][0],'/v1/chat/completions')
        self.assertEqual(json.loads(self.server.requests[0][1]['messages'][1]['content']),{'x':'測試'})
        data=self.server.requests[1][1]['messages'][1]['content'][1]['image_url']['url']
        self.assertEqual(base64.b64decode(data.split(',')[1]),b'test-bytes')
    def test_redirect_rejected(self):
        with patch.dict(os.environ,{'AI_ENABLED':'1','AI_BASE_URL':self.base+'/redirect','AI_TEXT_MODEL':'synthetic'},clear=True):
            with self.assertRaises(APIError) as exc:ai_provider.generate('test',{})
        self.assertEqual(exc.exception.status,503)
        self.assertEqual(len(self.server.requests),1)
