from django.contrib import admin

from .models import Loan, LoanItem, ReturnInspection


class LoanItemInline(admin.TabularInline):
    model = LoanItem
    extra = 1


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    inlines = [LoanItemInline]
    readonly_fields = ('borrower',)

    def get_readonly_fields(self, request, obj=None):
        return ('number', 'borrower') if obj and obj.borrower_id else self.readonly_fields

    def get_inlines(self, request, obj=None):
        return [] if obj and obj.borrower_id else self.inlines


@admin.register(ReturnInspection)
class ReturnInspectionAdmin(admin.ModelAdmin):
    list_display = ('id', 'loan', 'operation', 'status', 'submitted_by', 'created_at')
    list_select_related = ('loan', 'submitted_by')
    fields = ('id', 'loan', 'operation', 'status', 'submitted_by', 'created_at', 'review_note')
    readonly_fields = ('id', 'loan', 'operation', 'status', 'submitted_by', 'created_at')

    def save_model(self, request, obj, form, change):
        obj.save(update_fields=['review_note'])

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
