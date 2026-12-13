from django.db import models
from target.models import categories_table, main_category
from accounts.models import Accounts, Bank
from django.contrib.auth.models import User
from family.models import family
# Create your models here.

class categorization(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    keyword = models.CharField(max_length=255)
    category_id = models.ForeignKey(categories_table, on_delete=models.CASCADE, null=True)
    family_id = models.ForeignKey(family, on_delete=models.CASCADE, null=True, blank=True)

class trans(models.Model):
    user_id =  models.ForeignKey(User, on_delete=models.CASCADE)
    description = models.CharField(max_length=255)
    date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    category_id = models.ForeignKey(categories_table, on_delete=models.CASCADE, null=True)
    main_category_id = models.ForeignKey(main_category, on_delete=models.CASCADE, null=True)
    IO = models.CharField(max_length=255)
    Accounts_id = models.ForeignKey(Accounts, on_delete=models.CASCADE, null=True)
    family_id = models.ForeignKey(family, on_delete=models.CASCADE, null=True, blank=True)
    # How the category was chosen: manual, keyword, rule (import direction rules),
    # auto (learned model, waiting for review) or confirmed (auto, approved by the user).
    category_source = models.CharField(max_length=20, default='manual')
    needs_review = models.BooleanField(default=False, db_index=True)
    auto_confidence = models.FloatField(null=True, blank=True)
    auto_reason = models.CharField(max_length=255, blank=True, default='')
    notes = models.CharField(max_length=500, blank=True, default='')
    # Unusual-spending flag: '' (none), 'new' (first time at this merchant) or 'warn'.
    alert_level = models.CharField(max_length=10, blank=True, default='', db_index=True)
    alert_reason = models.CharField(max_length=255, blank=True, default='')
    alert_cleared = models.BooleanField(default=False)
    alert_emailed = models.BooleanField(default=False)

class FileMapping(models.Model):
    account_id =  models.ForeignKey(Accounts, on_delete=models.CASCADE)
    Date_header_name = models.CharField(max_length=255, null=True)
    Amount_header_name = models.CharField(max_length=255, null=True)
    Description_header_name = models.CharField(max_length=255, null=True)
    # Credit cards: does this bank write purchases as negative amounts? None = not known yet.
    purchases_negative = models.BooleanField(null=True, blank=True)
    

    

class UploadRule(models.Model):
    """Which account a bank file belongs to, remembered from the file name
    (without dates and numbers) when you pick or change it on upload."""
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    key = models.CharField(max_length=200)
    account = models.ForeignKey(Accounts, on_delete=models.CASCADE)

    class Meta:
        unique_together = [("user", "key")]


class PendingUpload(models.Model):
    """A dropped file waiting for you to confirm its account. Removed once
    imported, or after a day."""
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    filename = models.CharField(max_length=255)
    content = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
