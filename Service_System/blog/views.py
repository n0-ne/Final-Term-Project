import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import F, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from Edge_System.web_inference import analyze

from .forms import StockConfirmationForm
from .inventory import confirm_inventory, stock_rows, stock_snapshot
from .models import Loan, LoanItem, ReturnConfirmation, ReturnInspection
from .serializers import InspectionResultSerializer, ManualQuantitiesSerializer, ReturnInspectionSerializer


logger = logging.getLogger(__name__)
WEB_ANALYSIS_TIMEOUT = timedelta(minutes=5)


def visible_inspections(user):
    inspections = ReturnInspection.objects.select_related('loan').order_by('-pk')
    if user.is_staff:
        return inspections
    return inspections.filter(submitted_by=user)


def can_review_return(user):
    return user.is_staff and user.has_perm('blog.change_returninspection')


def lock_loan(loan_id):
    # A write serializes edits and confirmations on SQLite as well.
    Loan.objects.filter(pk=loan_id).update(number=F('number'))


def ready_for_web_analysis(now):
    return Q(status=ReturnInspection.Status.PENDING) | Q(
        status=ReturnInspection.Status.PROCESSING,
        web_analysis_started_at__lte=now - WEB_ANALYSIS_TIMEOUT,
    )


def save_analysis(inspection, claim, data):
    with transaction.atomic():
        if not claim.update(
            status=ReturnInspection.Status.ANALYZED, detections=data['detections'],
            vr_tags=data['vr_tags'], laptop_candidates=data['laptop_candidates'],
            web_analysis_started_at=None,
        ):
            return False
        inspection.result_image = data['result_image']
        inspection.save(update_fields=['result_image'])
    return True


def compare_counts(expected, detected, vr_tag_count=0, manual=None):
    manual = manual or {}
    rows = []
    for equipment, label in LoanItem.EQUIPMENT_CHOICES:
        planned = expected.get(equipment, 0)
        automatic = detected.get(equipment)
        entered = manual.get(equipment)
        actual = automatic if entered is None else entered
        tag_count = vr_tag_count if equipment == LoanItem.VR_HEADSET else 0
        if not planned and not automatic and not tag_count and entered is None:
            continue
        if tag_count and entered is None:
            status_text = f'태그 확인 {tag_count}개'
        elif actual is None:
            status_text = '실물 확인'
        elif actual < planned:
            status_text = f'누락 의심 {planned - actual}개'
        elif actual > planned:
            status_text = f'초과 검출 {actual - planned}개'
        else:
            status_text = '일치'
        rows.append({'label': label, 'planned': planned, 'actual': automatic, 'manual': entered, 'status': status_text})
    return rows


@login_required(login_url='rest_framework:login')
def inspection_results(request, pk=None):
    results = visible_inspections(request.user)
    if pk is None:
        return render(request, 'blog/inspection_results.html', {'results': results, 'stock': stock_rows()})
    inspection = get_object_or_404(results.select_related(
        'loan__return_confirmation__confirmed_by', 'loan__checkout_confirmation__confirmed_by',
        'loan__checkout_confirmation__inspection',
    ), pk=pk)
    counts = inspection.detection_counts
    is_checkout = inspection.operation == ReturnInspection.Operation.CHECKOUT
    checkout = getattr(inspection.loan, 'checkout_confirmation', None)
    returned = getattr(inspection.loan, 'return_confirmation', None)
    confirmation = checkout if is_checkout else returned
    if is_checkout:
        expected = {}
    elif returned:
        expected = returned.expected_quantities
    elif checkout:
        expected = checkout.quantities
    else:
        expected = dict(inspection.loan.items.values_list('equipment', 'quantity'))
    analyzed = inspection.status == ReturnInspection.Status.ANALYZED
    vr_tags = inspection.vr_tags
    vr_tag_count = len(vr_tags)
    same_vr_assets = None
    if not is_checkout and checkout and vr_tags and checkout.inspection.vr_tags:
        same_vr_assets = (
            {tag['asset_id'] for tag in vr_tags}
            == {tag['asset_id'] for tag in checkout.inspection.vr_tags}
        )
    can_review = can_review_return(request.user)
    stock_form = None
    if inspection.loan.borrower_id and can_review and analyzed and not confirmation and (is_checkout or checkout):
        stock_form = StockConfirmationForm(initial={
            LoanItem.VR_HEADSET: vr_tag_count, **counts, **inspection.manual_quantities,
        })
    confirmed_quantities = checkout.quantities if is_checkout and checkout else {}
    return render(request, 'blog/inspection_results.html', {
        'inspection': inspection,
        'can_detect': results.filter(ready_for_web_analysis(timezone.now()), pk=inspection.pk).exists(),
        'counts': [(label, counts[value]) for value, label in ReturnInspection.Equipment.choices],
        'confirmation': confirmation,
        'has_expected_quantities': bool(expected),
        'comparison': compare_counts(expected, counts, vr_tag_count, inspection.manual_quantities)
        if expected and analyzed else [],
        'manual_quantities': [
            (label, inspection.manual_quantities[key])
            for key, label in LoanItem.EQUIPMENT_CHOICES if key in inspection.manual_quantities
        ],
        'laptop_candidate_scores': [f'{box["confidence"]:.1%}' for box in inspection.laptop_candidates],
        'analyzed': analyzed,
        'vr_tags': vr_tags,
        'same_vr_assets': same_vr_assets,
        'can_review_return': can_review,
        'stock': stock_rows(),
        'stock_form': stock_form,
        'is_checkout': is_checkout,
        'checkout': checkout,
        'confirmed_quantities': [
            (label, confirmed_quantities[key])
            for key, label in LoanItem.EQUIPMENT_CHOICES if key in confirmed_quantities
        ],
    })


