from django.db import migrations

# Fix two misspelled default category names for existing users.
# Only exact default spellings are changed, and never if the user already
# has a category with the corrected name.
RENAMES = [("categories_table", "categories_name", "proparty tax", "property tax"),
           ("main_category", "category_name", "Miscellanous", "Miscellaneous")]


def forwards(apps, schema_editor):
    for model_name, field, old, new in RENAMES:
        Model = apps.get_model("target", model_name)
        for obj in Model.objects.filter(**{field: old}):
            if not Model.objects.filter(user_id=obj.user_id, **{field: new}).exists():
                setattr(obj, field, new)
                obj.save(update_fields=[field])


def backwards(apps, schema_editor):
    for model_name, field, old, new in RENAMES:
        apps.get_model("target", model_name).objects.filter(**{field: new}).update(**{field: old})


class Migration(migrations.Migration):
    dependencies = [("target", "0020_alter_budget_target_target_and_more")]
    operations = [migrations.RunPython(forwards, backwards)]
