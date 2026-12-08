from rest_framework import serializers

from .models import Loan, ReturnInspection


class ReturnInspectionSerializer(serializers.ModelSerializer):
    url = serializers.HyperlinkedIdentityField(view_name='return-inspection-detail')
    loan = serializers.IntegerField(source='loan.number', min_value=1, max_value=2147483647, label='대여 번호')
    photo = serializers.ImageField(label='검수 사진')
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    operation_display = serializers.CharField(source='get_operation_display', read_only=True)
    detection_counts = serializers.DictField(read_only=True)
    confirmed = serializers.SerializerMethodField()

    class Meta:
        model = ReturnInspection
        fields = (
            'id', 'url', 'loan', 'photo', 'status', 'status_display', 'created_at',
            'result_image', 'detections', 'detection_counts', 'vr_tags', 'operation', 'operation_display', 'confirmed',
        )
        read_only_fields = ('id', 'status', 'created_at', 'result_image', 'detections', 'vr_tags', 'operation')

    def create(self, validated_data):
        number = validated_data.pop('loan')['number']
        user = validated_data['submitted_by']
        if validated_data['operation'] == ReturnInspection.Operation.CHECKOUT:
            loan, _ = Loan.objects.get_or_create(number=number, defaults={'borrower': user})
            if loan.borrower_id != user.pk or hasattr(loan, 'checkout_confirmation'):
                raise serializers.ValidationError({
                    'loan': '이미 사용 중인 대여 번호입니다. 새 번호를 입력하세요.',
                    'code': ['loan_number_in_use'],
                })
        else:
            loan = Loan.objects.filter(number=number).first()
            if loan is None or (loan.borrower_id and loan.borrower_id != user.pk):
                raise serializers.ValidationError({
                    'loan': '사용 가능한 대여 번호를 찾을 수 없습니다.',
                    'code': ['loan_not_found'],
                })
            if loan.borrower_id and not hasattr(loan, 'checkout_confirmation'):
                raise serializers.ValidationError({
                    'loan': '관리자가 대여를 확정한 뒤 반납 사진을 등록하세요.',
                    'code': ['checkout_first'],
                })
            if loan.borrower_id and hasattr(loan, 'return_confirmation'):
                raise serializers.ValidationError({
                    'loan': '이미 반납이 확정된 대여입니다.',
                    'code': ['loan_closed'],
                })
        return ReturnInspection.objects.create(loan=loan, **validated_data)

    def get_confirmed(self, inspection):
        related = ('checkout_confirmation' if inspection.operation == ReturnInspection.Operation.CHECKOUT
                   else 'return_confirmation')
        confirmation = getattr(inspection.loan, related, None)
        return confirmation is not None and confirmation.inspection_id == inspection.pk


class BoxSerializer(serializers.Serializer):
    bbox = serializers.ListField(
        child=serializers.FloatField(min_value=0, max_value=1), min_length=4, max_length=4,
    )

    def validate_bbox(self, bbox):
        left, top, right, bottom = bbox
        if not (left < right and top < bottom):
            raise serializers.ValidationError('Expected [left, top, right, bottom] with positive area.')
        return bbox


class DetectionSerializer(BoxSerializer):
    label = serializers.ChoiceField(choices=ReturnInspection.Equipment.values)
    confidence = serializers.FloatField(min_value=0, max_value=1)


class VRTagSerializer(BoxSerializer):
    asset_id = serializers.RegexField(r'\AVR-[0-9]{2,8}\Z')


class InspectionResultSerializer(serializers.Serializer):
    result_image = serializers.ImageField()
    detections = serializers.JSONField()
    vr_tags = serializers.JSONField(required=False, default=list)

    def validate_detections(self, value):
        detections = DetectionSerializer(data=value, many=True)
        detections.is_valid(raise_exception=True)
        return detections.validated_data

    def validate_vr_tags(self, value):
        payload = VRTagSerializer(data=value, many=True, max_length=10)
        payload.is_valid(raise_exception=True)
        tags = payload.validated_data
        if len({tag['asset_id'] for tag in tags}) != len(tags):
            raise serializers.ValidationError('Each VR asset ID may occur only once.')
        return tags
