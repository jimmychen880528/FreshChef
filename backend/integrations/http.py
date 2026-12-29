"""HTTP safety primitives shared by every outbound integration: no redirects, strict JSON."""
import json
from urllib.request import HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def strict_json(value):
    def pairs(items):
        out={}
        for k,v in items:
            if k in out:raise ValueError('duplicate JSON key')
            out[k]=v
        return out
    def constant(_):raise ValueError('invalid JSON constant')
    return json.loads(value,object_pairs_hook=pairs,parse_constant=constant)
