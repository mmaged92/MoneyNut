"""Shared targets now show in Personal as well as Family. Where someone kept the same target
twice (one personal, one Family), keep only the shared one so Personal doesn't count it twice."""
from django.db import migrations


def merge(apps, schema_editor):
    Row = apps.get_model("target", "budget_target")
    for r in Row.objects.filter(family_id__isnull=False):
        copy = Row.objects.filter(user_id=r.user_id, family_id__isnull=True, category_id=r.category_id,
                                  date=r.date, target=r.target, frequency=r.frequency).first()
        if copy:
            copy.delete()


class Migration(migrations.Migration):
    dependencies = [("target", "0021_fix_default_category_spelling")]
    operations = [migrations.RunPython(merge, migrations.RunPython.noop)]
