from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from flask import Flask

from shkeeper.models import Invoice, InvoiceStatus


class _AppContextTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._flask_app = Flask(__name__)
        self._app_ctx = self._flask_app.app_context()
        self._app_ctx.push()
        self.addCleanup(self._app_ctx.pop)


class TestUpdateWithTxRecalc(_AppContextTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.db_patcher = mock.patch("shkeeper.models.db")
        self.db = self.db_patcher.start()
        self.addCleanup(self.db_patcher.stop)

    def _invoice(self, *, crypto, exchange_rate, created_at):
        return Invoice(
            crypto=crypto,
            fiat="USD",
            amount_fiat=Decimal("100"),
            amount_crypto=Decimal("0.002"),
            exchange_rate=exchange_rate,
            balance_fiat=Decimal("0"),
            balance_crypto=Decimal("0"),
            status=InvoiceStatus.UNPAID,
            created_at=created_at,
        )

    def _apply(self, invoice, tx, wallet, rate=None):
        wallet_prop = mock.patch.object(
            Invoice, "wallet", new_callable=mock.PropertyMock, return_value=wallet
        )
        rate_prop = mock.patch.object(
            Invoice, "rate", new_callable=mock.PropertyMock, return_value=rate
        )
        wallet_prop.start()
        rate_prop.start()
        self.addCleanup(wallet_prop.stop)
        self.addCleanup(rate_prop.stop)
        invoice.update_with_tx(tx)
        return tx

    def test_other_coin_after_window_keeps_its_own_fiat_value(self) -> None:
        invoice = self._invoice(
            crypto="BTC",
            exchange_rate=Decimal("100000"),
            created_at=datetime.now() - timedelta(hours=5),
        )
        rate = mock.Mock()
        tx = SimpleNamespace(
            crypto="USDT",
            amount_crypto=Decimal("0.001"),
            amount_fiat=Decimal("0.001"),
            invoice=invoice,
        )
        wallet = SimpleNamespace(
            recalc=1, llimit=Decimal("95"), ulimit=Decimal("105")
        )

        self._apply(invoice, tx, wallet, rate)

        rate.convert.assert_not_called()
        self.assertEqual(tx.amount_fiat, Decimal("0.001"))
        self.assertEqual(invoice.balance_fiat, Decimal("0.001"))
        self.assertEqual(invoice.balance_crypto, Decimal("0"))
        self.assertEqual(invoice.exchange_rate, Decimal("100000"))
        self.assertEqual(invoice.status, InvoiceStatus.PARTIAL)

    def test_same_coin_after_window_is_repriced(self) -> None:
        invoice = self._invoice(
            crypto="BTC",
            exchange_rate=Decimal("50000"),
            created_at=datetime.now() - timedelta(hours=5),
        )
        rate = mock.Mock()
        rate.convert.return_value = (Decimal("0.001"), Decimal("100000"))
        tx = SimpleNamespace(
            crypto="BTC",
            amount_crypto=Decimal("0.001"),
            amount_fiat=Decimal("50"),
            invoice=invoice,
        )
        wallet = SimpleNamespace(
            recalc=1, llimit=Decimal("95"), ulimit=Decimal("105")
        )

        self._apply(invoice, tx, wallet, rate)

        rate.convert.assert_called_once_with(Decimal("100"))
        self.assertEqual(invoice.amount_crypto, Decimal("0.001"))
        self.assertEqual(invoice.exchange_rate, Decimal("100000"))
        self.assertEqual(tx.amount_fiat, Decimal("100"))
        self.assertEqual(invoice.balance_fiat, Decimal("100"))
        self.assertEqual(invoice.balance_crypto, Decimal("0.001"))
        self.assertEqual(invoice.status, InvoiceStatus.PAID)

    def test_same_coin_inside_window_keeps_snapshot_rate(self) -> None:
        invoice = self._invoice(
            crypto="BTC",
            exchange_rate=Decimal("50000"),
            created_at=datetime.now(),
        )
        rate = mock.Mock()
        tx = SimpleNamespace(
            crypto="BTC",
            amount_crypto=Decimal("0.001"),
            amount_fiat=Decimal("50"),
            invoice=invoice,
        )
        wallet = SimpleNamespace(
            recalc=24, llimit=Decimal("95"), ulimit=Decimal("105")
        )

        self._apply(invoice, tx, wallet, rate)

        rate.convert.assert_not_called()
        self.assertEqual(tx.amount_fiat, Decimal("50"))
        self.assertEqual(invoice.exchange_rate, Decimal("50000"))
        self.assertEqual(invoice.status, InvoiceStatus.PARTIAL)

    def test_disabled_recalc_does_not_reprice(self) -> None:
        invoice = self._invoice(
            crypto="BTC",
            exchange_rate=Decimal("50000"),
            created_at=datetime.now() - timedelta(hours=5),
        )
        rate = mock.Mock()
        tx = SimpleNamespace(
            crypto="BTC",
            amount_crypto=Decimal("0.001"),
            amount_fiat=Decimal("50"),
            invoice=invoice,
        )
        wallet = SimpleNamespace(
            recalc=0, llimit=Decimal("95"), ulimit=Decimal("105")
        )

        self._apply(invoice, tx, wallet, rate)

        rate.convert.assert_not_called()
        self.assertEqual(tx.amount_fiat, Decimal("50"))
        self.assertEqual(invoice.status, InvoiceStatus.PARTIAL)
