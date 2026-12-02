"""Values every page's menu needs (layout.html)."""


def nav(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from budgetapp.scope import FAMILY, SESSION_KEY, Scope
    from accounts.sharing import pending_for
    scope = Scope(user, request.session.get(SESSION_KEY))
    first = (user.first_name or user.username or "?")[:1]
    last = (user.last_name or "")[:1]
    return {
        "mn_has_joint": scope.has_joint,
        "mn_family_view": scope.is_family,
        "mn_invites": pending_for(user).count(),
        "mn_initials": (first + last).upper(),
    }
