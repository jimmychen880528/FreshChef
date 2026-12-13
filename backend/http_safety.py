"""保留既有 API 格式；防止大型 request 在 JSON/multipart 解析前佔滿資源。"""
from starlette.responses import JSONResponse

MAX_REQUEST_BYTES = 8 * 1024 * 1024  # 與 Docker Nginx 一致；影像內部仍限制 5 MiB


def security_headers(path: str) -> dict[str, str]:
    headers = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
               "X-Frame-Options": "DENY",
               "Permissions-Policy": "geolocation=(), microphone=(), payment=()"}
    if path.startswith('/api/') or path.startswith('/media/'):
        headers['Cache-Control'] = 'no-store'
    return headers


class ResponseSafetyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def safe_send(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                for name, value in security_headers(scope['path']).items():
                    key = name.lower().encode('ascii')
                    headers = [(k,v) for k,v in headers if k.lower() != key]
                    headers.append((key, value.encode('ascii')))
                message = {**message, 'headers': headers}
            await send(message)

        async def reject(status, code, message):
            response = JSONResponse({"success": False, "error": {"code": code, "message": message}},
                                    status_code=status)
            await response(scope, receive, safe_send)

        # 僅攔截 API 寫入請求。不影響 Swagger、GET、HEAD 或 WebSocket。
        if scope['path'].startswith('/api/') and scope.get('method') in ('POST','PUT','PATCH','DELETE'):
            lengths = [v for k,v in scope.get('headers', []) if k.lower() == b'content-length']
            if len(lengths) > 1 or (lengths and not lengths[0].isdigit()):
                return await reject(400, "VALIDATION_ERROR", "Content-Length 不合法")
            expected = None
            if lengths:
                digits = lengths[0].lstrip(b'0') or b'0'
                if len(digits) > 20 or int(digits) > MAX_REQUEST_BYTES:
                    return await reject(413, "FILE_TOO_LARGE", "請求最多 8 MiB")
                expected = int(digits)
            data = bytearray()
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    return
                chunk = message.get('body', b'')
                if len(data) + len(chunk) > MAX_REQUEST_BYTES:
                    return await reject(413, "FILE_TOO_LARGE", "請求最多 8 MiB")
                data.extend(chunk)
                if not message.get('more_body', False):
                    break
            if expected is not None and expected != len(data):
                return await reject(400, "VALIDATION_ERROR", "請求長度不符")
            body = bytes(data)
            del data
            original_receive = receive
            delivered = False

            async def replay():
                nonlocal delivered
                if delivered:
                    return await original_receive()
                delivered = True
                return {'type': 'http.request', 'body': body, 'more_body': False}

            return await self.app(scope, replay, safe_send)

        await self.app(scope, receive, safe_send)
