"""Send only to the same private Fleet30 conversation as the prior project deliveries."""
from pathlib import Path
import time, subprocess, json, sys
ROOT=Path(__file__).resolve().parent
chat=json.loads((ROOT.parent/'08_Exports/Fleet30/01/rgb.receipt.json').read_text())['data']['chat_id']
def send(tag,*args,cwd=ROOT):
    receipts=ROOT/'receipts'
    receipts.mkdir(exist_ok=True)
    path=receipts/(tag+'.json')
    if path.exists():
        return json.loads(path.read_text())['data']['message_id']
    for attempt in range(3):
        result=subprocess.run(['lark-cli','im','+messages-send','--as','bot','--chat-id',chat,
           '--idempotency-key','vdgs-cal-1222-'+tag,*args],capture_output=True,text=True,cwd=cwd,timeout=150)
        try:
            obj=json.loads(result.stdout)
            if obj['ok'] and obj['data']['message_id'] and obj['data']['chat_id']==chat:
                path.write_text(json.dumps(obj,ensure_ascii=False))
                return obj['data']['message_id']
        except (ValueError,KeyError):
            pass
        print(result.stdout[:400],result.stderr[:200],flush=True)
        time.sleep(4)
    raise RuntimeError(tag)
if __name__=='__main__':
    print(send(sys.argv[1],'--text','VDGS 标定进展｜'+sys.argv[2]))
