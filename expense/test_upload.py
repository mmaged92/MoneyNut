"""Drop or upload: several files, the account is matched from the file name,
nothing is saved until you confirm."""
import json
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts.models import Accounts, Bank
from expense.test_review import TEST_STORAGES, register
from trans import importer
from trans.models import FileMapping, PendingUpload, UploadRule, trans

CSV = b"Date,Description,Amount\n11/01/2026,GROCERY STORE,-40.00\n11/03/2026,PHARMACY,-12.00\n"


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class UploadTests(TestCase):
    def setUp(self):
        self.client = self.client_class(raise_request_exception=False)
        self.user = register(self.client, "uploader")
        rbc = Bank.objects.create(Bank="RBC", user_id=self.user)
        td = Bank.objects.create(Bank="TD", user_id=self.user)
        self.chq = Accounts.objects.create(user_id=self.user, Bank=td, account_type="Chequing",
                                           account_name="Joint Chequing", account_number="1234567")
        self.visa = Accounts.objects.create(user_id=self.user, Bank=rbc, account_type="Credit",
                                            account_name="RBC Visa", account_number="4500 0000 0000 4521")
        self.td_save = Accounts.objects.create(user_id=self.user, Bank=td, account_type="Saving",
                                               account_name="Savings")

    def preview(self, *files):
        r = self.client.post("/trans/upload/preview/", {
            "files": [SimpleUploadedFile(name, data, content_type="text/csv") for name, data in files]})
        self.assertEqual(r.status_code, 200)
        return r.json()["files"]

    def confirm(self, items):
        return self.client.post("/trans/upload/confirm/", json.dumps({"files": items}),
                                content_type="application/json").json()

    def test_matches_account_by_name_number_and_bank(self):
        acc = list(Accounts.objects.filter(user_id=self.user))
        self.assertEqual(importer.guess_account(self.user, acc, "joint_chequing_dec.csv", "")[0], self.chq)
        self.assertEqual(importer.guess_account(self.user, acc, "4521.csv", "")[0], self.visa)
        self.assertEqual(importer.guess_account(self.user, acc, "rbc-2026-11.csv", "")[0], self.visa)
        # Two TD accounts and nothing else to go on: MoneyNut asks.
        self.assertIsNone(importer.guess_account(self.user, acc, "TD.csv", "")[0])

    def test_two_accounts_at_same_bank_picked_by_matching_transactions(self):
        trans.objects.create(user_id=self.user, description="PHARMACY", date=date(2026, 11, 3), amount=12,
                             IO="expense", Accounts_id=self.chq)
        acc = list(Accounts.objects.filter(user_id=self.user))
        self.assertEqual(importer.guess_account(self.user, acc, "TD.csv", CSV.decode())[0], self.chq)

    def test_nothing_saved_until_confirm(self):
        files = self.preview(("Joint Chequing.csv", CSV), ("RBC.csv", CSV))
        self.assertEqual([f["account_id"] for f in files], [self.chq.id, self.visa.id])
        self.assertEqual(files[0]["new"], 2)
        self.assertFalse(trans.objects.exists())

        out = self.confirm([{"id": f["id"], "account_id": f["account_id"]} for f in files])
        self.assertEqual(out["imported"], 4)
        self.assertEqual(trans.objects.filter(Accounts_id=self.chq).count(), 2)
        self.assertFalse(PendingUpload.objects.exists())

    def test_card_type_comes_from_the_account(self):
        files = self.preview(("RBC Visa.csv", b"Date,Description,Amount\n11/01/2026,COSTCO,55.00\n"))
        self.confirm([{"id": files[0]["id"], "account_id": self.visa.id}])
        self.assertEqual(trans.objects.get(description="COSTCO").IO, "expense")

    def test_second_upload_counts_duplicates(self):
        files = self.preview(("Joint Chequing.csv", CSV))
        self.confirm([{"id": files[0]["id"], "account_id": self.chq.id}])
        again = self.preview(("Joint Chequing.csv", CSV))[0]
        self.assertEqual((again["new"], again["dup"]), (0, 2))

    def test_picked_account_is_remembered(self):
        files = self.preview(("TD_nov_2026.csv", CSV))
        self.assertIsNone(files[0]["account_id"])
        self.confirm([{"id": files[0]["id"], "account_id": self.td_save.id, "remember": True}])
        self.assertTrue(UploadRule.objects.filter(user=self.user, key="td", account=self.td_save).exists())
        self.assertEqual(self.preview(("TD_dec_2026.csv", CSV))[0]["account_id"], self.td_save.id)

    def test_debit_and_credit_columns(self):
        data = b"Date,Description,Withdrawals,Deposits\n11/01/2026,RENT,1500.00,\n11/02/2026,PAYROLL,,2000.00\n"
        files = self.preview(("Joint Chequing.csv", data))
        self.confirm([{"id": files[0]["id"], "account_id": self.chq.id}])
        self.assertEqual(trans.objects.get(description="RENT").IO, "expense")
        self.assertEqual(trans.objects.get(description="PAYROLL").IO, "income")

    def test_file_without_header_row(self):
        data = b"11/01/2026,COFFEE SHOP,4.50,,995.50\n11/02/2026,PAYROLL,,2000.00,2995.50\n"
        files = self.preview(("Joint Chequing.csv", data))
        self.assertEqual((files[0]["new"], files[0]["error"]), (2, ""))
        self.confirm([{"id": files[0]["id"], "account_id": self.chq.id}])
        self.assertEqual(trans.objects.get(description="COFFEE SHOP").IO, "expense")

    def test_bad_row_is_named_and_nothing_saved(self):
        files = self.preview(("Joint Chequing.csv", b"Date,Description,Amount\n11/01/2026,OK,-1\nnope,BAD,-2\n"))
        self.assertIn("Row 3", files[0]["error"])
        out = self.confirm([{"id": files[0]["id"], "account_id": self.chq.id}])
        self.assertIn("Row 3", out["results"][0]["error"])
        self.assertFalse(trans.objects.exists())

    def test_cannot_upload_into_someone_elses_account(self):
        other_client = self.client_class()
        other = register(other_client, "stranger")
        theirs = Accounts.objects.create(user_id=other, Bank=Bank.objects.create(Bank="X", user_id=other),
                                         account_type="Chequing", account_name="Theirs")
        files = self.preview(("x.csv", CSV))
        out = self.confirm([{"id": files[0]["id"], "account_id": theirs.id}])
        self.assertEqual(out["imported"], 0)
        self.assertFalse(trans.objects.exists())

    # ---------- columns MoneyNut doesn't recognise: you pick them ----------
    ODD = b"When,Shop,Spent,Paid in\n11/01/2026,BAKERY,7.50,\n11/02/2026,REFUND,,3.00\n"

    def test_unknown_columns_ask_to_pick(self):
        f = self.preview(("Joint Chequing.csv", self.ODD))[0]
        self.assertTrue(f["need_mapping"])
        self.assertEqual([c["name"] for c in f["columns"]], ["When", "Shop", "Spent", "Paid in"])
        self.assertEqual(f["columns"][0]["example"], "11/01/2026")

    def test_picked_columns_are_saved_for_the_account(self):
        f = self.preview(("Joint Chequing.csv", self.ODD))[0]
        r = self.client.post("/trans/upload/map/", json.dumps({
            "id": f["id"], "account_id": self.chq.id,
            "mapping": {"date": "When", "description": "Shop", "split": True, "out": "Spent", "in": "Paid in"}}),
            content_type="application/json").json()
        self.assertEqual((r["new"], r["need_mapping"], r["error"]), (2, False, ""))
        self.confirm([{"id": f["id"], "account_id": self.chq.id}])
        self.assertEqual(trans.objects.get(description="BAKERY").IO, "expense")
        # Next file from this account is recognised straight away.
        again = self.preview(("Joint Chequing.csv", self.ODD))[0]
        self.assertEqual((again["need_mapping"], again["dup"]), (False, 2))

    def test_wrong_columns_are_refused(self):
        f = self.preview(("Joint Chequing.csv", self.ODD))[0]
        r = self.client.post("/trans/upload/map/", json.dumps({
            "id": f["id"], "account_id": self.chq.id,
            "mapping": {"date": "Shop", "description": "When", "amount": "Spent"}}),
            content_type="application/json").json()
        self.assertIn("don't work", r["map_error"])
        self.assertFalse(FileMapping.objects.filter(account_id=self.chq).exists())

    # ---------- credit card statements on an account not marked Credit ----------
    NEO = (b"Date,Description,Amount\n12/08/2026,FRESHCO #4657,-118.60\n"
           b"12/09/2026,Payment Received - Thank you,200.00\n12/09/2026,REFUND STORE,5.00\n")

    def test_card_payments_found_even_if_account_is_chequing(self):
        f = self.preview(("Joint Chequing.csv", self.NEO))[0]
        self.assertEqual(f["card"], "Credit")
        self.confirm([{"id": f["id"], "account_id": self.chq.id, "card": f["card"]}])
        self.assertEqual(trans.objects.get(description__startswith="Payment Received").IO, "credit card payment")
        self.assertEqual(trans.objects.get(description="FRESHCO #4657").IO, "expense")

    def test_statement_type_can_be_changed(self):
        f = self.preview(("Joint Chequing.csv", self.NEO))[0]
        r = self.client.post("/trans/upload/check/", json.dumps({"id": f["id"], "account_id": self.chq.id, "card": "Debit"}),
                             content_type="application/json").json()
        self.assertEqual(r["card"], "Debit")
        self.confirm([{"id": f["id"], "account_id": self.chq.id, "card": "Debit"}])
        self.assertEqual(trans.objects.get(description__startswith="Payment Received").IO, "income")

    # ---------- credit cards: are purchases minus or plus? ----------
    def card(self, data, **extra):
        f = self.preview(("RBC Visa.csv", b"Date,Description,Amount\n" + data))[0]
        out = self.confirm([{"id": f["id"], "account_id": self.visa.id, "card": f["card"], **extra}])
        return f, out

    def io(self, desc):
        return trans.objects.get(description=desc).IO

    def test_minus_purchases_without_a_payment_row(self):
        f, _ = self.card(b"12/01/2026,SHOP A,-10\n12/02/2026,SHOP B,-20\n12/03/2026,SHOP C,5\n")
        self.assertEqual(f["mix"], {"bought": 2, "refunds": 1})
        self.assertEqual([self.io(d) for d in ("SHOP A", "SHOP B", "SHOP C")], ["expense", "expense", "income"])

    def test_plus_purchases_with_a_fee_called_payment(self):
        self.card(b"12/01/2026,SHOP A,10\n12/02/2026,SHOP B,20\n12/03/2026,LATE PAYMENT FEE,5\n")
        self.assertEqual(self.io("SHOP A"), "expense")

    def test_payment_row_beats_the_majority(self):
        self.card(b"12/01/2026,BACK A,10\n12/02/2026,BACK B,20\n12/03/2026,SHOP,-5\n12/04/2026,PAYMENT RECEIVED,50\n")
        self.assertEqual((self.io("SHOP"), self.io("BACK A")), ("expense", "income"))

    def test_sign_is_remembered_for_small_files(self):
        self.card(b"12/01/2026,SHOP A,-10\n12/04/2026,PAYMENT RECEIVED,50\n")
        self.card(b"12/08/2026,ONLY A REFUND,7\n")
        self.assertEqual(self.io("ONLY A REFUND"), "income")

    def test_swap_is_used_and_remembered(self):
        self.card(b"12/01/2026,ONLY A REFUND,7\n", negative=True)
        self.assertEqual(self.io("ONLY A REFUND"), "income")
        self.assertTrue(FileMapping.objects.get(account_id=self.visa).purchases_negative)

    def test_two_column_card_file(self):
        data = b"Date,Description,Debit,Credit\n12/01/2026,BACK A,,10\n12/02/2026,BACK B,,20\n12/03/2026,SHOP,5,\n"
        f = self.preview(("RBC Visa.csv", data))[0]
        self.confirm([{"id": f["id"], "account_id": self.visa.id, "card": f["card"]}])
        self.assertEqual((self.io("SHOP"), self.io("BACK A")), ("expense", "income"))

    def test_same_file_again_corrects_rows_saved_the_wrong_way_round(self):
        data = b"12/01/2026,SHOP A,-10\n12/02/2026,SHOP B,-20\n12/02/2026,SHOP D,-30\n12/03/2026,SHOP C,5\n"
        self.card(data, negative=False)
        self.assertEqual((self.io("SHOP A"), self.io("SHOP C")), ("income", "expense"))
        FileMapping.objects.update(purchases_negative=None)
        trans.objects.filter(description="SHOP B").update(category_source="manual")  # set by hand: left alone
        f, out = self.card(data)
        self.assertEqual((f["new"], f["fix"], out["fixed"], out["imported"]), (0, 3, 3, 0))
        self.assertEqual([self.io(d) for d in ("SHOP A", "SHOP D", "SHOP C", "SHOP B")],
                         ["expense", "expense", "income", "income"])
        a = trans.objects.get(description="SHOP A")
        self.assertNotEqual(a.category_id.categories_name, "refund or cashback")
        self.assertEqual(self.card(data)[0]["fix"], 0)

    def test_migration_moves_old_card_payments_out_of_income(self):
        import importlib
        from django.apps import apps
        from target.models import categories_table
        income = categories_table.objects.get(user_id=self.user, categories_name="income")
        t = trans.objects.create(user_id=self.user, description="Payment Received - Thank you", date=date(2026, 12, 9),
                                 amount=200, IO="income", category_id=income,
                                 main_category_id=income.main_category_id, Accounts_id=self.chq)
        pay = trans.objects.create(user_id=self.user, description="PAYROLL ACME", date=date(2026, 12, 9),
                                   amount=900, IO="income", category_id=income,
                                   main_category_id=income.main_category_id, Accounts_id=self.chq)
        importlib.import_module("trans.migrations.0025_card_payments_not_income").fix(apps, None)
        t.refresh_from_db(); pay.refresh_from_db()
        self.assertEqual((t.IO, t.category_id.categories_name), ("credit card payment", "credit card payment"))
        self.assertEqual(pay.IO, "income")
