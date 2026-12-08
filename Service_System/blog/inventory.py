import json
from pathlib import Path

from django.db import transaction
from django.db.models import F

from .models import CheckoutConfirmation, Inventory, LoanItem, ReturnConfirmation, ReturnInspection


CAPACITY = json.loads(Path(__file__).with_name('inventory.json').read_text(encoding='utf-8'))
INVENTORY_ID = 1


def stock_snapshot():
    return {'available': Inventory.objects.get(pk=INVENTORY_ID).available, 'capacity': CAPACITY}


def stock_rows():
    snapshot = stock_snapshot()
    return [
        {'label': label, 'available': snapshot['available'][key], 'capacity': snapshot['capacity'][key]}
        for key, label in LoanItem.EQUIPMENT_CHOICES
    ]


@transaction.atomic
def confirm_inventory(inspection, reviewer, quantities):
    # Acquire the stock write lock before reading it, including on SQLite.
    Inventory.objects.filter(pk=INVENTORY_ID).update(available=F('available'))
    inventory = Inventory.objects.get(pk=INVENTORY_ID)
    loan = inspection.loan
    checkout = CheckoutConfirmation.objects.filter(loan=loan).first()
    if inspection.operation == ReturnInspection.Operation.CHECKOUT:
        if checkout is not None:
            return
        if not quantities:
            raise ValueError('대여 품목 수량을 한 개 이상 입력하세요.')
        for key, amount in quantities.items():
            if amount > inventory.available[key]:
                raise ValueError('가용 재고가 부족한 품목이 있습니다.')
            inventory.available[key] -= amount
        CheckoutConfirmation.objects.create(
            loan=loan, inspection=inspection, confirmed_by=reviewer, quantities=quantities,
        )
    else:
        if ReturnConfirmation.objects.filter(loan=loan).exists():
            return
        if checkout is None:
            raise ValueError('대여 확정 후에 반납할 수 있습니다.')
        if quantities != checkout.quantities:
            raise ValueError('첫 버전에서는 대여한 품목과 수량을 모두 반납해야 합니다.')
        for key, amount in quantities.items():
            if inventory.available[key] + amount > CAPACITY[key]:
                raise ValueError('반납 수량을 더하면 최대 재고를 초과합니다.')
            inventory.available[key] += amount
        ReturnConfirmation.objects.create(
            loan=loan, inspection=inspection, confirmed_by=reviewer, expected_quantities=quantities,
        )
    inventory.save(update_fields=['available'])
