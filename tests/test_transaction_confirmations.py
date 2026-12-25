from __future__ import annotations

import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from flask import Flask

from shkeeper import callback, db
from shkeeper.models import (
    Invoice,
    InvoiceAddress,
    Transaction,
    UnconfirmedTransaction,
    Wallet,
)
from shkeeper.modules.classes.crypto import Crypto


class TestTransactionConfirmations(unittest.TestCase):
    REQUIRED = 12

    def setUp(self) -> None:
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
        app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
        db.init_app(app)
        ctx = app.app_context()
        ctx.push()
        self.addCleanup(ctx.pop)
        db.create_all()
        self.addCleanup(db.session.remove)

        wallet = Wallet(crypto="ETH", confirmations=self.REQUIRED)
        self.invoice = Invoice(
            crypto="ETH", addr="0xabc", fiat="USD", exchange_rate=Decimal("2000")
        )
        db.session.add_all([wallet, self.invoice])
        db.session.commit()
        db.session.add(
            InvoiceAddress(invoice_id=self.invoice.id, crypto="ETH", addr="0xabc")
        )
        db.session.commit()

        self.crypto = SimpleNamespace(
            crypto="ETH", wallet=wallet, get_confirmations_by_txid=mock.Mock()
        )
        patcher = mock.patch.dict(Crypto.instances, {"ETH": self.crypto}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_tx(self, confirmations: int, txid: str = "0x1") -> Transaction:
        return Transaction.add(
            self.crypto,
            {
                "txid": txid,
                "addr": "0xabc",
                "amount": Decimal("0.5"),
                "confirmations": confirmations,
            },
        )

    def saved(self, txid: str = "0x1") -> Transaction:
        """Read from the database again, so only committed values count."""
        db.session.rollback()
        db.session.expire_all()
        return Transaction.query.filter_by(txid=txid).one()

    def test_new_transaction_keeps_its_confirmations(self) -> None:
        self.add_tx(2)
        tx = self.saved()
        self.assertEqual(tx.to_json()["confirmations"], 2)
        self.assertTrue(tx.need_more_confirmations)

    def test_new_transaction_with_enough_confirmations(self) -> None:
        self.add_tx(self.REQUIRED)
        tx = self.saved()
        self.assertEqual(tx.to_json()["confirmations"], self.REQUIRED)
        self.assertFalse(tx.need_more_confirmations)

    def test_update_saves_the_number_while_more_are_needed(self) -> None:
        self.add_tx(2)
        self.crypto.get_confirmations_by_txid.return_value = self.REQUIRED - 1
        callback.update_confirmations()
        tx = self.saved()
        self.assertEqual(tx.confirmations, self.REQUIRED - 1)
        self.assertTrue(tx.need_more_confirmations)

    def test_update_stops_when_the_required_number_is_reached(self) -> None:
        self.add_tx(2)
        self.crypto.get_confirmations_by_txid.return_value = self.REQUIRED
        callback.update_confirmations()
        callback.update_confirmations()
        tx = self.saved()
        self.assertEqual(tx.confirmations, self.REQUIRED)
        self.assertFalse(tx.need_more_confirmations)
        self.crypto.get_confirmations_by_txid.assert_called_once_with("0x1")

    def test_failed_update_keeps_the_last_number_and_goes_on(self) -> None:
        self.add_tx(2, txid="0x1")
        self.add_tx(2, txid="0x2")
        self.crypto.get_confirmations_by_txid.side_effect = [ValueError("offline"), 5]
        callback.update_confirmations()
        self.assertEqual(self.saved("0x1").confirmations, 2)
        self.assertEqual(self.saved("0x2").confirmations, 5)

    def test_transaction_from_before_the_column_has_none(self) -> None:
        tx = self.add_tx(2)
        tx.confirmations = None
        db.session.commit()
        self.assertIsNone(self.saved().to_json()["confirmations"])

    def test_unconfirmed_transaction_has_zero(self) -> None:
        utx = UnconfirmedTransaction(
            crypto="ETH", addr="0xabc", txid="0x3", amount_crypto=Decimal("0.5")
        )
        self.assertEqual(utx.to_json()["confirmations"], 0)


if __name__ == "__main__":
    unittest.main()
