"""検証用ロガー: 取引時間中、保有銘柄の現在値を一定間隔でCSVに記録する。
使い方: verify_logger.bat [間隔秒(既定300)] [追加の銘柄コード ...]
data/portfolio.json の売買履歴にある銘柄は自動で対象になる。窓は開いたままにしておく。"""
import csv, json, sys, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import yfinance as yf

DATA = Path(__file__).parent / "data"; DATA.mkdir(exist_ok=True)
LOG = DATA / "price_log.csv"
JST = ZoneInfo("Asia/Tokyo")
interval = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 300
extra = [a for a in sys.argv[1:] if not a.isdigit() or len(a) == 4]

def codes():
    s = set(extra)
    p = DATA / "portfolio.json"
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        s |= {t["code"] for t in d.get("trades", []) + d.get("holdings0", [])}
    return sorted(s)

def price(c):
    try:
        return float(yf.Ticker(f"{c}.T").fast_info["last_price"])
    except Exception:
        return None

print(f"記録開始 (間隔{interval}秒, 平日8:55-20:00 JST)。Ctrl+Cで終了。")
while True:
    now = datetime.now(JST)
    if now.weekday() < 5 and (8, 55) <= (now.hour, now.minute) <= (20, 0):
        cs = codes()
        new = not LOG.exists()
        with open(LOG, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "code", "price"])
            for c in cs:
                p = price(c)
                if p is not None:
                    w.writerow([now.strftime("%Y-%m-%d %H:%M:%S"), c, p])
        print(now.strftime("%H:%M:%S"), "記録:", ", ".join(cs) or "(銘柄なし)")
        time.sleep(interval)
    else:
        time.sleep(60)
