from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


def _load_from_path():
    root = Path(__file__).resolve().parents[1]
    path = root / "shkeeper" / "services" / "autoconvert_service.py"
    spec = importlib.util.spec_from_file_location("shkeeper_services_autoconvert_testonly", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    from shkeeper.services import autoconvert_service as ac
except Exception:  # noqa: BLE001 — shkeeper/__init__ pulls Flask/DB; tests only need this module
    ac = _load_from_path()

MERCHANT = "0x5f2dAbA9EA8B95d86195412A24F3Ab0168791696"
TRON_REFUND = "TMU5sNt14d6B6nX3wuJs9rCKHLcKbHU9No"


class FakeResponse:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


class TestBuildRequest(unittest.TestCase):
    def test_btc_to_usdt_on_arbitrum(self) -> None:
        body = ac.build_request("BTC", "ARB-USDT", MERCHANT, "bc1qexamplerefund", "0.5")
        self.assertEqual(body["chain"], "bitcoin")
        self.assertEqual(body["sell_token"], "BTC")
        self.assertEqual(body["dest_chain"], "arbitrum")
        self.assertEqual(body["buy_token"], "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9")
        self.assertEqual(body["sell_amount"], "50000000")
        self.assertEqual(body["partner"], "shkeeper")

    def test_trc20_usdt_uses_sample_amount(self) -> None:
        body = ac.build_request("USDT", "ARB-USDT", MERCHANT, TRON_REFUND)
        self.assertEqual(body["chain"], "tron")
        self.assertEqual(body["sell_token"], "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t")
        self.assertEqual(body["sell_amount"], "100000000")

    def test_custom_target(self) -> None:
        body = ac.build_request("ETH", {"chain": "base", "token": "native"}, MERCHANT, MERCHANT, "1")
        self.assertEqual((body["dest_chain"], body["buy_token"], body["sell_amount"]), ("base", "native", "1000000000000000000"))

    def test_rejects_unsupported_and_same_coin(self) -> None:
        with self.assertRaises(ac.AutoconvertError):
            ac.build_request("XMR", "ARB-USDT", MERCHANT, "x")
        with self.assertRaises(ac.AutoconvertError):
            ac.build_request("USDT", "USDT", TRON_REFUND, TRON_REFUND)
        with self.assertRaises(ac.AutoconvertError):
            ac.build_request("ETH", "ARB-USDT", MERCHANT, "")
        with self.assertRaises(ac.AutoconvertError):
            ac.build_request("ETH", "NOPE", MERCHANT, MERCHANT)


class TestCreateConversionAddress(unittest.TestCase):
    def test_success_summary(self) -> None:
        sent = {}

        def post(url, json):
            sent["url"], sent["json"] = url, json
            return FakeResponse(201, {
                "deposit": {"address": "TEGLfkkqcNJnByur8J8MsQT8V5qFp1r5D1", "type": "open", "instructions": "Send USDT on Tron"},
                "sell": {"amount": "100000000", "amount_formatted": "100.0", "symbol": "USDT", "chain": "tron"},
                "buy": {"amount": "97316109", "amount_formatted": "97.316109", "min_amount": "95369787", "symbol": "USDT", "chain": "arbitrum", "recipient": MERCHANT.lower()},
                "fee": {"percent": "0.85%", "usd": 0.85, "share": {"partner": "shkeeper"}},
                "status": "https://qstate.tensorust.com/api/swap/deposit?address=TEGL",
                "disclosure": "Tensorust LLC charges 0.85%",
            })

        res = ac.create_conversion_address(post, "", "USDT", "ARB-USDT", MERCHANT, TRON_REFUND)
        self.assertEqual(sent["url"], ac.DEFAULT_API_URL)
        self.assertEqual(sent["json"]["partner"], "shkeeper")
        self.assertEqual(res["address"], "TEGLfkkqcNJnByur8J8MsQT8V5qFp1r5D1")
        self.assertEqual(res["fee"]["percent"], "0.85%")
        self.assertEqual(res["quote"]["buy"], "97.316109 USDT on arbitrum")
        self.assertEqual(res["quote"]["sell"], "100.0 USDT on tron")

    def test_service_error_is_raised(self) -> None:
        post = lambda url, json: FakeResponse(451, {"error": "address is sanctioned"})  # noqa: E731
        with self.assertRaisesRegex(ac.AutoconvertError, "sanctioned"):
            ac.create_conversion_address(post, "", "ETH", "ARB-USDT", MERCHANT, MERCHANT)


if __name__ == "__main__":
    unittest.main()
