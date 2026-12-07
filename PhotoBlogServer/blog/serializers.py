from rest_framework import serializers

from .models import Loan, ReturnInspection


class ReturnInspectionSerializer(serializers.ModelSerializer):
    url = serializers.HyperlinkedIdentityField(view_name='return-inspection-detail')
    loan = serializers.SlugRelatedField(slug_field='number', queryset=Loan.objects.all(), label='대여 번호')
    photo = serializers.ImageField(label='반납 사진')
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    detection_counts = serializers.DictField(read_only=True)

    class Meta:
        model = ReturnInspection
        fields = (
            'id', 'url', 'loan', 'photo', 'status', 'status_display', 'created_at',
            'result_image', 'detections', 'detection_counts',
        )
        read_only_fields = ('id', 'status', 'created_at', 'result_image', 'detections')


class DetectionSerializer(serializers.Serializer):
    label = serializers.ChoiceField(choices=ReturnInspection.Equipment.values)
    confidence = serializers.FloatField(min_value=0, max_value=1)
    bbox = serializers.ListField(
        child=serializers.FloatField(min_value=0, max_value=1), min_length=4, max_length=4,
    )

    def validate_bbox(self, bbox):
        left, top, right, bottom = bbox
        if not (left < right and top < bottom):
            raise serializers.ValidationError('Expected [left, top, right, bottom] with positive area.')
        return bbox


class InspectionResultSerializer(serializers.Serializer):
    result_image = serializers.ImageField()
    detections = serializers.JSONField()

    def validate_detections(self, value):
        detections = DetectionSerializer(data=value, many=True)
        detections.is_valid(raise_exception=True)
        return detections.validated_data
