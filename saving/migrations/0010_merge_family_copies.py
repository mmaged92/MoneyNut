"""Shared income, saving targets and goals now show in Personal as well as Family. Where someone
kept the same row twice (one personal, one Family), keep only the shared one."""
from django.db import migrations

SAME = {
    "expectedIncome": ("date", "Expected_income", "frequency"),
    "SavingTarget": ("date", "Saving_target", "frequency"),
    "SavingGoal": ("Goal_name", "Goal", "due_date", "Account"),
}


def merge(apps, schema_editor):
    for name, fields in SAME.items():
        Row = apps.get_model("saving", name)
        for r in Row.objects.filter(family_id__isnull=False):
            copy = Row.objects.filter(user_id=r.user_id, family_id__isnull=True,
                                      **{f: getattr(r, f) for f in fields}).first()
            if copy:
                copy.delete()


class Migration(migrations.Migration):
    dependencies = [("saving", "0009_alter_expectedincome_expected_income_and_more")]
    operations = [migrations.RunPython(merge, migrations.RunPython.noop)]
