"""Firsto TapeOut 监控（Behemoth 日产能价 + TapeOut#30 参考）
日产能价 = 卖价(BNB) ÷ 预计24h产量(BEM)   —— 越低越便宜
只比较同规格：NAND4·LATCH0·2→1·S0 + verified + 24H
"""
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

WS = Path(r".\tapeout")
STATE = WS / "state.json"
ALERTS = WS / "alerts.jsonl"
P = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
H = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
     "Origin": "https://tapeout.firsto.ai", "Referer": "https://tapeout.firsto.ai/"}
BASE = "https://api-tapeout.firsto.ai"
OUR = "0x0000000000000000000000000000000000000000"
STRUCT = (4, 0, 2, 1, 0)

state = json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.exists() else {}


def log(m):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {m}", flush=True)


def fetch_all(proc):
    out, page, view, pages = [], 1, None, 1
    while page <= pages:
        url = f"{BASE}/v1/circuits?processorName={quote(proc)}&askPresence=listed&page={page}&pageSize=50"
        if view:
            url += "&viewId=" + quote(view, safe="")
        try:
            r = requests.get(url, headers=H, proxies=P, timeout=40)
            if r.status_code != 200:
                break
            d = r.json()
        except Exception:
            break
        view = d.get("viewId") or view
        pages = d.get("totalPages") or 1
        rows = d.get("rows") or []
        if not rows:
            break
        out += rows
        page += 1
    return out


def dc_price(x):
    """日产能价 = 卖价 / 预计24h产量(BEM)"""
    ba = x.get("bestAsk")
    mi = x.get("mining") or {}
    if not ba:
        return None
    try:
        price = int(ba["priceWei"]) / 1e18
        est = int(mi.get("estimated24hAtomic") or 0) / 1e8
        if est <= 0:
            return None
        return price / est
    except Exception:
        return None


def summarize(rows):
    mine, comp = [], []
    for x in rows:
        mi = x.get("mining") or {}
        key = (int(x.get("directNand") or -1), int(x.get("directLatch") or -1),
               int(x.get("inputCount") or -1), int(x.get("outputCount") or -1),
               int(x.get("stateCount") or -1))
        if key != STRUCT or mi.get("status") != "verified" or str(mi.get("weight")) != "24":
            continue
        dc = dc_price(x)
        if dc is None:
            continue
        owner = (x.get("owner") or "").lower()
        item = {"tokenId": x.get("tokenId"), "owner": owner, "dc": round(dc, 4),
                "price": round(int(x["bestAsk"]["priceWei"]) / 1e18, 6),
                "askId": x["bestAsk"].get("id")}
        (mine if owner == OUR else comp).append(item)
    comp.sort(key=lambda c: c["dc"])
    return mine, comp


beh = fetch_all("Behemoth")
mine, comp = summarize(beh)
tap = fetch_all("TapeOut")
tap_dcs = sorted(d for d in (dc_price(x) for x in tap) if d)

# Behemoth 全市场（不限规格）最低日产能价
all_offers = []
my_offers = []
for x in beh:
    d = dc_price(x)
    if d is None:
        continue
    mi = x.get("mining") or {}
    rec = {"dc": round(d, 4), "tokenId": x.get("tokenId"),
           "price": round(int(x["bestAsk"]["priceWei"]) / 1e18, 6),
           "owner": (x.get("owner") or "").lower(),
           "weight": mi.get("weight"), "status": mi.get("status")}
    if rec["owner"] == OUR:
        my_offers.append(rec)
    elif mi.get("status") == "verified":
        all_offers.append(rec)
all_offers.sort(key=lambda r: r["dc"])
my_offers.sort(key=lambda r: r["dc"])
beh_floor = all_offers[0] if all_offers else None
my_floor = my_offers[0] if my_offers else None

my_dc = min((m["dc"] for m in mine), default=None)
floor_dc = comp[0]["dc"] if comp else None
tap_dc = tap_dcs[0] if tap_dcs else None
log("Behemoth %d 条 | 别人最低 %s | 我们 %d 单最低 %s | 同规格竞争 %d 单 %s | TapeOut#30 %s" % (len(beh), beh_floor, len(my_offers), my_floor, len(comp), floor_dc, round(tap_dc, 4) if tap_dc else None))

new_floor_alert = None
if beh_floor:
    prev = state.get("beh_floor_dc")
    if prev is None or beh_floor["dc"] < float(prev) - 1e-9:
        new_floor_alert = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "type": "behemoth_new_low",
            "dc": beh_floor["dc"],
            "prev": prev,
            "price": beh_floor["price"],
            "tokenId": beh_floor["tokenId"],
            "owner": beh_floor["owner"],
            "weight": beh_floor["weight"],
            "status": beh_floor["status"],
        }
        log("ALERT Behemoth 新低日产能价 %s（此前 %s）" % (beh_floor["dc"], prev))

alerts = []
if new_floor_alert:
    alerts.append(new_floor_alert)
if my_dc and floor_dc is not None and floor_dc < my_dc - 1e-9:
    seen = {a.get("askId") for a in (state.get("comp_seen") or [])}
    for c in comp:
        if c["dc"] >= my_dc or c["askId"] in seen:
            continue
        a = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "type": "undercut_dc",
             "our_dc": my_dc, "their_dc": c["dc"], "their_price": c["price"],
             "tokenId": c["tokenId"], "owner": c["owner"], "askId": c["askId"]}
        alerts.append(a)
        log(f"ALERT 日产能价被卷：{c['owner'][:10]}… {c['dc']} BNB/日产量（我们 {my_dc}）")
        if len(alerts) >= 5:
            break

with ALERTS.open("a", encoding="utf-8") as f:
    for a in alerts:
        f.write(json.dumps(a, ensure_ascii=False) + "\n")

if not beh:
    state["fetch_error_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state["fetch_error"] = "Behemoth 返回 0 条（API 不可达/被 Cloudflare 拦截/代理断开），保留上次数据"
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    log("抓取失败：保留上次数据，不覆盖地板价")
    raise SystemExit(0)

state.update({
    "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    "fetch_error": "",
    "behemoth_listed": len(beh), "my_count": len(mine), "my_dc_min": my_dc,
    "comp_count": len(comp), "floor_dc": floor_dc, "cheapest": comp[:5],
    "tapeout30_dc": tap_dc, "tapeout30_listed": len(tap),
    "beh_floor": beh_floor, "beh_floor_dc": beh_floor["dc"] if beh_floor else None,
    "my_floor": my_floor, "my_floor_dc": my_floor["dc"] if my_floor else None,
    "comp_seen": [{"askId": c["askId"], "dc": c["dc"]} for c in comp[:200]],
    "alerts_last_run": alerts,
})
STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
log(f"完成：新告警 {len(alerts)}")
