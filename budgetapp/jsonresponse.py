"""JsonResponse that sends money (Decimal) as plain numbers.

Django's default encoder turns Decimal into a string ("12.50"), which the
charts and grids would treat as text. Amounts are already rounded to cents,
so sending them as numbers is safe.
"""
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.http import JsonResponse as _JsonResponse


class MoneyJSONEncoder(DjangoJSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


def JsonResponse(data, encoder=MoneyJSONEncoder, safe=True, **kwargs):
    return _JsonResponse(data, encoder=encoder, safe=safe, **kwargs)