@login_required(login_url='rest_framework:login')
@require_POST
def detect_inspection(request, pk):
    inspections = visible_inspections(request.user)
    inspection = get_object_or_404(inspections, pk=pk)
    now = timezone.now()
    if not inspections.filter(ready_for_web_analysis(now), pk=pk).update(
        status=ReturnInspection.Status.PROCESSING, claimed_by=None, web_analysis_started_at=now,
    ):
        messages.info(request, '이미 분석 중이거나 분석이 완료된 검수입니다.')
        return redirect('inspection_result_detail', pk=pk)

    claim = ReturnInspection.objects.filter(
        pk=pk, status=ReturnInspection.Status.PROCESSING, web_analysis_started_at=now,
    )
    try:
        with inspection.photo.open('rb') as original:
            detections, candidates, tags, image = analyze(
                original.read(), settings.INSPECTION_MODEL, settings.INSPECTION_VR_REGISTRY,
            )
        result = InspectionResultSerializer(data={
            'detections': detections,
            'laptop_candidates': candidates,
            'vr_tags': tags,
            'result_image': SimpleUploadedFile(f'inspection-{pk}.jpg', image, content_type='image/jpeg'),
        })
        result.is_valid(raise_exception=True)
        save_analysis(inspection, claim, result.validated_data)
    except Exception:
        logger.exception('Web analysis failed for inspection %s', pk)
        messages.error(request, '검출을 완료하지 못했습니다. 잠시 후 다시 시도하세요.')
    finally:
        claim.update(status=ReturnInspection.Status.PENDING, web_analysis_started_at=None)
    return redirect('inspection_result_detail', pk=pk)


@login_required(login_url='rest_framework:login')
@require_POST
def confirm_return(request, pk):
    if not can_review_return(request.user):
        raise PermissionDenied

    inspection = get_object_or_404(visible_inspections(request.user), pk=pk)
    if request.POST.get('verified') != 'yes':
        messages.error(request, '사진과 실물을 확인한 뒤 확인란을 선택하세요.')
    elif inspection.status != ReturnInspection.Status.ANALYZED:
        messages.error(request, f'분석이 완료된 검수 건에서 {inspection.get_operation_display()}을 확정할 수 있습니다.')
    elif inspection.loan.borrower_id:
        form = StockConfirmationForm(request.POST)
        if not form.is_valid():
            messages.error(request, '모든 품목의 확인 수량을 0부터 최대 재고 사이의 숫자로 입력하세요.')
        else:
            try:
                with transaction.atomic():
                    lock_loan(inspection.loan_id)
                    confirm_inventory(inspection, request.user, form.quantities)
            except ValueError as error:
                messages.error(request, str(error))
    else:
        expected = dict(inspection.loan.items.values_list('equipment', 'quantity'))
        if not expected:
            messages.error(request, '예정 품목을 먼저 등록하세요.')
        else:
            with transaction.atomic():
                lock_loan(inspection.loan_id)
                ReturnConfirmation.objects.get_or_create(loan=inspection.loan, defaults={
                    'inspection': inspection,
                    'confirmed_by': request.user,
                    'expected_quantities': expected,
                })
    return redirect('inspection_result_detail', pk=inspection.pk)


class ReturnInspectionViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = ReturnInspectionSerializer
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return visible_inspections(self.request.user).select_related(
            'loan__checkout_confirmation', 'loan__return_confirmation',
        )

    def perform_create(self, serializer, operation=ReturnInspection.Operation.RETURN):
        serializer.save(submitted_by=self.request.user, operation=operation)

    @action(detail=False, methods=['post'])
    def checkout(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer, ReturnInspection.Operation.CHECKOUT)
        return Response(serializer.data, status=status.HTTP_201_CREATED,
                        headers=self.get_success_headers(serializer.data))

    @action(detail=False, methods=['get'])
    def inventory(self, request):
        return Response(stock_snapshot())

    @action(detail=True, methods=['post'], url_path='manual-quantities')
    def manual_quantities(self, request, pk=None):
        inspection = self.get_object()
        if inspection.submitted_by_id != request.user.pk:
            raise PermissionDenied
        payload = ManualQuantitiesSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        with transaction.atomic():
            lock_loan(inspection.loan_id)
            inspection.refresh_from_db()
            if inspection.operation_confirmation is not None:
                return Response({'detail': '확정된 대여·반납의 수량은 수정할 수 없습니다.'},
                                status=status.HTTP_409_CONFLICT)
            inspection.manual_quantities = payload.validated_data['quantities']
            inspection.save(update_fields=['manual_quantities'])
        return Response(self.get_serializer(inspection).data)

    @action(detail=False, methods=['post'], authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def claim(self, request):
        pending = ReturnInspection.objects.filter(status=ReturnInspection.Status.PENDING)
        claimed = self._claim_pending(pending)
        return claimed if claimed is not None else Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='claim', authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def claim_inspection(self, request, pk=None):
        inspection = self.get_object()
        pending = ReturnInspection.objects.filter(pk=inspection.pk, status=ReturnInspection.Status.PENDING)
        claimed = self._claim_pending(pending)
        if claimed is not None:
            return claimed
        return Response({'detail': 'Only a pending inspection can be claimed.'},
                        status=status.HTTP_409_CONFLICT)

    def _claim_pending(self, pending):
        while (candidate := pending.order_by('pk').first()) is not None:
            if pending.filter(pk=candidate.pk).update(
                status=ReturnInspection.Status.PROCESSING, claimed_by=self.request.user,
            ):
                candidate.refresh_from_db()
                previous = ReturnInspection.objects.filter(
                    loan_id=candidate.loan_id,
                    status=ReturnInspection.Status.ANALYZED,
                    pk__lt=candidate.pk,
                ).order_by('-pk').first()
                payload = self.get_serializer(candidate).data
                payload['previous_inspection'] = None if previous is None else {
                    'id': previous.pk,
                    'detection_counts': previous.detection_counts,
                }
                return Response(payload)

    @action(detail=True)
    def original(self, request, pk=None):
        inspection = self.get_object()
        return FileResponse(inspection.photo.open('rb'))

    def _claimed_task(self, pk):
        return ReturnInspection.objects.filter(
            pk=pk, status=ReturnInspection.Status.PROCESSING, claimed_by=self.request.user,
        )

    @action(detail=True, methods=['post'], authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def result(self, request, pk=None):
        inspection = self.get_object()
        payload = InspectionResultSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        if not save_analysis(inspection, self._claimed_task(inspection.pk), payload.validated_data):
            return Response({'detail': 'Edge must claim this inspection first.'},
                            status=status.HTTP_409_CONFLICT)
        inspection.refresh_from_db()
        return Response(self.get_serializer(inspection).data)

    @action(detail=True, methods=['post'], authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def release(self, request, pk=None):
        inspection = self.get_object()
        if not self._claimed_task(inspection.pk).update(status=ReturnInspection.Status.PENDING, claimed_by=None):
            return Response({'detail': 'No current claim by this Edge.'}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)
