from __future__ import annotations

import json
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from flask import Flask

from shkeeper import callback, db
from shkeeper.api_v1 import blp_v1
from shkeeper.models import (
    ExchangeRate,
    Invoice,
    InvoiceAddress,
    InvoiceStatus,
    Transaction,
    Wallet,
)
from shkeeper.modules.classes.crypto import Crypto
from shkeeper.services.webhook_hmac import verify_webhook


class TestConfirmationsNotification(unittest.TestCase):
    REQUIRED = 12
    URL = "https://shop.example/callback"

    def setUp(self) -> None:
        self.app = Flask(__name__)
        self.app.config.update(
            SQLALCHEMY_DATABASE_URI="sqlite://",
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
            CONFIRMATIONS_NOTIFICATION=True,
            NOTIFICATION_TASK_DELAY=0,
        )
        db.init_app(self.app)
        self.app.register_blueprint(blp_v1)
        ctx = self.app.app_context()
        ctx.push()
        self.addCleanup(ctx.pop)
        db.create_all()
        self.addCleanup(db.session.remove)

        wallet = Wallet(crypto="ETH", confirmations=self.REQUIRED, apikey="secret")
        invoice = Invoice(
            crypto="ETH",
            addr="0xabc",
            fiat="USD",
            external_id="order-1",
            callback_url=self.URL,
            amount_fiat=Decimal("1000"),
            amount_crypto=Decimal("0.5"),
            balance_fiat=Decimal("0"),
            balance_crypto=Decimal("0"),
            exchange_rate=Decimal("2000"),
            status=InvoiceStatus.UNPAID,
        )
        db.session.add_all([wallet, invoice, ExchangeRate(crypto="ETH", fiat="USD")])
        db.session.commit()
        db.session.add(InvoiceAddress(invoice_id=invoice.id, crypto="ETH", addr="0xabc"))
        db.session.commit()

        self.crypto = SimpleNamespace(
            crypto="ETH",
            wallet=wallet,
            precision=18,
            getaddrbytx=mock.Mock(),
            get_confirmations_by_txid=mock.Mock(),
        )
        for patcher in (
            mock.patch.dict(Crypto.instances, {"ETH": self.crypto}, clear=True),
            mock.patch("shkeeper.callback.requests.post"),
        ):
            started = patcher.start()
            self.addCleanup(patcher.stop)
        self.post = started
        self.post.return_value.status_code = 202

    def receive(self, confirmations: int):
        """The wallet service reports a payment."""
        self.crypto.getaddrbytx.return_value = [
            ("0xabc", Decimal("0.5"), confirmations, "receive")
        ]
        response = self.app.test_client().post(
            "/api/v1/walletnotify/ETH/0x1",
            headers={"X-Shkeeper-Backend-Key": "shkeeper"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "success")

    def run_task(self, confirmations: int) -> None:
        """What the scheduler does every minute."""
        self.crypto.get_confirmations_by_txid.return_value = confirmations
        callback.update_confirmations()
        callback.send_callbacks()
        callback.send_confirmations_callbacks()

    def sent(self) -> list[dict]:
        return [json.loads(call.kwargs["data"]) for call in self.post.call_args_list]

    def test_payment_is_announced_when_it_is_found(self) -> None:
        self.receive(2)
        self.assertEqual(
            self.sent(),
            [
                {
                    "status": "unconfirmed",
                    "external_id": "order-1",
                    "crypto": "ETH",
                    "addr": "0xabc",
                    "txid": "0x1",
                    "amount": "0.5",
                    "confirmations": 2,
                    "confirmations_required": self.REQUIRED,
                }
            ],
        )
        self.assertEqual(self.post.call_args.args, (self.URL,))

    def test_notification_is_signed(self) -> None:
        self.receive(2)
        call = self.post.call_args.kwargs
        self.assertTrue(
            verify_webhook(
                "secret",
                call["data"],
                timestamp=int(call["headers"]["X-Shkeeper-Timestamp"]),
                signature_hex=call["headers"]["X-Shkeeper-Signature"],
            )
        )

    def test_each_new_number_is_sent_once_and_then_the_normal_callback(self) -> None:
        self.receive(2)
        self.run_task(2)
        self.run_task(7)
        self.run_task(7)
        self.assertEqual([n["confirmations"] for n in self.sent()], [2, 7])
        self.assertFalse(Transaction.query.one().callback_confirmed)

        with mock.patch("shkeeper.callback.datetime") as clock:
            clock.now.return_value = callback.datetime.max
            self.run_task(self.REQUIRED)
        self.run_task(self.REQUIRED + 5)
        self.assertEqual(len(self.sent()), 3)
        self.assertEqual(self.sent()[-1]["status"], "PAID")
        self.assertTrue(Transaction.query.one().callback_confirmed)

    def test_refused_or_failed_notification_is_sent_again(self) -> None:
        self.post.side_effect = ConnectionError("offline")
        self.receive(2)
        self.post.side_effect = None
        self.post.return_value.status_code = 500
        self.run_task(2)
        self.post.return_value.status_code = 202
        self.run_task(2)
        self.run_task(2)
        self.assertEqual([n["confirmations"] for n in self.sent()], [2, 2, 2])

    def test_payment_with_enough_confirmations_only_gets_the_normal_callback(self):
        self.receive(self.REQUIRED)
        self.assertEqual([n["status"] for n in self.sent()], ["PAID"])

    def test_nothing_is_sent_when_it_is_off(self) -> None:
        self.app.config["CONFIRMATIONS_NOTIFICATION"] = False
        self.receive(2)
        self.post.assert_not_called()

    def test_replaced_transaction_is_not_announced(self) -> None:
        self.receive(2)
        self.run_task(-1)
        self.assertEqual([n["confirmations"] for n in self.sent()], [2])


if __name__ == "__main__":
    unittest.main()
