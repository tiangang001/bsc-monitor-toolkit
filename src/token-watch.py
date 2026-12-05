"""BEM 监控与自动卖出（修正池子/路由）"""
import json
import os
import sys
import time
from pathlib import Path

from eth_utils import keccak
from web3 import Web3

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

WS = Path(r".")
KEYS = Path(os.environ.get("DSH_KEY_DIR", r"./keys"))

TA = WS / "tapeout"
TA.mkdir(exist_ok=True)
STATE = TA / "bem_state.json"
ALERTS = TA / "bem_alerts.jsonl"
KEY_FILE = KEYS / "wallet.key"

THRESHOLD = 20.0
WALLET = "0x0000000000000000000000000000000000000000"
BEM = "0x5ce033b2bfca3af30b3e8c8457deaf776a8b695a"
USDT = "0x55d398326f99059ff775485246999027b3197955"
ROUTER = "0x13f4EA83D0bd40E75C8222255bc855a974568Dd4"
POOLS = {"0.01%": 100, "1%": 10000}

w3 = Web3(Web3.HTTPProvider("https://bsc-dataseed.bnbchain.org", request_kwargs={"timeout": 30}))
sel = lambda s: "0x" + keccak(text=s)[:4].hex()
padA = lambda a: "0" * 24 + a[2:].lower()

state = json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.exists() else {}


def log(m):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {m}", flush=True)


def quote(amount_raw, fee):
    params = ("0" * 24 + BEM[2:] + "0" * 24 + USDT[2:] + format(fee, "064x") +
              "0" * 24 + WALLET[2:] + format(amount_raw, "064x") + format(0, "064x") + format(0, "064x"))
    data = sel("exactInputSingle((address,address,uint24,address,uint256,uint256,uint160))") + params
    r = w3.eth.call({"from": Web3.to_checksum_address(WALLET),
                     "to": Web3.to_checksum_address(ROUTER), "data": data})
    return int.from_bytes(r, "big")


def balance_raw():
    r = w3.eth.call({"to": Web3.to_checksum_address(BEM), "data": sel("balanceOf(address)") + padA(WALLET)})
    return int.from_bytes(r, "big")


def send(tx):
    acct = w3.eth.account.from_key(KEY_FILE.read_text(encoding="utf-8").strip())
    tx["from"] = acct.address
    tx["nonce"] = w3.eth.get_transaction_count(acct.address)
    tx["gasPrice"] = int(w3.eth.gas_price * 1.2)
    tx["chainId"] = 56
    tx.setdefault("gas", w3.eth.estimate_gas(tx))
    signed = acct.sign_transaction(tx)
    h = w3.eth.send_raw_transaction(signed.raw_transaction)
    return w3.eth.wait_for_transaction_receipt(h, timeout=240)


bal = balance_raw()
bal_h = bal / 1e8
price, best_fee, best_out = None, None, 0
for name, fee in POOLS.items():
    try:
        out = quote(bal, fee)
        p = out / 1e18 / bal_h if bal_h > 0 else 0
        log(f"池 {name}: 全卖可得 {out/1e18:.2f} USDT（单价 ${p:.2f}）")
        if out > best_out:
            best_out, best_fee, price = out, fee, p
    except Exception as e:
        log(f"池 {name} 报价失败 {str(e)[:60]}")

usd_val = best_out / 1e18 if best_out else None
log(f"采用 {best_fee} | BEM ${price:.2f} | {bal_h:.6f} 枚 ≈ ${usd_val:.2f}")

result = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "price_usd": round(price, 4) if price else None,
          "balance": bal_h, "value_usd": round(usd_val, 2) if usd_val else None,
          "pool_fee": best_fee, "sold": False}

if price and price >= THRESHOLD and bal_h > 0:
    log(f"达到 ${THRESHOLD}（现 ${price:.2f}），卖出 {bal_h:.4f} BEM")
    try:
        allow = int.from_bytes(w3.eth.call({"to": Web3.to_checksum_address(BEM),
                                            "data": sel("allowance(address,address)") + padA(WALLET) + padA(ROUTER)}), "big")
        if allow < bal:
            rc = send({"to": Web3.to_checksum_address(BEM),
                       "data": sel("approve(address,uint256)") + padA(ROUTER) + format(bal * 2, "064x")})
            log(f"授权 tx={rc.transactionHash.hex()}")
        min_out = int(best_out * 0.97)
        params = ("0" * 24 + BEM[2:] + "0" * 24 + USDT[2:] + format(best_fee, "064x") +
                  "0" * 24 + WALLET[2:] + format(bal, "064x") + format(min_out, "064x") + format(0, "064x"))
        data = sel("exactInputSingle((address,address,uint24,address,uint256,uint256,uint160))") + params
        rc = send({"to": Web3.to_checksum_address(ROUTER), "data": data})
        out = None
        for lg in rc.logs:
            if lg["address"].lower() == USDT.lower() and lg["data"]:
                out = int.from_bytes(lg["data"], "big") / 1e18
        result.update({"sold": True, "tx": rc.transactionHash.hex(), "usdt_out": out, "status": rc.status})
        log(f"卖出成功 tx={rc.transactionHash.hex()} 到账 {out} USDT")
    except Exception as e:
        result["error"] = str(e)[:300]
        log(f"卖出失败 {str(e)[:200]}")
    with ALERTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False) + "\n")

state.update({"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "threshold": THRESHOLD, **result})
STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
