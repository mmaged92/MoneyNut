"""The demo login: sample data, every page works, and it can't email or invite anyone."""
from datetime import date

from django.test import TestCase, override_settings

from budgetapp import demo
from trans.models import trans

from .test_review import TEST_STORAGES, register


@override_settings(STORAGES=TEST_STORAGES, DEMO_USERNAME="demo", ALLOW_PUBLIC_REGISTRATION=True)
class DemoTests(TestCase):
    def setUp(self):
        self.user = demo.build("demo", "show-me-2026")
        self.client.login(username="demo", password="show-me-2026")

    def test_sample_data_shows_the_features(self):
        mine = trans.objects.filter(user_id=self.user)
        self.assertGreater(mine.count(), 150)
        self.assertTrue(mine.filter(needs_review=True).exists(), "auto-categorised rows to review")
        self.assertTrue(mine.filter(alert_level="warn").exists(), "unusual charges")
        self.assertEqual(mine.filter(date__gt=date.today()).count(), 0)
        page = self.client.get("/expense/dashboard/")
        self.assertContains(page, "Demo account")

    def test_every_menu_page_loads(self):
        pages = ["/expense/dashboard/", "/trans/view/", "/trans/", "/expense/monthly_view", "/expense/insights/",
                 "/expense/annual_view/annual_actual_view", "/expense/saving_goal/", "/saving/income", "/saving/goal",
                 "/target/", "/accounts/", "/profile/", "/networth/", "/investments/", "/trans/all/",
                 "/expense/dashboard/spent_breakdown/", "/trans/autocat_status/"]
        broken = [f"{p} -> {r.status_code}" for p in pages for r in [self.client.get(p)] if r.status_code >= 400]
        self.assertEqual(broken, [])

    def test_demo_cannot_email_or_invite(self):
        r = self.client.post("/profile/notifications/", {"action": "add", "email": "victim@example.com"})
        self.assertIn("demo_blocked", r.url)
        from userprofile.models import NotificationEmail
        self.assertFalse(NotificationEmail.objects.exists())
        r = self.client.post("/accounts/share/", "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)
        # its own data can still be edited
        t = trans.objects.filter(user_id=self.user, needs_review=True).first()
        self.client.post("/trans/review/approve/", f'{{"ids": [{t.id}]}}', content_type="application/json")
        t.refresh_from_db()
        self.assertFalse(t.needs_review)

    def test_rebuild_and_never_touch_a_real_user(self):
        demo.build("demo", "another-pass")
        self.assertEqual(trans.objects.filter(user_id__username="demo").count() > 0, True)
        real = register(self.client_class(), "alex")
        with self.assertRaises(ValueError):
            demo.build("alex", "x")
        self.assertTrue(type(real).objects.filter(username="alex", email="alex@example.com").exists())
