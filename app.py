import json
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Portfolio Monitor", layout="wide")
DATA = Path(__file__).parent / "data"; DATA.mkdir(exist_ok=True)
PF, VF, LOG = DATA / "portfolio.json", DATA / "verify.json", DATA / "price_log.csv"
JST = ZoneInfo("Asia/Tokyo")
ACCENT, AMBER = "#00e5ff", "#ffb020"

# ---------- 保存先: Streamlitのsecretsに SUPABASE_URL / SUPABASE_KEY があればクラウド、無ければ data/ のファイル ----------
def _secret(k):
    try:
        return st.secrets.get(k)
    except Exception:
        return None
SB_URL, SB_KEY = _secret("SUPABASE_URL"), _secret("SUPABASE_KEY")
CLOUD = bool(SB_URL and SB_KEY)
def _hdr(): return {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}", "Content-Type": "application/json"}

def load(p, default):
    if not CLOUD:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    try:
        r = requests.get(f"{SB_URL.rstrip('/')}/rest/v1/kv", params={"key": f"eq.{p.stem}", "select": "value"}, headers=_hdr(), timeout=15)
        r.raise_for_status()
        rows = r.json()
    except Exception as e:  # 読めない時に空データで上書きしないよう止める
        st.error(f"クラウド保存先から読み込めません: {e}"); st.stop()
    return rows[0]["value"] if rows else default

def save(p, obj):
    txt = json.dumps(obj, ensure_ascii=False, indent=1)
    if st.session_state.get("_saved_" + p.stem) == txt:
        return  # 変更なしなら書かない
    if CLOUD:
        try:
            r = requests.post(f"{SB_URL.rstrip('/')}/rest/v1/kv", headers={**_hdr(), "Prefer": "resolution=merge-duplicates"},
                              data=json.dumps({"key": p.stem, "value": obj}, ensure_ascii=False).encode("utf-8"), timeout=15)
            r.raise_for_status()
        except Exception as e:
            st.error(f"クラウドへの保存に失敗: {e}"); return
    else:
        p.write_text(txt, encoding="utf-8")
    st.session_state["_saved_" + p.stem] = txt

# 合言葉（secretsに APP_PASSWORD があれば要求）
_pw = _secret("APP_PASSWORD")
if _pw and st.text_input("パスワード", type="password") != _pw:
    st.stop()

pf = load(PF, {})
for k, v in {"start_date": str(date.today()), "start_cash": 1000000, "warn_day": -5.0,
             "warn_cost": -10.0, "trades": [], "holdings0": [], "jp_colors": True, "names": {}}.items():
    pf.setdefault(k, v)
# 開始日は画面から消した。内部では「最初の取引日」を自動で使う（保存済みの値 or 最古の取引日）
pf["start_date"] = min([pf["start_date"]] + [t["date"] for t in pf["trades"]])

# 会社名（既定）。ここに無い銘柄は「既持ち」タブで名前を入れるか、自動取得(英語名)になる
DEFAULT_NAMES = {"9984": "ソフトバンクG", "8035": "東京エレクトロン", "5803": "フジクラ", "5801": "古河電工",
                 "2695": "くら寿司", "3563": "FOOD & LIFE", "6954": "ファナック", "285A": "キオクシア",
                 "7731": "ニコン", "6758": "ソニーG"}

