"""Auto-convert autopayouts into another coin or chain (issue #191).

A conversion address is a deposit address from qstate swap (https://qstate.tensorust.com/#swap). Whatever an
autopayout sends to it is converted through Relay and delivered to the merchant's own address in the target coin,
for example incoming BTC, ETH or TRC-20 USDT delivered as USDT on Arbitrum. SHKeeper keeps using its normal payout:
the conversion address is just another payout destination. No funds are held by the service; deposits that cannot
be converted go back to refund_to.

Fee: 0.85% of each converted amount, taken through Relay's app fee and already inside the quoted output; half of it
goes to SHKeeper (partner "shkeeper"). Every quote returns the fee and a disclosure.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

DEFAULT_API_URL = "https://qstate.tensorust.com/api/swap/deposit"
PARTNER_ID = "shkeeper"

# SHKeeper crypto -> (qstate chain, token, decimals, sample amount used to price the quote)
SOURCES: dict[str, tuple[str, str, int, str]] = {
    "BTC": ("bitcoin", "BTC", 8, "0.002"),
    "ETH": ("ethereum", "native", 18, "0.05"),
    "ETH-USDT": ("ethereum", "0xdAC17F958D2ee523a2206206994597C13D831ec7", 6, "100"),
    "ETH-USDC": ("ethereum", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", 6, "100"),
    "ETH-DAI": ("ethereum", "0x6B175474E89094C44Da98b954EedeAC495271d0F", 18, "100"),
    "ARBETH": ("arbitrum", "native", 18, "0.05"),
    "ARB-USDC": ("arbitrum", "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", 6, "100"),
    "OPETH": ("optimism", "native", 18, "0.05"),
    "OP-USDC": ("optimism", "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85", 6, "100"),
    "OP-USDT": ("optimism", "0x94b008aA00579c1307B0EF2c499aD98a8ce58e58", 6, "100"),
    "MATIC": ("polygon", "native", 18, "200"),
    "POLYGON-USDC": ("polygon", "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359", 6, "100"),
    "POLYGON-USDT": ("polygon", "0xc2132D05D31c914a87C6611C10748AEb04B58e8F", 6, "100"),
    "BNB": ("bsc", "native", 18, "0.2"),
    "BNB-USDT": ("bsc", "0x55d398326f99059fF775485246999027B3197955", 18, "100"),
    "BNB-USDC": ("bsc", "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d", 18, "100"),
    "AVAX": ("avalanche", "native", 18, "5"),
    "AVALANCHE-USDC": ("avalanche", "0xB97EF9Ef8734C71904D8002F8b6Bc66Dd9c48a6E", 6, "100"),
    "AVALANCHE-USDT": ("avalanche", "0x9702230A8Ea53601f5cD2dc00fDBc13d4dF4A8c7", 6, "100"),
    "SOL": ("solana", "SOL", 9, "1"),
    "SOLANA-USDC": ("solana", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", 6, "100"),
    "SOLANA-USDT": ("solana", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", 6, "100"),
    "TRX": ("tron", "TRX", 6, "500"),
    "USDT": ("tron", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", 6, "100"),
    "USDC": ("tron", "TEkxiTehnzSmSe2XqrBj4w32RUN966rdz8", 6, "100"),
}

# Targets offered in the wallet page; any (chain, token) pair qstate swap supports can be passed through the API.
TARGETS: dict[str, tuple[str, str, str]] = {
    "ARB-USDT": ("arbitrum", "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9", "USDT on Arbitrum"),
    "ARB-USDC": ("arbitrum", "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "USDC on Arbitrum"),
    "BASE-USDC": ("base", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "USDC on Base"),
    "ETH-USDT": ("ethereum", "0xdAC17F958D2ee523a2206206994597C13D831ec7", "USDT on Ethereum"),
    "ETH-USDC": ("ethereum", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "USDC on Ethereum"),
    "POLYGON-USDT": ("polygon", "0xc2132D05D31c914a87C6611C10748AEb04B58e8F", "USDT on Polygon"),
    "BNB-USDT": ("bsc", "0x55d398326f99059fF775485246999027B3197955", "USDT on BNB Chain"),
    "SOLANA-USDC": ("solana", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "USDC on Solana"),
    "USDT": ("tron", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", "USDT on Tron"),
    "BTC": ("bitcoin", "BTC", "BTC"),
}


class AutoconvertError(Exception):
    pass


def to_base_units(amount: str | Decimal, decimals: int) -> str:
    value = Decimal(str(amount))
    if value <= 0:
        raise AutoconvertError("amount must be positive")
    return str(int(value.scaleb(decimals).to_integral_value()))


def build_request(
    crypto_name: str,
    target: str | dict[str, str],
    recipient: str,
    refund_to: str,
    amount: str | Decimal | None = None,
) -> dict[str, Any]:
    """The qstate swap deposit request for converting `crypto_name` payouts into `target`."""
    if crypto_name not in SOURCES:
        raise AutoconvertError(f"{crypto_name} cannot be auto-converted (supported: {', '.join(sorted(SOURCES))})")
    chain, token, decimals, sample = SOURCES[crypto_name]
    if isinstance(target, dict):
        dest_chain, buy_token = target.get("chain"), target.get("token")
        if not dest_chain or not buy_token:
            raise AutoconvertError("target needs chain and token")
    elif target in TARGETS:
        dest_chain, buy_token, _ = TARGETS[target]
    else:
        raise AutoconvertError(f"unknown target {target!r} (presets: {', '.join(TARGETS)})")
    if dest_chain == chain and str(buy_token).lower() == str(token).lower():
        raise AutoconvertError("target is the same coin on the same chain")
    if not recipient or not refund_to:
        raise AutoconvertError("recipient and refund_to are required")
    return {
        "chain": chain,
        "sell_token": token,
        "dest_chain": dest_chain,
        "buy_token": buy_token,
        "recipient": recipient.strip(),
        "refund_to": refund_to.strip(),
        "sell_amount": to_base_units(amount if amount else sample, decimals),
        "partner": PARTNER_ID,
    }


def summarize(resp: dict[str, Any]) -> dict[str, Any]:
    """The parts of the qstate response shown to the merchant."""
    deposit = resp.get("deposit") or {}
    buy = resp.get("buy") or {}
    sell = resp.get("sell") or {}
    fee = resp.get("fee") or {}
    return {
        "address": deposit.get("address"),
        "type": deposit.get("type"),
        "instructions": deposit.get("instructions"),
        "quote": {
            "sell": f"{sell.get('amount_formatted') or sell.get('amount')} {sell.get('symbol')} on {sell.get('chain')}",
            "buy": f"{buy.get('amount_formatted') or buy.get('amount')} {buy.get('symbol')} on {buy.get('chain')}",
            "recipient": buy.get("recipient"),
        },
        "fee": {"percent": fee.get("percent"), "usd": fee.get("usd"), "share": fee.get("share")},
        "status_url": resp.get("status"),
        "disclosure": resp.get("disclosure"),
    }


def create_conversion_address(post, api_url: str, crypto_name: str, target, recipient: str, refund_to: str, amount=None) -> dict[str, Any]:
    """Ask qstate swap for a conversion address. `post` is a requests-style post function."""
    body = build_request(crypto_name, target, recipient, refund_to, amount)
    r = post(api_url or DEFAULT_API_URL, json=body)
    try:
        data = r.json()
    except ValueError:
        raise AutoconvertError(f"conversion service returned HTTP {r.status_code}")
    if r.status_code >= 400 or not (data.get("deposit") or {}).get("address"):
        raise AutoconvertError(data.get("error") or f"conversion service returned HTTP {r.status_code}")
    return summarize(data)
