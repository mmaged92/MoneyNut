"""Whose money a page shows: Personal or Family.

Personal: everything the user owns, plus accounts other people shared with them
          (joint accounts), plus every transaction on those accounts.
Family:   only joint accounts (shared and accepted, in either direction), with the
          budget targets, saving targets, goals and expected income people chose to share.

Sharing a budget / income / saving row never moves it: ``family_id`` means "also show
this in Family". The row always stays in its owner's Personal view.

Transactions keep the category of whoever categorised them, so reports match
categories by name (categories_name / category_name), never by row id.
"""
from django.db.models import Q

PERSONAL, FAMILY = 'personal', 'family'
SESSION_KEY = 'mn_scope'


def shared_with(user):
    """Ids of accounts other people shared with ``user`` (accepted)."""
    from accounts.models import AccountShare
    return list(AccountShare.objects.filter(member=user, status=AccountShare.ACCEPTED)
                .values_list('account_id', flat=True))


def joint_accounts(user):
    """Ids of all joint accounts ``user`` is part of: shared by them or with them."""
    from accounts.models import AccountShare
    return list(AccountShare.objects.filter(Q(owner=user) | Q(member=user), status=AccountShare.ACCEPTED)
                .values_list('account_id', flat=True).distinct())


def household(user):
    """The family group (household) the user belongs to, or None."""
    from family.models import familyMemebers
    m = familyMemebers.objects.filter(user_id=user).select_related('family_id').first()
    return m.family_id if m else None


class Scope:
    """Filters for one page view. ``tq`` transactions, ``aq`` accounts,
    ``bq`` budget targets, ``sq`` saving targets / goals / expected income."""

    def __init__(self, user, mode=PERSONAL):
        self.user = user
        joint = joint_accounts(user)
        self.has_joint = bool(joint)
        self.family = household(user) if joint else None
        self.mode = FAMILY if (mode == FAMILY and joint and self.family) else PERSONAL
        if self.mode == FAMILY:
            self.account_ids = joint
            self.tq = Q(Accounts_id__in=joint)
            self.aq = Q(id__in=joint)
            self.bq = Q(family_id=self.family)
            self.sq = Q(family_id=self.family)
        else:
            self.account_ids = joint
            # My own transactions, plus anything on a joint account (mine or shared with me).
            self.tq = Q(user_id=user) | Q(Accounts_id__in=joint)
            self.aq = Q(user_id=user) | Q(id__in=joint)
            self.bq = Q(user_id=user)
            self.sq = Q(user_id=user)

    @property
    def is_family(self):
        return self.mode == FAMILY

    def family_for_new_rows(self):
        """family_id to stamp on budget/saving rows created in this view."""
        return self.family if self.is_family else None

    def categories(self):
        from target.models import categories_table
        return categories_table.objects.filter(user_id=self.user)

    def main_categories(self):
        from target.models import main_category
        return main_category.objects.filter(user_id=self.user)

    def transactions(self):
        from trans.models import trans
        return trans.objects.filter(self.tq)

    def accounts(self):
        from accounts.models import Accounts
        return Accounts.objects.filter(self.aq)


def get_scope(request):
    return Scope(request.user, request.session.get(SESSION_KEY, PERSONAL))


def locked_account_ids(scope):
    """Retirement accounts (RRSP, DPSP, pension…, or set to "Locked retirement" on Net worth)."""
    from networth.calc import account_group
    return [a.id for a in scope.accounts().select_related('nw_group', 'invest_account') if account_group(a)[1] == 'locked']


def for_reports(user_or_scope):
    """The scope without retirement accounts: Monthly, Annually, Insights and the dashboard
    show everyday money and TFSA-style investments only. Transactions pages still show all."""
    scope = as_scope(user_or_scope)
    if getattr(scope, 'reports_only', False):
        return scope
    locked = locked_account_ids(scope)
    if locked:
        scope.tq = scope.tq & ~Q(Accounts_id__in=locked)
        scope.aq = scope.aq & ~Q(id__in=locked)
    scope.reports_only = True
    return scope


def report_scope(request):
    return for_reports(get_scope(request))


def personal(user):
    """The Personal scope; used for editing rights and background jobs."""
    return Scope(user, PERSONAL)


def editable_transactions(user):
    """Transactions this user may change: their own and any on a joint account."""
    return personal(user).transactions()


def visible_accounts(user):
    """Accounts this user can use: their own and those shared with them."""
    return personal(user).accounts()


def as_scope(user_or_scope):
    """Accept a Scope or a User (background jobs pass a user: Personal view)."""
    return user_or_scope if isinstance(user_or_scope, Scope) else personal(user_or_scope)


def family_for_request(request):
    """Household to stamp on a new budget / income / saving row, or None (personal).

    Forms show a "Family" checkbox once the user has a joint account; it is
    ticked by default in the Family view. Without the checkbox, the view decides.
    """
    scope = get_scope(request)
    if not scope.family:
        return None
    if request.POST.get("family_present"):
        return scope.family if request.POST.get("family") else None
    return scope.family_for_new_rows()


def add_row(model, user, family, **fields):
    """Add a budget / income / saving row unless the user already has the same one.
    With ``family``, an existing personal row is shared instead of being added twice."""
    row = model.objects.filter(user_id=user, **fields).first()
    if row is None:
        return model.objects.create(user_id=user, family_id=family, **fields), True
    if family and row.family_id_id is None:
        row.family_id = family
        row.save(update_fields=["family_id"])
    return row, False


def delete_rows(rows, user):
    """Delete the user's own rows. Someone else's shared row only leaves the Family view:
    its owner keeps it in Personal."""
    rows.exclude(user_id=user).update(family_id=None)
    rows.filter(user_id=user).delete()


def row_family_info(row, user):
    """What the tables show about sharing: is it in Family, and whose is it."""
    return {"shared": row.family_id_id is not None,
            "owner": "You" if row.user_id_id == user.id else (row.user_id.first_name or row.user_id.username)}


def share_rows(request, rows_for):
    """POST JSON {ids, family}: show the selected rows in Family too, or stop showing them there.
    ``rows_for(scope)`` returns the rows this user may change. The owner never changes."""
    import json
    from budgetapp.jsonresponse import JsonResponse
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)
    data = json.loads(request.body or "{}")
    ids = [int(i) for i in data.get('ids', []) if str(i).isdigit()]
    scope = get_scope(request)
    if not scope.family:
        return JsonResponse({'error': 'Share an account first to have a Family view.'}, status=400)
    changed = rows_for(scope).filter(id__in=ids).update(family_id=scope.family if data.get('family') else None)
    return JsonResponse({'changed': changed})
