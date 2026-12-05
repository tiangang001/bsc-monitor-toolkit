// Hourly scanner: find new Agent-ID gated contracts that allow a zero-value mint.
// Output: hourly/new_candidates.json  [{address, k}]  (k = max free count 1|2)
import fs from "node:fs";
import { keccak_256 } from "file:///C:/Users/Administrator/AppData/Roaming/npm/node_modules/@binance/agentic-wallet/node_modules/@noble/hashes/sha3.js";

const enc = new TextEncoder();
const sel = (s) => "0x" + Buffer.from(keccak_256(enc.encode(s))).subarray(0, 4).toString("hex");
const padN = (v) => BigInt(v).toString(16).padStart(64, "0");

const WS = "C:/Users/Administrator/Documents/deepseek-harness/default-workspace/hourly";
const LOGNODE = "https://bsc.blockrazor.xyz";
const NODE = "https://bsc-rpc.publicnode.com";
const REG = "60b9262456de011f7d15a54cdd8c48baaa8b022f";
const ME = "0x810cd0ccff0a992f4b0e74c9890a9faa38c0e20a";
const TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef";
const ZERO = "0x" + "0".repeat(64);

const statePath = WS + "/state.json";
const outPath = WS + "/new_candidates.json";
const logPath = WS + "/scan.log";
const log = (m) => fs.appendFileSync(logPath, `[${new Date().toISOString()}] ${m}\n`);

async function rpc(url, method, params, tries = 4) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
      });
      const j = await r.json();
      if (j.error && /limit|rate|too many|busy/i.test(j.error.message || "")) {
        await new Promise(r => setTimeout(r, 600 * (i + 1)));
        continue;
      }
      return j;
    } catch {
      await new Promise(r => setTimeout(r, 500 * (i + 1)));
    }
  }
  return null;
}

const state = fs.existsSync(statePath) ? JSON.parse(fs.readFileSync(statePath, "utf8").replace(/^\uFEFF/, "")) : {};
let head = null;
for (let attempt = 0; attempt < 5 && (!head || !head.result); attempt++) {
  head = await rpc(NODE, "eth_blockNumber", []);
  if (!head || !head.result) await new Promise((r) => setTimeout(r, 1500 * (attempt + 1)));
}
if (!head || !head.result) {
  log("RPC 无响应（eth_blockNumber 为空），本轮跳过");
  process.exit(0);
}
const latest = parseInt(head.result, 16);
const LOOKBACK = Number(process.argv[2] || 800);   // 800 blocks ≈ 10 min of BSC blocks
const from = Math.max(0, latest - LOOKBACK);
log(`scan ${from}..${latest}`);

const seen = new Set();
for (let s = from; s <= latest; s += 25) {
  const e = Math.min(s + 24, latest);
  const r = await rpc(LOGNODE, "eth_getLogs", [{ topics: [TRANSFER, ZERO], fromBlock: "0x" + s.toString(16), toBlock: "0x" + e.toString(16) }]);
  if (r?.result) for (const l of r.result) seen.add(l.address.toLowerCase());
}
log(`distinct=${seen.size}`);

const fresh = [...seen].filter(a => !state[a]);
log(`fresh=${fresh.length}`);

const cands = [];
for (const a of fresh) {
  state[a] = new Date().toISOString();
  const code = await rpc(NODE, "eth_getCode", [a, "latest"]);
  if (!code?.result || !code.result.toLowerCase().includes(REG)) continue;
  let k = 0;
  for (let n = 5; n >= 1; n--) {
    const r = await rpc(NODE, "eth_call", [{ from: ME, to: a, data: sel("mint(uint256)") + padN(n), value: "0x0" }, "latest"]);
    if (r && !r.error) { k = n; break; }
  }
  if (k === 0) {
    const r0 = await rpc(NODE, "eth_call", [{ from: ME, to: a, data: sel("mint()"), value: "0x0" }, "latest"]);
    if (r0 && !r0.error) k = -1;
  }
  if (k !== 0) cands.push({ address: a, k });
}
log(`candidates=${cands.length}`);

fs.writeFileSync(outPath, JSON.stringify(cands, null, 2));
fs.writeFileSync(statePath, JSON.stringify(state, null, 2));
log(`done candidates=${cands.length} stateSize=${Object.keys(state).length}`);


