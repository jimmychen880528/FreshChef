"""In-process sliding-window rate limiter shared by routers (state lives on app.state.limiter)."""
import time
from collections import OrderedDict, deque
from threading import Lock
from .errors import fail


class Limiter:
    def __init__(self):
        self.buckets=OrderedDict()
        self.lock=Lock()
    def consume(self,bucket,limit,window=60):
        stamp=time.monotonic()
        with self.lock:
            q=self.buckets.setdefault(bucket,deque())
            self.buckets.move_to_end(bucket)
            while q and q[0]<=stamp-window:
                q.popleft()
            if len(q)>=limit:
                return False
            q.append(stamp)
            while len(self.buckets)>10000:
                self.buckets.popitem(last=False)
            return True


def rate(request,action,identity,limit=10,status=429):
    lim=request.app.state.limiter
    ip=request.client.host if request.client else "unknown"
    if not lim.consume((action,"ip",ip),limit*5) or not lim.consume((action,"identity",identity.casefold()),limit):
        fail(status,"RATE_LIMITED" if status==429 else "FORBIDDEN","嘗試次數過多，請稍後再試")
