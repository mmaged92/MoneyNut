"""Sort unassigned: guesses per merchant, the user decides."""
import json
from datetime import date

from django.test import TestCase, override_settings

from expense.test_review import TEST_STORAGES, register
from target.models import categories_table
from trans.models import categorization, trans
from trans.services import unassigned_groups


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True)
class SortUnassignedTests(TestCase):
    def setUp(self):
        self.client = self.client_class(raise_request_exception=False)
        self.user = register(self.client, "sorter")
        self.cat = {c.categories_name: c for c in categories_table.objects.filter(user_id=self.user)}

    def add(self, desc, cat="unassigned", day=1, amount=20):
        c = self.cat[cat]
        return trans.objects.create(user_id=self.user, description=desc, date=date(2026, 11, day), amount=amount,
                                    IO="expense", category_id=c, main_category_id=c.main_category_id)

    def test_groups_by_merchant_with_guesses(self):
        groceries = next(n for n in self.cat if n == "groceries")
        for i in range(1, 9):
            self.add(f"SAFEWAY #{i} CALGARY", groceries, day=i)
            self.add(f"NETFLIX.COM {i}", "subscription", day=i, amount=17)
        a = self.add("SAFEWAY #77 CALGARY", day=20)
        b = self.add("SAFEWAY #78 CALGARY", day=21)
        self.add("UBER EATS TORONTO", day=22)
        self.add("ZXQW UNKNOWN SHOP", day=23)
        groups = {g["key"]: g for g in unassigned_groups(self.user)}
        self.assertEqual(sorted(groups["safeway"]["ids"]), sorted([a.id, b.id]))
        self.assertEqual(groups["safeway"]["guesses"][0]["category"], "groceries")
        self.assertEqual(list(groups)[0], "safeway")  # biggest group first
        self.assertEqual(groups["uber eats"]["guesses"][0]["category"], "food delivery")
        self.assertEqual(groups["zxqw unknown"]["guesses"], [])
        self.assertEqual(trans.objects.filter(category_id=self.cat["unassigned"]).count(), 4)  # nothing changed

    def test_page_and_apply(self):
        t = self.add("SAFEWAY #77 CALGARY")
        r = self.client.get("/trans/sort/")
        self.assertContains(r, "safeway")
        r = self.client.post("/trans/sort/apply/", json.dumps(
            {"ids": [t.id], "category": "groceries", "remember": True, "keyword": "safeway"}),
            content_type="application/json")
        self.assertEqual(r.json()["count"], 1)
        t.refresh_from_db()
        self.assertEqual(t.category_id.categories_name, "groceries")
        self.assertEqual(t.category_source, "manual")
        self.assertTrue(categorization.objects.filter(user_id=self.user, keyword="safeway").exists())

    def test_apply_only_touches_own_unassigned(self):
        done = self.add("SHELL", "gas")
        other = register(self.client_class(), "someone")
        oc = categories_table.objects.get(user_id=other, categories_name="unassigned")
        theirs = trans.objects.create(user_id=other, description="X", date=date(2026, 11, 1), amount=5,
                                      IO="expense", category_id=oc)
        r = self.client.post("/trans/sort/apply/", json.dumps(
            {"ids": [done.id, theirs.id], "category": "groceries"}), content_type="application/json")
        self.assertEqual(r.json()["count"], 0)
        r = self.client.post("/trans/sort/apply/", json.dumps(
            {"ids": [done.id], "category": "transfer"}), content_type="application/json")
        self.assertEqual(r.status_code, 400)
