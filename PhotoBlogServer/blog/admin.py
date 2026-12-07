from django.contrib import admin
from .models import Loan, ReturnInspection

admin.site.register(Loan)


@admin.register(ReturnInspection)
class ReturnInspectionAdmin(admin.ModelAdmin):
    list_display = ('id', 'loan', 'status', 'submitted_by', 'created_at')
    list_select_related = ('loan', 'submitted_by')
    fields = ('id', 'loan', 'status', 'submitted_by', 'created_at', 'review_note')
    readonly_fields = ('id', 'loan', 'status', 'submitted_by', 'created_at')

    def save_model(self, request, obj, form, change):
        obj.save(update_fields=['review_note'])

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
