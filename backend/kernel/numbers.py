"""Strict numeric validation for quantities and prices (no silent rounding)."""
from decimal import Decimal, InvalidOperation


def decimal_number(value,places=3):
    if type(value) not in (int,float,Decimal): raise ValueError("數量必須為數值")
    try:
        n=Decimal(str(value))
        if not n.is_finite() or not 0<n<=999999 or n!=n.quantize(Decimal(1).scaleb(-places)):
            raise ValueError("數量必須為正數、最多 999999 且精度符合契約")
        return n
    except InvalidOperation: raise ValueError("數量不合法")
