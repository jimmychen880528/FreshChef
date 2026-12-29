"""SMTP 密碼重設郵件：明確 TLS 模式、不將憑證或 token 寫入日誌。"""
import os,re,smtplib,ssl
from dataclasses import dataclass,field
from email.message import EmailMessage
from ...kernel.errors import fail
from ...kernel.observability import observe_service

ADDRESS=re.compile(r'[^\s@<>\r\n]+@[^\s@<>\r\n]+\.[^\s@<>\r\n]+\Z')
@dataclass(frozen=True)
class SMTPConfig:
    host:str
    sender:str
    port:int
    security:str
    username:str=field(repr=False)
    password:str=field(repr=False)

def smtp_config():
    host=os.getenv('SMTP_HOST','').strip()
    sender=os.getenv('SMTP_FROM','').strip()
    username=os.getenv('SMTP_USER','').strip()
    password=os.getenv('SMTP_PASSWORD','')
    mode=os.getenv('SMTP_SECURITY','starttls').strip().lower()
    try:
        port=int(os.getenv('SMTP_PORT','465' if mode=='ssl' else '587'))
        if mode not in ('starttls','ssl') or not 1<=port<=65535:raise ValueError
        if not host or len(host)>253 or any(c.isspace() or c in '/\\@' for c in host):raise ValueError
        if not ADDRESS.fullmatch(sender) or bool(username)!=bool(password):raise ValueError
    except ValueError:
        fail(500,'INTERNAL_ERROR','尚未正確設定密碼重設郵件服務')
    return SMTPConfig(host,sender,port,mode,username,password)

def send_mail(recipient,subject,body,config=None):
    config=config or smtp_config()
    if not ADDRESS.fullmatch(recipient):raise ValueError('郵件收件地址不合法')
    mail=EmailMessage()
    mail['From'],mail['To'],mail['Subject']=config.sender,recipient,subject
    mail.set_content(body)
    context=ssl.create_default_context()
    if config.security=='ssl':
        connection=smtplib.SMTP_SSL(config.host,config.port,timeout=10,context=context)
    else:
        connection=smtplib.SMTP(config.host,config.port,timeout=10)
    with connection as smtp:
        if config.security=='starttls':smtp.starttls(context=context)
        if config.username:smtp.login(config.username,config.password)
        refused=smtp.send_message(mail)
        if refused:raise RuntimeError('郵件未被 SMTP 接受')

def send_reset(email,token):
    with observe_service('smtp'):
        send_mail(email,'FreshChef 密碼重設','請在 15 分鐘內使用以下一次性重設 token：\n'+token)
