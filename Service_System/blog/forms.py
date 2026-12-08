from django import forms

from .inventory import CAPACITY
from .models import LoanItem


class StockConfirmationForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in LoanItem.EQUIPMENT_CHOICES:
            self.fields[key] = forms.IntegerField(label=label, min_value=0, max_value=CAPACITY[key])

    @property
    def quantities(self):
        return {key: amount for key, amount in self.cleaned_data.items() if amount}
