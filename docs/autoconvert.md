# Auto-convert payouts

Autopayouts can be delivered in another coin or chain, for example incoming BTC, ETH or TRC-20 USDT paid out as USDT on Arbitrum (issue #191).

On the wallet page, under **Autopayout Policy**, pick a target in **Convert to**, enter the address that should receive it and a refund address for the wallet's own coin, then **Create conversion address**. SHKeeper adds a conversion address to the payout destinations and puts it in **Destination**; save the policy as usual. Every autopayout sent to that address is converted and delivered to your address.

- Conversion addresses come from [qstate swap](https://qstate.tensorust.com/#swap) and are filled by [Relay](https://docs.relay.link/features/deposit-addresses). Nothing is held by either service: amounts that cannot be converted (for example, too small to cover network costs) go back to the refund address.
- Fee: 0.85% of each converted amount, inside the quoted output. Half of it goes to the SHKeeper project. The page shows the quote and the fee before you save. Network and bridge costs of the route are also inside the quote.
- Supported wallets: BTC, ETH, BNB, MATIC, AVAX, ARBETH, OPETH, SOL, TRX and their USDT/USDC/DAI tokens. Targets: any coin on Ethereum, Arbitrum, Base, Optimism, Polygon, BNB Chain, Avalanche, Linea, Solana, Tron or Bitcoin.
- Set `AUTOCONVERT_API_URL` to use another deployment of the same API.

API (logged-in session):

```
POST /api/v1/<crypto>/autoconvert
{"target": "ARB-USDT", "recipient": "0x...", "refund_to": "<address of the wallet's coin>"}
```

`target` is a preset (`ARB-USDT`, `ARB-USDC`, `BASE-USDC`, `ETH-USDT`, `ETH-USDC`, `POLYGON-USDT`, `BNB-USDT`, `SOLANA-USDC`, `USDT` on Tron, `BTC`) or `{"chain": "...", "token": "..."}`. The response has the conversion `address`, the `quote`, the `fee` and `status_url`, which lists each converted deposit with its transactions.
