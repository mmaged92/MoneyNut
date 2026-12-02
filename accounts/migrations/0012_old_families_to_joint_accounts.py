"""Move the old "share everything" families to joint accounts.

Before: joining a family stamped every row of every member with family_id, and
the family pages added everything up. Now: accounts are shared one by one, and
family_id on budget / saving rows means "the Family budget".

So for each old family: every member's accounts become joint with the other
members (that is what they shared before), and all the old stamps are cleared,
so each person's budgets, goals and categories are personal again. The family
itself stays as the household used for the new Family budget.
"""
import secrets

from django.db import migrations


def forwards(apps, schema_editor):
    Family = apps.get_model("family", "family")
    Member = apps.get_model("family", "familyMemebers")
    Accounts = apps.get_model("accounts", "Accounts")
    AccountShare = apps.get_model("accounts", "AccountShare")
    User = apps.get_model("auth", "User")

    for fam in Family.objects.all():
        user_ids = list(Member.objects.filter(family_id=fam).values_list("user_id", flat=True))
        users = {u.id: u for u in User.objects.filter(id__in=user_ids)}
        for owner_id in user_ids:
            for account in Accounts.objects.filter(user_id_id=owner_id):
                for member_id in user_ids:
                    if member_id == owner_id or member_id not in users:
                        continue
                    member = users[member_id]
                    email = (member.email or f"user{member.id}@moneynut.local").lower()
                    if AccountShare.objects.filter(account=account, email=email).exists():
                        continue
                    AccountShare.objects.create(account=account, owner_id=owner_id, member_id=member_id,
                                                email=email, token=secrets.token_urlsafe(32), status="accepted")

    # Clear the old stamps with plain SQL, so this migration doesn't need the
    # model history of every app. A table that doesn't exist yet has no old data.
    conn = schema_editor.connection
    tables = set(conn.introspection.table_names())
    for table in ("trans_trans", "trans_categorization", "target_categories_table", "target_main_category",
                  "target_budget_target", "accounts_bank", "accounts_accounts", "saving_savingtarget",
                  "saving_savinggoal", "saving_expectedincome"):
        if table not in tables:
            continue
        with conn.cursor() as cursor:
            columns = {c.name for c in conn.introspection.get_table_description(cursor, table)}
            if "family_id_id" in columns:
                cursor.execute(f"UPDATE {table} SET family_id_id = NULL WHERE family_id_id IS NOT NULL")

class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0011_account_share"),
        ("family", "0012_invitationstatus_user_id"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
