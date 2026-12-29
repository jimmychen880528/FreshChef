"""預設只在本機檢查設定；外部探測必須由操作者明確啟用。"""
import argparse,io,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from backend.integrations.llm import openai_compat as ai_provider
from backend.integrations.mail import smtp as mail_provider
from backend.kernel.errors import APIError
from PIL import Image
import os

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--probe-ai',choices=['text','vision','both'],help='實際呼叫已設定供應商，可能產生費用；只送合成內容')
    p.add_argument('--send-test-email',metavar='RECIPIENT',help='實際寄送一封無重設 token 的測試郵件')
    args=p.parse_args()
    failed=os.getenv('AI_ENABLED')=='1' and not any(os.getenv(k,'').strip() for k in ('AI_TEXT_MODEL','AI_VISION_MODEL'))
    for label,vision in [('文字模型',False),('視覺模型',True)]:
        if os.getenv('AI_ENABLED')!='1':
            print(label+'：停用（未送出請求）');continue
        if not os.getenv("AI_VISION_MODEL" if vision else "AI_TEXT_MODEL","").strip():
            print(label+"：未設定（此模組不可用）");continue
        try:
            ai_provider.model_config(vision);ai_provider.request_settings()
            print(label+'：本機設定通過（不代表模型可用）')
        except APIError:
            print(label+'：設定不足或不合法');failed=True
    try:
        mail_provider.smtp_config()
        print('SMTP：本機設定通過（未寄信）')
    except APIError:
        print('SMTP：尚未設定或不合法（未寄信）')
        if args.send_test_email or any(os.getenv(k) for k in ("SMTP_HOST","SMTP_FROM","SMTP_USER","SMTP_PASSWORD")):failed=True
    if args.probe_ai:
        for kind in (['text','vision'] if args.probe_ai=='both' else [args.probe_ai]):
            try:
                image=None
                if kind=='vision':
                    buf=io.BytesIO();Image.new('RGB',(32,32),(90,155,95)).save(buf,'PNG')
                    image=('image/png',buf.getvalue())
                data,_=ai_provider.generate('僅回 JSON 物件 {"ok":true}，不含其他欄位。',{'purpose':'synthetic connectivity probe'},image=image)
                if set(data)!={'ok'} or data['ok'] is not True:raise ValueError
                print(kind+'：外部 JSON 探測成功（非辨識準確率驗收）')
            except (APIError,ValueError):
                print(kind+'：外部探測失敗；請核對供應商與模型設定');failed=True
    if args.send_test_email:
        try:
            mail_provider.send_mail(args.send_test_email,'FreshChef SMTP 測試','這是操作者主動執行的連線測試，不含重設憑證。')
            print('SMTP：伺服器已接受郵件；仍須確認收件匣')
        except Exception:
            print('SMTP：寄送失敗；請核對服務設定與授權');failed=True
    return int(failed)

if __name__=='__main__':sys.exit(main())
