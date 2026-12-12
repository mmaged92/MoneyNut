"""Joint accounts: sharing one account, Personal vs Family views, the Family budget."""
import json
from datetime import date, timedelta

from django.core import mail
from django.test import TestCase, override_settings

from accounts.models import AccountShare, Accounts, Bank
from expense.test_review import TEST_STORAGES, register
from family.models import familyMemebers
from target.models import budget_target, categories_table
from trans.models import trans


def spend(user, account, amount, name="groceries", description="SHOP"):
    c = categories_table.objects.get(user_id=user, categories_name=name)
    return trans.objects.create(user_id=user, description=description, date=date.today(), amount=amount,
                                category_id=c, main_category_id=c.main_category_id, IO="expense", Accounts_id=account)


def total(client):
    return float(client.get("/expense/dashboard/total_spent/").json().replace(",", "").replace("$", ""))


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True, SITE_URL="https://example.test")
class JointAccountTests(TestCase):
    def setUp(self):
        self.a = self.client_class()
        self.b = self.client_class()
        self.alice = register(self.a, "alice")
        self.bob = register(self.b, "bob")
        bank = Bank.objects.create(Bank="TD", user_id=self.alice)
        self.joint = Accounts.objects.create(user_id=self.alice, Bank=bank, account_type="Chequing", account_name="Joint")
        self.private = Accounts.objects.create(user_id=self.alice, Bank=bank, account_type="Credit", account_name="Alice Visa")
        bbank = Bank.objects.create(Bank="RBC", user_id=self.bob)
        self.bob_own = Accounts.objects.create(user_id=self.bob, Bank=bbank, account_type="Chequing", account_name="Bob main")

    def share(self):
        self.a.post("/accounts/share/", {"account_id": self.joint.id, "email": "bob@example.com"})
        return AccountShare.objects.get(account=self.joint)

    def share_and_accept(self):
        sh = self.share()
        self.b.get(f"/accounts/share/accept/{sh.token}/")
        sh.refresh_from_db()
        return sh

    # ---------- inviting and accepting
    def test_invite_sends_email_with_link(self):
        sh = self.share()
        self.assertEqual(sh.status, "pending")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(f"/accounts/share/accept/{sh.token}/", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["bob@example.com"])

    def test_only_owner_can_share(self):
        self.b.post("/accounts/share/", {"account_id": self.joint.id, "email": "x@example.com"})
        self.assertFalse(AccountShare.objects.exists())

    def test_accept_needs_the_invited_email(self):
        sh = self.share()
        carol_client = self.client_class()
        register(carol_client, "carol")
        r = carol_client.get(f"/accounts/share/accept/{sh.token}/")
        self.assertContains(r, "Sign in with that email")
        sh.refresh_from_db()
        self.assertEqual(sh.status, "pending")

    def test_accept_link_when_logged_out_goes_to_login_and_back(self):
        sh = self.share()
        r = self.client_class().get(f"/accounts/share/accept/{sh.token}/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("next=/accounts/share/accept/", r.url)

    def test_accepting_makes_a_household_and_shares_categories(self):
        categories_table.objects.create(user_id=self.alice, categories_name="pets",
                                        main_category_id=categories_table.objects.get(user_id=self.alice, categories_name="groceries").main_category_id)
        sh = self.share_and_accept()
        self.assertEqual(sh.status, "accepted")
        self.assertEqual(sh.member, self.bob)
        fa = familyMemebers.objects.get(user_id=self.alice).family_id
        self.assertEqual(familyMemebers.objects.get(user_id=self.bob).family_id, fa)
        self.assertTrue(categories_table.objects.filter(user_id=self.bob, categories_name="pets").exists())

    def test_accept_from_accounts_page_and_decline(self):
        sh = self.share()
        page = self.b.get("/accounts/")
        self.assertContains(page, "wants to share")
        self.b.post("/accounts/share/answer/", {"share_id": sh.id, "decline": "1"})
        self.assertFalse(AccountShare.objects.exists())
        sh = self.share()
        self.b.post("/accounts/share/answer/", {"share_id": sh.id})
        sh.refresh_from_db()
        self.assertEqual(sh.status, "accepted")

    def test_invited_email_may_sign_up_when_signup_is_closed(self):
        self.a.post("/accounts/share/", {"account_id": self.joint.id, "email": "dana@example.com"})
        from budgetapp.views import registration_allowed
        with override_settings(ALLOW_PUBLIC_REGISTRATION=False):
            self.assertTrue(registration_allowed("Dana@example.com"))
            self.assertFalse(registration_allowed("stranger@example.com"))

    # ---------- what each person sees
    def test_partner_sees_joint_but_not_private_transactions(self):
        spend(self.alice, self.joint, 100)
        spend(self.alice, self.private, 40, description="ALICE ONLY")
        self.share_and_accept()
        rows = self.b.get("/trans/all/").json()
        self.assertEqual([r["Description"] for r in rows], ["SHOP"])
        self.assertEqual(total(self.b), 100)
        self.assertEqual(total(self.a), 140)

    def test_partner_upload_counts_for_owner(self):
        self.share_and_accept()
        spend(self.bob, self.joint, 30)
        self.assertEqual(total(self.a), 30)

    def test_family_view_shows_only_joint_accounts(self):
        spend(self.alice, self.joint, 100)
        spend(self.alice, self.private, 40)
        spend(self.bob, self.bob_own, 7)
        self.share_and_accept()
        for client in (self.a, self.b):
            client.post("/view/", {"scope": "family", "next": "/expense/dashboard/"})
            self.assertEqual(total(client), 100)
        self.a.post("/view/", {"scope": "personal", "next": "/"})
        self.assertEqual(total(self.a), 140)

    def test_family_view_needs_a_joint_account(self):
        self.a.post("/view/", {"scope": "family", "next": "/"})
        self.assertNotEqual(self.a.session.get("mn_scope"), "family")

    def test_family_budget_stays_in_owners_personal(self):
        self.share_and_accept()
        self.a.post("/view/", {"scope": "family", "next": "/"})
        self.a.post("/target/targetinsert/", {"frequency": "monthly", "categories": "groceries",
                                               "amount": "600", "date": date.today().replace(day=1).strftime("%Y-%m-%d"),
                                               "date_end": date.today().strftime("%Y-%m-%d")})
        fam = familyMemebers.objects.get(user_id=self.alice).family_id
        self.assertTrue(budget_target.objects.filter(family_id=fam).exists(), "Family target not saved as family")
        # Bob sees it in Family only; it stays in Alice's Personal view
        self.b.post("/view/", {"scope": "family", "next": "/"})
        self.assertTrue(self.b.get("/target/targetinsert/all").json())
        self.a.post("/view/", {"scope": "personal", "next": "/"})
        self.assertEqual(len(self.a.get("/target/targetinsert/all").json()), 1)
        self.b.post("/view/", {"scope": "personal", "next": "/"})
        self.assertEqual(self.b.get("/target/targetinsert/all").json(), [])

    def test_partner_can_edit_joint_but_not_private(self):
        joint_tx = spend(self.alice, self.joint, 50)
        private_tx = spend(self.alice, self.private, 20)
        self.share_and_accept()
        for tx in (joint_tx, private_tx):
            self.b.put("/trans/notes_update/", json.dumps({"new_value": "seen", "transaction_id": tx.id}),
                       content_type="application/json")
        joint_tx.refresh_from_db(); private_tx.refresh_from_db()
        self.assertEqual(joint_tx.notes, "seen")
        self.assertNotEqual(private_tx.notes, "seen")

    def test_same_row_uploaded_by_both_is_kept_once(self):
        self.share_and_accept()
        for client in (self.a, self.b):
            client.post("/trans/", {"input_type": "single_entry", "description": "RENT", "date": date.today().isoformat(),
                                    "amount": "1500", "category": "housing", "account_name_se": "Joint", "IO": "expense"})
        self.assertEqual(trans.objects.filter(description="RENT").count(), 1)

    def test_stop_sharing_keeps_transactions_with_owner(self):
        sh = self.share_and_accept()
        t = spend(self.bob, self.joint, 25)
        self.b.post("/accounts/share/stop/", {"share_id": sh.id})
        self.assertFalse(AccountShare.objects.exists())
        t.refresh_from_db()
        self.assertEqual(t.user_id, self.alice)
        self.assertEqual(self.b.get("/trans/all/").json(), [])

    def test_stranger_cannot_stop_a_share(self):
        sh = self.share_and_accept()
        c = self.client_class()
        register(c, "eve")
        c.post("/accounts/share/stop/", {"share_id": sh.id})
        self.assertTrue(AccountShare.objects.filter(id=sh.id).exists())

    def test_category_reports_match_by_name(self):
        """Bob's view groups Alice's joint transactions into his own categories of the same name."""
        spend(self.alice, self.joint, 80, "groceries")
        self.share_and_accept()
        rows = self.b.get("/expense/monthly_view/monthly_get/").json()
        groceries = next(r for r in rows if r["category"] == "groceries")
        self.assertEqual(groceries["Total_spent"], 80)
        donut = self.b.get("/expense/dashboard/spent_breakdown/?by=category").json()
        self.assertEqual(donut[0]["label"], "groceries")
        mine = categories_table.objects.get(user_id=self.bob, categories_name="groceries")
        self.assertEqual(donut[0]["id"], mine.id)
        slice_rows = self.b.get(f"/expense/dashboard/slice_transactions/?kind=category&id={mine.id}").json()["rows"]
        self.assertEqual(len(slice_rows), 1)

    def test_every_page_loads_in_both_views(self):
        spend(self.alice, self.joint, 10)
        self.share_and_accept()
        pages = ["/expense/dashboard/", "/expense/monthly_view", "/expense/monthly_view/monthly_get/",
                 "/expense/monthly_view/category_spent/", "/expense/monthly_view/category_spent_amounts/",
                 "/expense/monthly_view/category_spent_daily/", "/expense/monthly_view/spentvstarget/",
                 "/expense/monthly_view/incomevsspent/", "/expense/monthly_view/savingvstarget/",
                 "/expense/monthly_view/balance_track_monthly/", "/expense/annual_view/annual_actual_view",
                 "/expense/annual_view/annual_get_actual/", "/expense/annual_view/annual_get_target/",
                 "/expense/annual_view/annual_target_view", "/expense/annual_view/annual_spent/",
                 "/expense/annual_view/annual_target/", "/expense/annual_view/annual_income/",
                 "/expense/annual_view/annual_saving/", "/expense/annual_view/annual_saving_target/",
                 "/expense/annual_view/balance_track_annual/", "/expense/annual_view/annual_Expected_income/",
                 "/expense/annual_view/annual_Expected_Saving/", "/expense/dashboard/total_spent/",
                 "/expense/dashboard/current_balance/", "/expense/dashboard/fixed_fees_remaining/",
                 "/expense/dashboard/this_month_status/", "/expense/dashboard/spent_trend/",
                 "/expense/dashboard/this_month_trans/", "/expense/dashboard/this_month_spent_percentage/",
                 "/expense/dashboard/this_month_spent_sub_categ_percentage/",
                 "/expense/dashboard/this_month_spent_sub_categ_percentage_inverse/",
                 "/expense/dashboard/spent_breakdown/", "/expense/insights/", "/expense/saving_goal/",
                 "/expense/accounts_view/", "/accounts/getaccounts/?view=1", "/trans/view/", "/trans/all/",
                 "/trans/", "/target/targetinsert/", "/target/targetinsert/all", "/saving/", "/saving/saving_target_get",
                 "/saving/income", "/saving/income/income_get", "/saving/goal", "/accounts/"]
        broken = []
        for client, who in ((self.a, "alice"), (self.b, "bob")):
            for mode in ("personal", "family"):
                client.post("/view/", {"scope": mode, "next": "/"})
                for p in pages:
                    r = client.get(p)
                    if r.status_code >= 400:
                        broken.append(f"{who}/{mode} {p} -> {r.status_code}")
        self.assertEqual(broken, [])


    def test_yearly_chart_can_show_one_category_or_group(self):
        spend(self.alice, self.joint, 80, "groceries")
        spend(self.alice, self.joint, 50, "gas")
        choices = self.a.get("/expense/annual_view/annual_spent/?choices=1").json()
        names = [c["label"] for c in choices["categories"]]
        self.assertIn("groceries", names)
        self.assertIn("gas", names)
        month = date.today().month - 1
        total = self.a.get("/expense/annual_view/annual_spent/").json()[month]["y"]
        self.assertEqual(total, 130)
        g = next(c for c in choices["categories"] if c["label"] == "groceries")
        one = self.a.get(f"/expense/annual_view/annual_spent/?kind=category&id={g['id']}").json()[month]["y"]
        self.assertEqual(one, 80)
        grp = choices["groups"][0]
        r = self.a.get(f"/expense/annual_view/annual_target/?kind=group&id={grp['id']}")
        self.assertEqual(len(r.json()), 12)


@override_settings(STORAGES=TEST_STORAGES, ALLOW_PUBLIC_REGISTRATION=True, SITE_URL="https://example.test")
class FamilyBudgetTests(TestCase):
    """Family income and targets: the Family tick box, and both people can edit them."""
    share = JointAccountTests.share
    share_and_accept = JointAccountTests.share_and_accept

    def setUp(self):
        JointAccountTests.setUp(self)
        self.share_and_accept()
        self.fam = familyMemebers.objects.get(user_id=self.alice).family_id
        self.first = date.today().replace(day=1).isoformat()

    def add_target(self, client, family):
        data = {"frequency": "monthly", "categories": "groceries", "amount": "600",
                "date": self.first, "date_end": self.first, "family_present": "1"}
        if family:
            data["family"] = "1"
        client.post("/target/targetinsert/", data)

    def add_income(self, client, family):
        nxt = (date.today().replace(day=28) + timedelta(days=5)).replace(day=1).isoformat()
        data = {"frequency": "monthly", "amount": "3000", "date_start": self.first, "date_end": nxt,
                "family_present": "1"}
        if family:
            data["family"] = "1"
        client.post("/saving/income", data)

    def test_family_box_ticked_in_personal_view_makes_family_rows(self):
        self.add_target(self.a, family=True)
        self.add_income(self.a, family=True)
        self.assertTrue(budget_target.objects.filter(family_id=self.fam).exists())
        from saving.models import expectedIncome
        self.assertTrue(expectedIncome.objects.filter(family_id=self.fam).exists())

    def test_family_box_unticked_in_family_view_makes_personal_rows(self):
        self.a.post("/view/", {"scope": "family", "next": "/"})
        self.add_target(self.a, family=False)
        self.assertTrue(budget_target.objects.filter(user_id=self.alice, family_id=None).exists())
        self.assertFalse(budget_target.objects.filter(family_id=self.fam).exists())

    def test_partner_can_edit_and_delete_family_target_and_income(self):
        from saving.models import expectedIncome
        self.add_target(self.a, family=True)
        self.add_income(self.a, family=True)
        t = budget_target.objects.get(family_id=self.fam)
        inc = expectedIncome.objects.get(family_id=self.fam)
        self.b.post("/view/", {"scope": "family", "next": "/"})
        self.b.put("/target/targetinsert/target_update", json.dumps({"newValue": "650", "target_id": t.id}),
                   content_type="application/json")
        self.b.put("/saving/income/income_update", json.dumps({"newValue": "3100", "income_id": inc.id}),
                   content_type="application/json")
        t.refresh_from_db(); inc.refresh_from_db()
        self.assertEqual(float(t.target), 650)
        self.assertEqual(float(inc.Expected_income), 3100)
        self.b.delete("/saving/income/delete_income", json.dumps({"income_id": inc.id}), content_type="application/json")
        # Bob's delete only takes it out of Family; Alice keeps her income
        self.assertEqual(self.b.get("/saving/income/income_get").json(), [])
        self.assertEqual(len(self.a.get("/saving/income/income_get").json()), 1)
        self.a.delete("/saving/income/delete_income", json.dumps({"income_id": [inc.id]}), content_type="application/json")
        self.assertFalse(expectedIncome.objects.filter(id=inc.id).exists())

    def test_partner_cannot_touch_personal_target(self):
        self.add_target(self.a, family=False)
        t = budget_target.objects.get(user_id=self.alice, family_id=None)
        self.b.post("/view/", {"scope": "family", "next": "/"})
        self.b.put("/target/targetinsert/target_update", json.dumps({"newValue": "1", "target_id": t.id}),
                   content_type="application/json")
        t.refresh_from_db()
        self.assertEqual(float(t.target), 600)

    def test_family_income_shows_in_family_reports(self):
        self.add_income(self.a, family=True)
        self.b.post("/view/", {"scope": "family", "next": "/"})
        rows = self.b.get("/expense/annual_view/annual_Expected_income/").json()
        self.assertEqual(rows[date.today().month - 1]["y"], 3000)
        self.b.post("/view/", {"scope": "personal", "next": "/"})
        rows = self.b.get("/expense/annual_view/annual_Expected_income/").json()
        self.assertEqual(rows[date.today().month - 1]["y"], 0)

        # ...and Alice's own Personal view still counts it
        rows = self.a.get("/expense/annual_view/annual_Expected_income/").json()
        self.assertEqual(rows[date.today().month - 1]["y"], 3000)

    def test_adding_the_same_row_to_family_does_not_count_it_twice(self):
        self.add_target(self.a, family=False)
        self.add_target(self.a, family=True)
        rows = self.a.get("/target/targetinsert/all").json()
        self.assertEqual([r["shared"] for r in rows], [True])

    def test_share_saving_targets_and_goals(self):
        from saving.models import SavingGoal, SavingTarget
        target = SavingTarget.objects.create(user_id=self.alice, frequency="monthly", Saving_target=500, date=self.first)
        goal = SavingGoal.objects.create(user_id=self.alice, Goal_name="Trip", Goal=1000, due_date=self.first)
        self.b.post("/view/", {"scope": "family", "next": "/"})
        for url, get, row in (("/saving/share", "/saving/saving_target_get", target),
                              ("/saving/goal/share", "/saving/goal/goal_get", goal)):
            self.assertEqual(self.b.get(get).json(), [])
            self.a.post(url, json.dumps({"ids": [row.id], "family": True}), content_type="application/json")
            self.assertEqual(len(self.b.get(get).json()), 1)
            self.assertEqual(len(self.a.get(get).json()), 1)
            self.a.post(url, json.dumps({"ids": [row.id], "family": False}), content_type="application/json")
            self.assertEqual(self.b.get(get).json(), [])
            self.assertEqual(len(self.a.get(get).json()), 1)

    def test_checkbox_shows_once_there_is_a_joint_account(self):
        self.assertContains(self.a.get("/saving/income"), 'name="family"')
        loner = self.client_class()
        register(loner, "solo")
        self.assertNotContains(loner.get("/saving/income"), 'name="family"')

    def test_share_existing_income_and_targets_and_stop(self):
        from saving.models import expectedIncome
        self.add_target(self.a, family=False)
        self.add_income(self.a, family=False)
        t = budget_target.objects.get(user_id=self.alice, family_id=None)
        incomes = list(expectedIncome.objects.filter(user_id=self.alice, family_id=None).values_list("id", flat=True))
        self.a.post("/target/targetinsert/share", json.dumps({"ids": [t.id], "family": True}), content_type="application/json")
        self.a.post("/saving/income/share", json.dumps({"ids": incomes, "family": True}), content_type="application/json")
        t.refresh_from_db()
        self.assertEqual(t.family_id_id, self.fam.id)
        self.assertEqual(expectedIncome.objects.filter(family_id=self.fam).count(), len(incomes))
        # Bob sees them in Family; if he stops sharing one, it is still Alice's
        self.b.post("/view/", {"scope": "family", "next": "/"})
        self.assertEqual(len(self.b.get("/target/targetinsert/all").json()), 1)
        self.b.post("/target/targetinsert/share", json.dumps({"ids": [t.id], "family": False}), content_type="application/json")
        t.refresh_from_db()
        self.assertIsNone(t.family_id)
        self.assertEqual(t.user_id, self.alice)

    def test_cannot_share_someone_elses_personal_rows(self):
        self.add_target(self.a, family=False)
        t = budget_target.objects.get(user_id=self.alice, family_id=None)
        self.b.post("/target/targetinsert/share", json.dumps({"ids": [t.id], "family": True}), content_type="application/json")
        t.refresh_from_db()
        self.assertIsNone(t.family_id)
