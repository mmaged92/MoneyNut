from django.db import models
from django.contrib.auth.models import User


# Create your models here.
class UserProfile(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    Birth_date = models.DateField(auto_now=False, auto_now_add=False, null=True, blank=True)
    Address = models.CharField(max_length=255, null=True, blank=True)
    Country = models.CharField(max_length=255, null=True, blank=True)
    Region = models.CharField(max_length=255, null=True, blank=True)
    ZIP_Code = models.CharField(max_length=255, null=True, blank=True)
    Marital_Status = models.CharField(max_length=255, null=True, blank=True)
    Phone_number = models.CharField(max_length=30, null=True, blank=True)
    Job_Title = models.CharField(max_length=255, null=True, blank=True)
    Gender = models.CharField(max_length=255, null=True, blank=True)
    hide_setup_checklist = models.BooleanField(default=False)
    # Email notifications (addresses are in NotificationEmail)
    notify_unusual = models.BooleanField(default=True)
    notify_new_merchants = models.BooleanField(default=True)
    notify_over_budget = models.BooleanField(default=True)
    notify_bills = models.BooleanField(default=True)
    last_over_budget_month = models.CharField(max_length=7, blank=True, default='')
    last_bills_notice = models.DateField(null=True, blank=True)


class NotificationEmail(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notification_emails')
    email = models.EmailField()

    class Meta:
        unique_together = ('user_id', 'email')