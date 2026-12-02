from django.db import models
from django.contrib.auth.models import User
from family.models import family
# Create your models here.
class Bank(models.Model):
    Bank = models.CharField(max_length=255, null=True, blank=True)
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    family_id = models.ForeignKey(family, on_delete=models.CASCADE, null=True, blank=True)


class Accounts(models.Model):
    user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    Bank = models.ForeignKey(Bank, on_delete=models.CASCADE)
    account_type = models.CharField(max_length=255, null=True, blank=True)   # Debit/credit/saving
    account_name = models.CharField(max_length=255, null=True, blank=True)   
    account_number = models.CharField(max_length=34, null=True, blank=True) 
    family_id = models.ForeignKey(family, on_delete=models.CASCADE, null=True, blank=True)
    Starting_balance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    Starting_balance_date = models.DateField(null=True, blank=True)
    Balance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)


class AccountShare(models.Model):
    """One account shared by its owner with one other person (a joint account).

    The person gets an email with a link; once they accept, the account and all
    its transactions show up in their MoneyNut too, and in both people's Family view.
    """
    PENDING, ACCEPTED = 'pending', 'accepted'
    account = models.ForeignKey(Accounts, on_delete=models.CASCADE, related_name='shares')
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='shares_given')
    member = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='shares_received')
    email = models.EmailField()
    token = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=10, default=PENDING)
    created = models.DateTimeField(auto_now_add=True)
    accepted = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['account', 'email'], name='one_share_per_account_email')]

    def __str__(self):
        return f"{self.account.account_name} → {self.email} ({self.status})"
