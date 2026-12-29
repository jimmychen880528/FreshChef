import asyncio
from backend.kernel.http_safety import ResponseSafetyMiddleware, security_headers

def test_private_responses():
    for path in ['/api/v1/users/me', '/media/avatars/a.jpg']:
        assert security_headers(path)['Cache-Control'] == 'no-store'
    assert 'Cache-Control' not in security_headers('/docs')

def test_response_headers():
    async def run():
        sent = []
        async def app(scope, receive, send):
            await send({'type':'http.response.start','status':401,'headers':[(b'cache-control',b'public'),(b'content-type',b'application/json')]})
            await send({'type':'http.response.body','body':b'{}'})
        async def send(message): sent.append(message)
        await ResponseSafetyMiddleware(app)({'type':'http','path':'/api/v1/users/me'},None,send)
        headers = dict(sent[0]['headers'])
        assert headers[b'cache-control'] == b'no-store'
        assert headers[b'x-content-type-options'] == b'nosniff'
        assert headers[b'x-frame-options'] == b'DENY'
        assert headers[b'content-type'] == b'application/json'
        assert sent[1]['body'] == b'{}'
    asyncio.run(run())


def _request(chunks, headers=()):
    import json

    async def run():
        sent = []
        called = []
        messages = iter(chunks)
        async def receive():
            return next(messages)
        async def send(message):
            sent.append(message)
        async def app(scope, receive, send):
            called.append(await receive())
            await send({'type':'http.response.start','status':200,'headers':[]})
            await send({'type':'http.response.body','body':b'{}'})
        await ResponseSafetyMiddleware(app)({'type':'http','path':'/api/v1/test',
                                               'method':'POST','headers':list(headers)},receive,send)
        if sent:
            assert dict(sent[0]['headers'])[b'cache-control'] == b'no-store'
            assert b'permissions-policy' in dict(sent[0]['headers'])
            return sent[0]['status'], json.loads(sent[1]['body']), called
        return None, None, called
    return asyncio.run(run())


def test_chunked_body_replayed(monkeypatch):
    monkeypatch.setattr('backend.kernel.http_safety.MAX_REQUEST_BYTES',4)
    status, _, called = _request([
        {'type':'http.request','body':b'ab','more_body':True},
        {'type':'http.request','body':b'cd'}])
    assert status == 200 and called[0]['body'] == b'abcd'


def test_declared_oversize_rejected_before_read(monkeypatch):
    monkeypatch.setattr('backend.kernel.http_safety.MAX_REQUEST_BYTES',4)
    status, body, called = _request([],[(b'content-length',b'5')])
    assert status == 413 and not called and body['error']['code'] == 'FILE_TOO_LARGE'


def test_chunked_oversize_rejected(monkeypatch):
    monkeypatch.setattr('backend.kernel.http_safety.MAX_REQUEST_BYTES',4)
    status, body, called = _request([
        {'type':'http.request','body':b'abc','more_body':True},
        {'type':'http.request','body':b'de'}])
    assert status == 413 and not body['success'] and not called


def test_content_length_duplicate_malformed_and_mismatch():
    for headers in ([(b'content-length',b'2'),(b'content-length',b'2')],
                    [(b'content-length',b'-2')],[(b'content-length',b'2')]):
        status, body, called = _request([{'type':'http.request','body':b'x'}],headers)
        assert status == 400 and not called and body['error']['code'] == 'VALIDATION_ERROR'


def test_disconnect_not_forwarded():
    assert _request([{'type':'http.disconnect'}]) == (None,None,[])
