# BSC On-chain Monitor Toolkit

Open-source, self-hosted monitoring tools for BNB Smart Chain users. Built and maintained by an independent developer. MIT licensed.

## What it does

| Tool | Purpose |
|---|---|
| `freemint-scanner` | Scans new BSC blocks for free-mint contracts, deduplicates against a local state, and mints from allowlisted wallets |
| `floor-monitor` | Tracks NFT marketplace floor prices (daily-capacity pricing) for a specific collection and alerts on new lows |
| `token-watch` | Watches a token's DEX price across multiple pools and auto-sells when a threshold is crossed, with slippage protection |
| `dashboard` | Static dashboard (GitHub Pages) that publishes the monitor output as JSON + HTML |

## Why it matters

- **Free public data**: most BSC monitoring SaaS is paid; this toolkit runs on a laptop.
- **Education**: each module is small, readable, and documented so beginners can learn how on-chain monitoring works.
- **No custody**: tools never hold user funds; private keys stay in local files.

## Architecture

```
block scanner (JSON-RPC)  ->  candidate state (JSON)
        |                            |
        v                            v
  contract classifier  ->  mint executor (local signer)
        |
        v
  JSON output  ->  static dashboard (GitHub Pages)
```

## Quick start

```bash
git clone <repo>
cd bsc-monitor-toolkit
cp config.example.json config.json   # RPC endpoints, no keys
node scanner/scan.mjs
```

## Roadmap

- [x] Block scanner + candidate dedupe
- [x] Floor monitor with alert thresholds
- [x] DEX price watcher with pool comparison
- [ ] Web UI for configuration
- [ ] Multi-chain support (Base, Arbitrum)
- [ ] Documentation site

## License

MIT