# ---------- スタイル ----------
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Noto+Sans+JP:wght@400;500&display=swap');
html, body, [class*="css"], .stApp { font-family:'JetBrains Mono','Noto Sans JP',monospace; }
.stApp { background: radial-gradient(1200px 500px at 50% -10%, #0b1a26 0%, #04060a 65%); }
#MainMenu, footer { visibility:hidden; } header[data-testid="stHeader"] { background:transparent; }
section[data-testid="stSidebar"] { background:#060c12; border-right:1px solid #0f2b36; }
.term-title { font-size:1.05rem; letter-spacing:.28em; color:#00e5ff; font-weight:600;
  border-bottom:1px solid #0f2b36; padding:2px 0 10px; margin-bottom:14px; }
.term-title span { color:#5d7385; letter-spacing:.12em; font-weight:400; font-size:.8rem; }
.kpi { border:1px solid #0f2f3b; border-left:3px solid #00e5ff; background:linear-gradient(180deg,#0a151f,#060b11);
  padding:12px 16px; margin-bottom:8px; }
.kl { font-size:.68rem; letter-spacing:.2em; color:#5d7385; text-transform:uppercase; }
.kv { font-size:1.65rem; font-weight:600; line-height:1.25; font-variant-numeric:tabular-nums; }
.ks { font-size:.8rem; min-height:1.1em; }
.alert { border:1px solid #5a4210; border-left:3px solid #ffb020; background:#1a1405; color:#ffb020;
  padding:6px 12px; margin:4px 0; font-size:.85rem; }
button[data-baseweb="tab"] { letter-spacing:.14em; }
div[data-testid="stVerticalBlockBorderWrapper"] { background:linear-gradient(180deg,#0a151f,#060b11);
  border:1px solid #0f2f3b !important; border-radius:2px; }
.kpi { margin-bottom:6px; padding:9px 14px; } .kv { font-size:1.35rem; }
.wt { font-size:.68rem; letter-spacing:.2em; color:#5d7385; margin-bottom:2px; }
h2, h3 { letter-spacing:.12em; font-weight:500 !important; }
</style>""", unsafe_allow_html=True)

# ---------- 共通関数 ----------
def all_trades():
    """既持ち(開始日付の買い・現金は減らさない) + 通常の売買"""
    h = [dict(date=pf["start_date"], code=x["code"], side="買", shares=x["shares"], price=x["price"], init=True)
         for x in pf["holdings0"]]
    return h + [dict(t, init=False) for t in pf["trades"]]

@st.cache_data(ttl=600, show_spinner="株価取得中...")
def fetch(codes: tuple, start: str):
    out = {}
    for c in codes:
        try:
            h = yf.Ticker(f"{c}.T").history(start=start, auto_adjust=False)
            if len(h):
                h.index = pd.to_datetime(h.index).tz_localize(None).normalize()
                out[c] = h[["Open", "High", "Low", "Close", "Volume"]]
        except Exception:
            pass
    return out

@st.cache_data(ttl=600, show_spinner=False)
def intraday(code: str):
    """直近7日の1分足(JST)。取得できなければNone"""
    try:
        h = yf.Ticker(f"{code}.T").history(period="7d", interval="1m")
        if len(h):
            h.index = h.index.tz_convert("Asia/Tokyo").tz_localize(None)
            return h
    except Exception:
        pass
    return None

@st.cache_data(ttl=86400, show_spinner=False)
def web_name(code: str):
    try:
        i = yf.Ticker(f"{code}.T").info
        return i.get("shortName") or i.get("longName")
    except Exception:
        return None

def nm(code):
    """会社名。手入力 > 既定 > 自動取得 > コード"""
    return pf["names"].get(code) or DEFAULT_NAMES.get(code) or web_name(code) or code

def positions(trades):
    pos = {}
    for t in sorted(trades, key=lambda x: x["date"]):
        p = pos.setdefault(t["code"], {"shares": 0, "cost": 0.0})
        if t["side"] == "買":
            p["shares"] += t["shares"]; p["cost"] += t["shares"] * t["price"]
        else:
            avg = p["cost"] / p["shares"] if p["shares"] else 0
            p["shares"] -= t["shares"]; p["cost"] -= avg * t["shares"]
    return {c: p for c, p in pos.items() if p["shares"] > 0}

def equity_curve(px, col="Close"):
    """各日の評価額。col=Close(終値評価) / Open(始値評価)"""
    if not all_trades() or not px:
        return None
    tr = pd.DataFrame(all_trades()); tr["date"] = pd.to_datetime(tr["date"])
    tr["dq"] = tr["side"].map({"買": 1, "売": -1}) * tr["shares"]
    tr["dc"] = (-tr["dq"] * tr["price"]).where(~tr["init"], 0.0)
    pxs = pd.DataFrame({c: v[col] for c, v in px.items()}).sort_index().ffill()
    idx = pxs.index[pxs.index >= pd.Timestamp(pf["start_date"])]
    rows = []
    for d in idx:
        t = tr[tr["date"] <= d]
        sh = t.groupby("code")["dq"].sum()
        val = sum(q * pxs.loc[d, c] for c, q in sh.items() if c in pxs.columns and pd.notna(pxs.loc[d, c]))
        cash = pf["start_cash"] + t["dc"].sum()
        rows.append((d, cash, val, cash + val))
    return pd.DataFrame(rows, columns=["date", "現金", "株式", "総資産"]).set_index("date")

def kpi(label, val, sub="", color="#d3e1ee"):
    return f'<div class="kpi"><div class="kl">{label}</div><div class="kv" style="color:{color}">{val}</div><div class="ks" style="color:{color}">{sub}</div></div>'

# ---------- サイドバー ----------
with st.sidebar:
    st.markdown('<div class="kl">SETTINGS</div>', unsafe_allow_html=True)
    pf["start_cash"] = st.number_input("開始時の現金(円)※既持ち株は含めない", 0, value=int(pf["start_cash"]), step=10000)
    pf["warn_day"] = st.number_input("警告: 前日比(%)がこれ以下", value=float(pf["warn_day"]), step=1.0)
    pf["warn_cost"] = st.number_input("警告: 取得単価比(%)がこれ以下", value=float(pf["warn_cost"]), step=1.0)
    pf["jp_colors"] = st.toggle("日本式の色（上昇=赤 / 下落=緑）", pf["jp_colors"])
    save(PF, pf)
    if st.button("株価を再取得"):
        st.cache_data.clear(); st.rerun()
    st.caption("終値は引け後(15:30以降)に再取得してください。")
UP, DN = ("#ff4d5e", "#19d68c") if pf["jp_colors"] else ("#19d68c", "#ff4d5e")
def sc(v): return UP if v > 0 else DN if v < 0 else "#d3e1ee"

st.markdown('<div class="term-title">PORTFOLIO MONITOR <span>// TSE · DAILY CLOSE</span></div>', unsafe_allow_html=True)

# ---------- 集計（全タブ共通） ----------
trades_all = all_trades()
codes = tuple(sorted({t["code"] for t in trades_all}))
px = fetch(codes, str(pd.Timestamp(pf["start_date"]).date() - timedelta(days=10))) if codes else {}
pos = positions(trades_all)
rows = []
for c, p in pos.items():
    if c not in px: continue
    cl = px[c]["Close"]; last = cl.iloc[-1]; prev = cl.iloc[-2] if len(cl) > 1 else last
    avg = p["cost"] / p["shares"]; val = last * p["shares"]
    rows.append({"銘柄": nm(c), "コード": c, "株数": p["shares"], "取得単価": avg, "終値": last, "前日終値": prev,
                 "前日比%": (last / prev - 1) * 100, "評価額": val, "含み損益": val - p["cost"],
                 "損益率%": (last / avg - 1) * 100, "終値日": cl.index[-1].date()})
df = pd.DataFrame(rows)
stock_val = df["評価額"].sum() if len(df) else 0.0
cash = pf["start_cash"] - sum((1 if t["side"] == "買" else -1) * t["shares"] * t["price"] for t in trades_all if not t["init"])
total = cash + stock_val
base0 = pf["start_cash"] + sum(x["shares"] * x["price"] for x in pf["holdings0"])  # 開始時の総資産
eq = equity_curve(px, "Close")

tab1, tabH, tab2, tab3, tab4 = st.tabs(["DASHBOARD", "既持ち", "売買", "検証", "CSV出力"])

# ---------- ダッシュボード ----------
def dark(fig, h):
    fig.update_layout(height=h, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(color="#8aa0b2", size=11), showlegend=False,
                      hoverlabel=dict(bgcolor="#0a151f", font_color="#d3e1ee"))
    fig.update_xaxes(gridcolor="#0f2b36", zeroline=False, linecolor="#0f2b36")
    fig.update_yaxes(gridcolor="#0f2b36", zeroline=False, linecolor="#0f2b36")
    return fig

with tab1:
    if not trades_all:
        st.info("「既持ち」タブで開始時点の保有株を入力してください。")
    else:
        miss = [c for c in codes if c not in px]
        if miss: st.error(f"株価を取得できない銘柄: {', '.join(miss)}")
        pnl = total - base0; pct = (total / base0 - 1) * 100 if base0 else 0
        day_pnl = float(((df["終値"] - df["前日終値"]) * df["株数"]).sum()) if len(df) else 0.0

        # 上段: 左=大グラフ / 右=KPI
        left, right = st.columns([3, 1], gap="small")
        with left.container(border=True):
            st.markdown('<div class="wt">CHART</div>', unsafe_allow_html=True)
            if eq is not None and len(eq):
                # 表示する系列をチェックで選ぶ（重複OK）
                opts = ["総資産", "株式合計", "現金"] + [nm(c) for c in df["コード"]]
                code_of = {nm(c): c for c in df["コード"]}
                ck = st.columns(6)
                chosen = [o for i, o in enumerate(opts) if ck[i % 6].checkbox(o, value=(o == "総資産"), key=f"ck_{o}")]
                mode = st.radio("表示", ["金額(円)", "指数(開始=100)"], horizontal=True, label_visibility="collapsed")
                # 銘柄ごとの評価額の推移
                tr = pd.DataFrame(trades_all); tr["date"] = pd.to_datetime(tr["date"])
                tr["dq"] = tr["side"].map({"買": 1, "売": -1}) * tr["shares"]
                pxs = pd.DataFrame({c: v["Close"] for c, v in px.items()}).sort_index().ffill()
                pxs = pxs.reindex(eq.index)
                qty = pd.DataFrame({c: [tr[(tr["code"] == c) & (tr["date"] <= d)]["dq"].sum() for d in eq.index]
                                    for c in df["コード"]}, index=eq.index)
                series = {"総資産": eq["総資産"], "株式合計": eq["株式"], "現金": eq["現金"]}
                for n, c in code_of.items():
                    series[n] = qty[c] * pxs[c]
                PAL = ["#ffb020", "#c77dff", "#4da3ff", "#19d68c", "#ff6b9d", "#ffd54a", "#7ee0ff", "#ff8a4d", "#a3e635", "#e879f9"]
                fig = go.Figure()
                for i, name in enumerate(chosen):
                    y = series[name]
                    if mode.startswith("指数"):
                        nz = y[y > 0]
                        if nz.empty: continue
                        y = y / nz.iloc[0] * 100
                    col = ACCENT if name == "総資産" else "#8aa0b2" if name in ("株式合計", "現金") else PAL[i % len(PAL)]
                    fig.add_trace(go.Scatter(x=[d.strftime("%m/%d") for d in eq.index], y=y, name=name, mode="lines+markers",
                                             line=dict(color=col, width=3 if name == "総資産" else 1.8, dash="dash" if name in ("株式合計", "現金") else "solid"),
                                             marker=dict(size=7, line=dict(color="#04060a", width=2)),
                                             hovertemplate="%{y:,.1f}" if mode.startswith("指数") else "%{y:,.0f}"))
                if mode.startswith("指数"):
                    fig.add_hline(y=100, line=dict(color="#5d7385", width=1, dash="dot"))
                dark(fig, 400)
                fig.update_layout(showlegend=True, legend=dict(orientation="h", y=1.08, x=0), hovermode="x unified")
                fig.update_yaxes(tickformat=",")
                fig.update_xaxes(type="category")
                if not chosen: st.caption("表示する項目にチェックを入れてください。")
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        with right:
            st.markdown(kpi("TOTAL ASSETS", f"{total:,.0f}", "JPY", ACCENT), unsafe_allow_html=True)
            st.markdown(kpi("P/L SINCE START", f"{pnl:+,.0f}", f"{pct:+.2f}%", sc(pnl)), unsafe_allow_html=True)
            st.markdown(kpi("TODAY", f"{day_pnl:+,.0f}", f"{day_pnl / (total - day_pnl) * 100:+.2f}%" if total else "", sc(day_pnl)), unsafe_allow_html=True)
            st.markdown(kpi("EQUITY / CASH", f"{stock_val:,.0f}", f"CASH {cash:,.0f} ({cash / total * 100:.1f}%)" if total else ""), unsafe_allow_html=True)

        if len(df):
            # 中段: 左=保有一覧 / 右=アラート + 構成比
            m1, m2 = st.columns([3, 1], gap="small")
            with m1.container(border=True):
                st.markdown('<div class="wt">POSITIONS</div>', unsafe_allow_html=True)
                view = df.drop(columns=["前日終値", "コード"])
                def colr(col): return [f"color:{sc(v)}" for v in col]
                def warn(r):
                    bad = r["前日比%"] <= pf["warn_day"] or r["損益率%"] <= pf["warn_cost"]
                    return ["background-color:rgba(255,176,32,.13)" if bad else ""] * len(r)
                st.dataframe(view.style.apply(warn, axis=1).apply(colr, subset=["前日比%", "含み損益", "損益率%"]).format(
                    {"取得単価": "{:,.1f}", "終値": "{:,.1f}", "前日比%": "{:+.2f}", "評価額": "{:,.0f}",
                     "含み損益": "{:+,.0f}", "損益率%": "{:+.2f}"}), use_container_width=True, hide_index=True,
                    height=min(38 * (len(view) + 1) + 3, 460))
                st.caption(f"最新の終値日: {max(v.index[-1] for v in px.values()).date()}")
            with m2.container(border=True):
                st.markdown('<div class="wt">ALERTS</div>', unsafe_allow_html=True)
                n = 0
                for _, r in df.iterrows():
                    if r["前日比%"] <= pf["warn_day"]:
                        st.markdown(f'<div class="alert">▼ {r["銘柄"]}  前日比 {r["前日比%"]:.1f}%</div>', unsafe_allow_html=True); n += 1
                    if r["損益率%"] <= pf["warn_cost"]:
                        st.markdown(f'<div class="alert">▼ {r["銘柄"]}  取得単価比 {r["損益率%"]:.1f}%</div>', unsafe_allow_html=True); n += 1
                if not n: st.caption("警告なし")
                st.markdown('<div class="wt" style="margin-top:14px">WEIGHT %</div>', unsafe_allow_html=True)
                w = pd.concat([df[["銘柄", "評価額"]], pd.DataFrame([{"銘柄": "現金", "評価額": cash}])]).sort_values("評価額")
                fw = go.Figure(go.Bar(x=w["評価額"] / total * 100, y=w["銘柄"], orientation="h", marker_color=ACCENT,
                                      hovertemplate="%{y} %{x:.1f}%<extra></extra>"))
                fw.update_xaxes(ticksuffix="%")
                st.plotly_chart(dark(fw, 30 * len(w) + 30), use_container_width=True, config={"displayModeBar": False})

            # 個別チャート: ローソク足 + 移動平均 + 取得単価 + 出来高
            with st.container(border=True):
                st.markdown('<div class="wt">STOCK CHART</div>', unsafe_allow_html=True)
                s1, s2, s3 = st.columns([2, 1, 3])
                pick = s1.selectbox("銘柄", list(df["コード"]), format_func=lambda c: f"{nm(c)} ({c})", label_visibility="collapsed")
                days = s2.selectbox("期間", [60, 120, 250], index=1, format_func=lambda n: f"直近{n}営業日", label_visibility="collapsed")
                mas = s3.multiselect("移動平均", [5, 25, 75], default=[5, 25, 75], format_func=lambda n: f"{n}日線", label_visibility="collapsed")
                lh = fetch((pick,), str(date.today() - timedelta(days=int(days * 1.6) + 120))).get(pick)
                if lh is None or lh.empty:
                    st.warning("チャート用の株価を取得できません。")
                else:
                    ma_c = {5: "#ffb020", 25: "#c77dff", 75: "#4da3ff"}
                    from plotly.subplots import make_subplots
                    fc = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[.75, .25], vertical_spacing=.03)
                    v = lh.tail(days); xs = [d.strftime("%Y-%m-%d") for d in v.index]
                    fc.add_trace(go.Candlestick(x=xs, open=v["Open"], high=v["High"], low=v["Low"], close=v["Close"], name="価格",
                                                increasing_line_color=UP, decreasing_line_color=DN,
                                                increasing_fillcolor=UP, decreasing_fillcolor=DN), row=1, col=1)
                    for n in mas:
                        fc.add_trace(go.Scatter(x=xs, y=lh["Close"].rolling(n).mean().tail(days), name=f"{n}日", mode="lines",
                                                line=dict(color=ma_c[n], width=1.4)), row=1, col=1)
                    avg_c = float(df.loc[df["コード"] == pick, "取得単価"].iloc[0])
                    fc.add_hline(y=avg_c, line=dict(color="#d3e1ee", width=1, dash="dot"), annotation_text=f"取得 {avg_c:,.0f}",
                                 annotation_font_color="#d3e1ee", row=1, col=1)
                    fc.add_trace(go.Bar(x=xs, y=v["Volume"], marker_color=[UP if c >= o else DN for o, c in zip(v["Open"], v["Close"])],
                                        name="出来高"), row=2, col=1)
                    dark(fc, 460); fc.update_layout(showlegend=True, legend=dict(orientation="h", y=1.04, x=0),
                                                    xaxis_rangeslider_visible=False)
                    fc.update_xaxes(type="category", nticks=10)
                    st.plotly_chart(fc, use_container_width=True, config={"displayModeBar": False})

            # 下段: 左=銘柄別の含み損益 / 右=今日の損益寄与
            b1, b2 = st.columns(2, gap="small")
            for box, ttl, col in ((b1, "UNREALIZED P/L (JPY)", "含み損益"), (b2, "TODAY'S P/L (JPY)", "本日損益")):
                d2 = df.assign(本日損益=(df["終値"] - df["前日終値"]) * df["株数"]).sort_values(col)
                with box.container(border=True):
                    st.markdown(f'<div class="wt">{ttl}</div>', unsafe_allow_html=True)
                    fb = go.Figure(go.Bar(x=d2[col], y=d2["銘柄"], orientation="h", marker_color=[sc(v) for v in d2[col]],
                                          hovertemplate="%{y} %{x:+,.0f}<extra></extra>"))
                    fb.update_xaxes(tickformat=",")
                    st.plotly_chart(dark(fb, 30 * len(d2) + 30), use_container_width=True, config={"displayModeBar": False})

# ---------- 既持ち（編集すると自動保存） ----------
def clean(v): return "" if pd.isna(v) else str(v).strip()

with tabH:
    st.markdown("開始時点ですでに持っている株です。**表を編集すると自動で保存**されます（行の追加・削除可。現金は減りません）。"
                "銘柄名は空欄なら自動で表示します。")
    if "h0_base" not in st.session_state:
        st.session_state.h0_base = pd.DataFrame(
            {"code": pd.Series([x["code"] for x in pf["holdings0"]], dtype=str),
             "name": pd.Series([pf["names"].get(x["code"], "") for x in pf["holdings0"]], dtype=str),
             "shares": pd.Series([x["shares"] for x in pf["holdings0"]], dtype=int),
             "price": pd.Series([x["price"] for x in pf["holdings0"]], dtype=float)})
    ed = st.data_editor(st.session_state.h0_base, key="h0_ed", num_rows="dynamic", use_container_width=True, column_config={
        "code": st.column_config.TextColumn("銘柄コード"), "name": st.column_config.TextColumn("銘柄名(任意)"),
        "shares": st.column_config.NumberColumn("株数", min_value=1, step=1),
        "price": st.column_config.NumberColumn("取得単価(円)", min_value=0.0)})
    ed = ed.dropna(subset=["code", "shares", "price"])
    new_h = [dict(code=clean(r.code).upper(), shares=int(r.shares), price=float(r.price)) for r in ed.itertuples() if clean(r.code)]
    new_names = dict(pf["names"])
    for r in ed.itertuples():
        if clean(r.code) and clean(r.name): new_names[clean(r.code).upper()] = clean(r.name)
    if new_h != pf["holdings0"] or new_names != pf["names"]:
        pf["holdings0"], pf["names"] = new_h, new_names
        save(PF, pf); st.rerun()

# ---------- 売買 ----------
with tab2:
    with st.form("trade", clear_on_submit=True):
        c1, c2, c3, c4, c5 = st.columns(5)
        d = c1.date_input("日付", date.today())
        code = c2.text_input("銘柄コード (例 7203)").strip().upper()
        side = c3.selectbox("売買", ["買", "売"])
        sh = c4.number_input("株数", 1, value=100, step=100)
        pr = c5.number_input("単価 (0=その日の終値)", 0.0, value=0.0)
        if st.form_submit_button("追加") and code:
            if pr == 0:
                h = fetch((code,), str(d - timedelta(days=10))).get(code)
                h = h[h.index <= pd.Timestamp(d)] if h is not None else None
                if h is None or h.empty:
                    st.error("終値を取得できません。単価を直接入力してください。"); st.stop()
                pr = float(h["Close"].iloc[-1])
            pf["trades"].append({"date": str(d), "code": code, "side": side, "shares": int(sh), "price": float(pr)})
            save(PF, pf); st.session_state.pop("tr_base", None); st.session_state.pop("tr_ed", None); st.rerun()
    st.caption("下の表は直接編集・行削除ができ、自動で保存されます。")
    if "tr_base" not in st.session_state:
        t0 = pd.DataFrame(pf["trades"], columns=["date", "code", "side", "shares", "price"])
        t0["date"] = pd.to_datetime(t0["date"]).dt.date
        st.session_state.tr_base = t0.astype({"code": str, "side": str, "shares": int, "price": float})
    te = st.data_editor(st.session_state.tr_base, key="tr_ed", num_rows="dynamic", use_container_width=True, column_config={
        "date": st.column_config.DateColumn("日付"), "code": st.column_config.TextColumn("銘柄コード"),
        "side": st.column_config.SelectboxColumn("売買", options=["買", "売"]),
        "shares": st.column_config.NumberColumn("株数", min_value=1, step=1),
        "price": st.column_config.NumberColumn("単価(円)", min_value=0.0)})
    te = te.dropna(subset=["date", "code", "side", "shares", "price"])
    new_t = [dict(date=str(pd.Timestamp(r.date).date()), code=clean(r.code).upper(), side=r.side, shares=int(r.shares),
                  price=float(r.price)) for r in te.itertuples() if clean(r.code)]
    if new_t != pf["trades"]:
        pf["trades"] = new_t; save(PF, pf); st.rerun()


# ---------- 検証 ----------
with tab3:
    st.markdown("デモ側の画面で見た値を入れると、**どの日のどの価格が使われたか**を照合します。")
    recs = load(VF, [])
    st.subheader("A. 約定価格の照合")
    c1, c2, c3, c4 = st.columns(4)
    vcode = c1.text_input("銘柄コード", key="vc").strip().upper()
    vd = c2.date_input("発注日", date.today(), key="vd")
    vt = c3.time_input("発注時刻", dtime(10, 0), key="vt")
    vp = c4.number_input("デモ側の約定価格", 0.0, step=1.0, key="vp")
    if st.button("価格を照合") and vcode and vp:
        h = fetch((vcode,), str(vd - timedelta(days=14))).get(vcode)
        if h is None:
            st.error("取得失敗")
        else:
            i = h.index.searchsorted(pd.Timestamp(vd)); cand = []
            def add(k, col, name):
                if 0 <= k < len(h):
                    cand.append((f"{h.index[k].date()} {name}", float(h[col].iloc[k])))
            add(i - 1, "Close", "終値(直前営業日)"); add(i, "Open", "始値(発注日/次営業日)")
            add(i, "Close", "終値(発注日/次営業日)"); add(i + 1, "Open", "始値(翌営業日)"); add(i + 1, "Close", "終値(翌営業日)")
            it = intraday(vcode)
            if it is not None and 0 <= i < len(h):
                day = h.index[i].date()
                sub = it[(it.index.date == day) & (it.index.time <= dtime(15, 0))]
                if len(sub): cand.append((f"{day} 15:00時点の価格(1分足)", float(sub["Close"].iloc[-1])))
            r = pd.DataFrame(cand, columns=["候補", "価格"]); r["差"] = r["価格"] - vp
            r["一致"] = r["差"].abs() < 0.5
            st.dataframe(r, use_container_width=True, hide_index=True)
            hit = r[r["一致"]]["候補"].tolist()
            msg = f"[約定] {vcode} 発注{vd} {vt:%H:%M} 価格{vp} → " + ("一致: " + " / ".join(hit) if hit else "候補に一致なし")
            if LOG.exists():
                lg = pd.read_csv(LOG, parse_dates=["time"]); lg = lg[(lg.code.astype(str) == vcode) & (lg.time.dt.date == vd)]
                if len(lg):
                    near = lg.assign(差=(lg.price - vp).abs()).sort_values("差").head(3)
                    st.caption("ロガー記録で約定価格に近い値"); st.dataframe(near, hide_index=True)
            recs.append(msg); save(VF, recs); st.success(msg)

    st.subheader("B. 順位反映の照合")
    c1, c2, c3 = st.columns(3)
    rd = c1.date_input("確認した日", date.today(), key="rd"); rt = c2.time_input("確認時刻", dtime(18, 0), key="rt")
    rv = c3.number_input("順位表に出ていた総資産(円)", 0.0, step=1000.0, key="rv")
    if st.button("評価額を照合") and rv:
        ec, eo = equity_curve(px, "Close"), equity_curve(px, "Open")
        if ec is None:
            st.error("売買入力と株価が必要です")
        else:
            e = pd.concat([ec.reset_index().assign(評価基準="終値評価"), eo.reset_index().assign(評価基準="始値評価")], ignore_index=True)
            e["差"] = e["総資産"] - rv; e["date"] = e["date"].dt.date
            near = e.loc[e["差"].abs().sort_values().index].head(4)[["date", "評価基準", "現金", "株式", "総資産", "差"]]
            st.dataframe(near.style.format({"現金": "{:,.0f}", "株式": "{:,.0f}", "総資産": "{:,.0f}", "差": "{:+,.0f}"}), hide_index=True)
            n0 = near.iloc[0]
            msg = f"[順位] {rd} {rt:%H:%M}確認 {rv:,.0f}円 → 最も近い: {n0['date']} {n0['評価基準']} (差{n0['差']:+,.0f})"
            recs.append(msg); save(VF, recs); st.success(msg)
            st.caption("差が小さい行が、その日・その基準で評価された可能性が高いです（売買入力がデモ側と同じ前提）。")
    if recs:
        st.subheader("検証ログ"); st.write("\n\n".join(recs[-15:]))
        if st.button("ログを消去"): save(VF, []); st.rerun()

# ---------- CSV出力 ----------
with tab4:
    st.markdown("LLMに貼る・添付する用です。列名は英語、単位は列名に明記、日付はISO形式、1行1レコードにしています。")
    if not trades_all or not len(df):
        st.info("データがありません。")
    else:
        r2 = lambda x: round(float(x), 2)
        P = pd.DataFrame([{
            "asset_type": "STOCK", "code": r["コード"], "name": r["銘柄"], "shares": int(r["株数"]), "avg_cost_jpy": r2(r["取得単価"]),
            "last_close_jpy": r2(r["終値"]), "last_close_date": str(r["終値日"]), "prev_close_jpy": r2(r["前日終値"]),
            "day_change_pct": r2(r["前日比%"]), "market_value_jpy": round(r["評価額"]),
            "unrealized_pnl_jpy": round(r["含み損益"]), "unrealized_pnl_pct": r2(r["損益率%"]),
            "weight_pct": r2(r["評価額"] / total * 100)} for _, r in df.iterrows()])
        P = pd.concat([P, pd.DataFrame([{"asset_type": "CASH", "code": "CASH", "market_value_jpy": round(cash),
                                         "weight_pct": r2(cash / total * 100)}])], ignore_index=True)
        T = pd.DataFrame([{"trade_id": i + 1, "date": t["date"], "code": t["code"],
                           "side": "BUY" if t["side"] == "買" else "SELL", "shares": t["shares"],
                           "price_jpy": r2(t["price"]), "source": "initial_holding" if t["init"] else "manual_entry"}
                          for i, t in enumerate(trades_all)])
        E = pd.DataFrame()
        if eq is not None and len(eq):
            E = eq.rename(columns={"現金": "cash_jpy", "株式": "stock_value_jpy", "総資産": "total_assets_jpy"}).round(0).reset_index()
            E["date"] = E["date"].dt.date.astype(str)
            E["daily_return_pct"] = (eq["総資産"].pct_change() * 100).round(2).values
            E["cumulative_return_pct"] = ((eq["総資産"] / base0 - 1) * 100).round(2).values
            E["drawdown_from_peak_pct"] = ((eq["総資産"] / eq["総資産"].cummax() - 1) * 100).round(2).values
        H = pd.concat([v.reset_index().rename(columns={"index": "date", "Date": "date"}).assign(code=c) for c, v in px.items()])
        H["date"] = pd.to_datetime(H["date"]).dt.date.astype(str)
        H = H[["date", "code", "Open", "High", "Low", "Close", "Volume"]].round(2)
        H.columns = ["date", "code", "open_jpy", "high_jpy", "low_jpy", "close_jpy", "volume"]
        csv = lambda x: x.to_csv(index=False)
        now = datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")
        meta = f"""# PORTFOLIO SNAPSHOT
generated_at: {now}
currency: JPY
market: Tokyo Stock Exchange (daily data)
contest_start_date: {pf['start_date']}
starting_total_assets_jpy: {base0:,.0f}
current_total_assets_jpy: {total:,.0f}
trade_price_rule: 売買は当日終値で約定する前提。manual_entryで単価を手入力した取引は入力値。
valuation_rule: 資産評価は各日の終値。weight_pctは総資産に対する割合。
price_source: Yahoo Finance (yfinance)。終値は引け後に確定、日中は暫定値の可能性。
files: positions(現在の保有と損益) / trades(売買履歴) / equity_history(日次の資産推移) / price_history(日足)
"""
        whole = meta + "\n## positions\n" + csv(P) + "\n## trades\n" + csv(T) + "\n## equity_history\n" + csv(E) + "\n## price_history\n" + csv(H)
        st.download_button("全部入り（1ファイル・LLMに貼る用）", whole, "llm_snapshot.txt", "text/plain", type="primary")
        b = st.columns(4)
        b[0].download_button("positions.csv", csv(P), "positions.csv", "text/csv")
        b[1].download_button("trades.csv", csv(T), "trades.csv", "text/csv")
        b[2].download_button("equity_history.csv", csv(E), "equity_history.csv", "text/csv")
        b[3].download_button("price_history.csv", csv(H), "price_history.csv", "text/csv")
        with st.expander("プレビュー（positions）"):
            st.dataframe(P, hide_index=True, use_container_width=True)
