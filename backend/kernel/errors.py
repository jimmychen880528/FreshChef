"""不依賴資料庫的共用 API 錯誤；保留原契約的狀態與信封。"""
class APIError(Exception):
    def __init__(self,status,code,message):
        super().__init__(message)
        self.status,self.code,self.message=status,code,message

class DomainError(Exception):
    """A business rule was violated. Domain code raises subclasses of this; ``status`` and ``code``
    tell the HTTP layer (a global handler in main.py) how to report it, so domain modules never
    need to know about FastAPI or APIError."""
    status=400
    code="VALIDATION_ERROR"
    def __init__(self,message,*,status=None,code=None):
        super().__init__(message)
        self.message=message
        if status is not None: self.status=status
        if code is not None: self.code=code

def fail(status,code,message):
    raise APIError(status,code,message)
