"""不依賴資料庫的共用 API 錯誤；保留原契約的狀態與信封。"""
class APIError(Exception):
    def __init__(self,status,code,message):
        super().__init__(message)
        self.status,self.code,self.message=status,code,message

def fail(status,code,message):
    raise APIError(status,code,message)
