"""Joint accounts: share one account with another person by email.

Flow: the owner enters an email -> an invitation email with a link is sent ->
the other person signs in (or signs up with that email) and accepts ->
both people now see the account and its transactions, and a Family view.
"""
import secrets

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import EmailMessage
from django.db import transaction as db_transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from family.models import family, familyMemebers
from target.models import categories_table, main_category
from trans.models import trans

from .models import AccountShare


class ShareError(Exception):
    """A problem the person can fix; the message is shown to them."""


def invite(owner, account, email, site_url):
    email = (email or "").strip().lower()
    if account.user_id_id != owner.id:
        raise ShareError("Only the account's owner can share it.")
    if not email or "@" not in email:
        raise ShareError("Enter a valid email address.")
    if email == (owner.email or "").lower():
        raise ShareError("That's your own email address.")
    share = AccountShare.objects.filter(account=account, email__iexact=email).first()
    if share and share.status == AccountShare.ACCEPTED:
        raise ShareError(f"{account.account_name} is already shared with {email}.")
    if share is None:
        share = AccountShare.objects.create(account=account, owner=owner, email=email,
                                            token=secrets.token_urlsafe(32))
    send_invitation(share, site_url)
    return share


def send_invitation(share, site_url):
    link = site_url.rstrip("/") + reverse("share_accept", args=[share.token])
    owner = share.owner
    body = render_to_string("account/share_invite.html", {
        "owner_name": owner.get_full_name() or owner.username,
        "account_name": share.account.account_name,
        "link": link,
        "has_account": User.objects.filter(email__iexact=share.email).exists(),
        "signup_link": site_url.rstrip("/") + reverse("register"),
        "site_url": site_url.rstrip("/"), "button_url": link, "button_label": "Accept the invitation",
        "preheader": f"{owner.get_full_name() or owner.username} shared {share.account.account_name} with you",
        "subject": "Joint account invitation",
    })
    msg = EmailMessage(subject=f"{owner.first_name or owner.username} shared an account with you on MoneyNut",
                       body=body, from_email=settings.DEFAULT_FROM_EMAIL, to=[share.email])
    msg.content_subtype = "html"
    msg.send()


def _join_household(owner, member):
    """Put both people in one household (used for the Family budget)."""
    mine = familyMemebers.objects.filter(user_id=owner).first()
    theirs = familyMemebers.objects.filter(user_id=member).first()
    if mine and theirs and mine.family_id_id and theirs.family_id_id and mine.family_id_id != theirs.family_id_id:
        raise ShareError("You're already sharing accounts with a different household.")
    group = (mine and mine.family_id) or (theirs and theirs.family_id) or family.objects.create(Token=secrets.token_hex(16))
    for user, row in ((owner, mine), (member, theirs)):
        if row is None:
            familyMemebers.objects.create(user_id=user, family_id=group)
        elif row.family_id_id != group.id:
            row.family_id = group
            row.save(update_fields=["family_id"])
    return group


def _share_categories(a, b):
    """Give each person the other's category names, so reports line up by name."""
    for src, dst in ((a, b), (b, a)):
        have = set(categories_table.objects.filter(user_id=dst).values_list("categories_name", flat=True))
        for cat in categories_table.objects.filter(user_id=src).select_related("main_category_id"):
            if cat.categories_name in have:
                continue
            main_name = cat.main_category_id.category_name if cat.main_category_id else "unassigned"
            main, _ = main_category.objects.get_or_create(user_id=dst, category_name=main_name)
            categories_table.objects.create(user_id=dst, categories_name=cat.categories_name,
                                            main_category_id=main, Fixed_fees=cat.Fixed_fees)
            have.add(cat.categories_name)


@db_transaction.atomic
def accept(share, user):
    if share.status == AccountShare.ACCEPTED:
        if share.member_id == user.id:
            return share
        raise ShareError("This invitation was already accepted.")
    if (user.email or "").lower() != share.email.lower():
        raise ShareError(f"This invitation was sent to {share.email}. Sign in with that email to accept it.")
    if share.owner_id == user.id:
        raise ShareError("You can't accept your own invitation.")
    _join_household(share.owner, user)
    _share_categories(share.owner, user)
    share.member = user
    share.status = AccountShare.ACCEPTED
    share.accepted = timezone.now()
    share.save(update_fields=["member", "status", "accepted"])
    return share


@db_transaction.atomic
def stop(share, user):
    """Owner stops sharing, or the other person leaves. The account's
    transactions stay with the owner, including ones the other person uploaded."""
    if user.id not in (share.owner_id, share.member_id):
        raise ShareError("That isn't your share.")
    trans.objects.filter(Accounts_id=share.account).exclude(user_id=share.owner).update(user_id=share.owner)
    share.delete()


def pending_for(user):
    if not user.email:
        return AccountShare.objects.none()
    return (AccountShare.objects.filter(email__iexact=user.email, status=AccountShare.PENDING)
            .exclude(owner=user).select_related("account", "owner"))
