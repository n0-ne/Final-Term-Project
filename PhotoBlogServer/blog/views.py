from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, render
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from .models import ReturnInspection
from .serializers import InspectionResultSerializer, ReturnInspectionSerializer


def visible_inspections(user):
    inspections = ReturnInspection.objects.select_related('loan').order_by('-pk')
    if user.is_staff:
        return inspections
    return inspections.filter(submitted_by=user)


@login_required(login_url='rest_framework:login')
def inspection_results(request, pk=None):
    results = visible_inspections(request.user)
    if pk is None:
        return render(request, 'blog/inspection_results.html', {'results': results})
    inspection = get_object_or_404(results, pk=pk)
    counts = inspection.detection_counts
    return render(request, 'blog/inspection_results.html', {
        'inspection': inspection,
        'counts': [(label, counts[value]) for value, label in ReturnInspection.Equipment.choices],
    })


class ReturnInspectionViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = ReturnInspectionSerializer
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return visible_inspections(self.request.user)

    def perform_create(self, serializer):
        serializer.save(submitted_by=self.request.user)

    @action(detail=False, methods=['post'], authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def claim(self, request):
        pending = ReturnInspection.objects.filter(status=ReturnInspection.Status.PENDING)
        while (candidate := pending.order_by('pk').first()) is not None:
            if pending.filter(pk=candidate.pk).update(
                status=ReturnInspection.Status.PROCESSING, claimed_by=request.user,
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
        return Response(status=status.HTTP_204_NO_CONTENT)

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
        with transaction.atomic():
            if not self._claimed_task(inspection.pk).update(
                status=ReturnInspection.Status.ANALYZED, detections=payload.validated_data['detections'],
            ):
                return Response({'detail': 'Edge must claim this inspection first.'},
                                status=status.HTTP_409_CONFLICT)
            inspection.result_image = payload.validated_data['result_image']
            inspection.save(update_fields=['result_image'])
        inspection.refresh_from_db()
        return Response(self.get_serializer(inspection).data)

    @action(detail=True, methods=['post'], authentication_classes=[TokenAuthentication],
            permission_classes=[IsAdminUser])
    def release(self, request, pk=None):
        inspection = self.get_object()
        if not self._claimed_task(inspection.pk).update(status=ReturnInspection.Status.PENDING, claimed_by=None):
            return Response({'detail': 'No current claim by this Edge.'}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)
