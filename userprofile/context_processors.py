"""Values every page's menu needs (layout.html)."""
from family.models import familyMemebers


def nav(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    first = (user.first_name or user.username or "?")[:1]
    last = (user.last_name or "")[:1]
    return {
        "mn_in_family": familyMemebers.objects.filter(user_id=user).exists(),
        "mn_initials": (first + last).upper(),
    }
