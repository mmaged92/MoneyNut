"""Credit card payments ("Payment Received - Thank you") that were imported as
income because the card's account wasn't marked Credit: make them credit card
payments again."""
import re

from django.db import migrations

CARD_PAYMENT = re.compile(r"payment.*thank\s*you|thank\s*you.*payment", re.I)


def fix(apps, schema_editor):
    trans = apps.get_model("trans", "trans")
    categories_table = apps.get_model("target", "categories_table")
    main_category = apps.get_model("target", "main_category")
    for t in trans.objects.filter(IO="income", description__icontains="thank"):
        if not CARD_PAYMENT.search(t.description or ""):
            continue
        sub = categories_table.objects.filter(user_id=t.user_id_id, categories_name="credit card payment").first()
        main = main_category.objects.filter(user_id=t.user_id_id, category_name="credit card payment").first()
        if sub is None or main is None:
            continue
        t.IO = "credit card payment"
        t.category_id = sub
        t.main_category_id = main
        t.save(update_fields=["IO", "category_id", "main_category_id"])


class Migration(migrations.Migration):
    dependencies = [
        ("trans", "0024_upload_confirm"),
        ("target", "0021_fix_default_category_spelling"),
    ]
    operations = [migrations.RunPython(fix, migrations.RunPython.noop)]
