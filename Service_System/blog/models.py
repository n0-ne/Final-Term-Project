from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Post(models.Model):
    author = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
    )
    title = models.CharField(max_length=200)
    text = models.TextField()
    created_date = models.DateTimeField(
        default=timezone.now,
    )
    published_date = models.DateTimeField(
        blank=True,
        null=True,
    )
    image = models.ImageField(
        upload_to='images/%Y/%m/%d/',
        default='images/default_error.png',
    )

    acknowledged = models.BooleanField(
        default=False,
    )
    acknowledged_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='acknowledged_posts',
    )
    acknowledged_at = models.DateTimeField(
        blank=True,
        null=True,
    )

    def publish(self):
        self.published_date = timezone.now()
        self.save()

    def acknowledge(self, user):
        if self.acknowledged:
            return False

        self.acknowledged = True
        self.acknowledged_by = user
        self.acknowledged_at = timezone.now()
        self.save(
            update_fields=[
                'acknowledged',
                'acknowledged_by',
                'acknowledged_at',
            ]
        )

        return True

    def __str__(self):
        return self.title


class Loan(models.Model):
    number = models.PositiveIntegerField(unique=True)
    borrower = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
    )

    def __str__(self):
        return str(self.number)


class ReturnInspection(models.Model):
    class Operation(models.TextChoices):
        CHECKOUT = 'checkout', '대여'
        RETURN = 'return', '반납'

    class Status(models.TextChoices):
        PENDING = 'pending', '검수 대기'
        PROCESSING = 'processing', '분석 중'
        ANALYZED = 'analyzed', '분석 완료'

    class Equipment(models.TextChoices):
        LAPTOP = 'laptop', '노트북'
        KEYBOARD = 'keyboard', '키보드'
        MOUSE = 'mouse', '마우스'

    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, related_name='inspections')
    operation = models.CharField(max_length=8, choices=Operation.choices, default=Operation.RETURN)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    photo = models.ImageField(upload_to='returns/%Y/%m/%d/')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='claimed_return_inspections',
    )
    web_analysis_started_at = models.DateTimeField(null=True, blank=True, editable=False)
    result_image = models.ImageField(upload_to='returns/results/%Y/%m/%d/', blank=True)
    detections = models.JSONField(default=list, blank=True)
    laptop_candidates = models.JSONField(default=list, blank=True)
    manual_quantities = models.JSONField(default=dict, blank=True)
    vr_tags = models.JSONField(default=list, blank=True)
    review_note = models.TextField('검수 메모', blank=True)

    @property
    def detection_counts(self):
        counts = dict.fromkeys(self.Equipment.values, 0)
        for detection in self.detections:
            counts[detection['label']] += 1
        return counts

    @property
    def operation_confirmation(self):
        related = 'checkout_confirmation' if self.operation == self.Operation.CHECKOUT else 'return_confirmation'
        return getattr(self.loan, related, None)

    def __str__(self):
        return f'{self.loan.number} / {self.pk}'


class LoanItem(models.Model):
    VR_HEADSET = 'vr_headset'
    EQUIPMENT_CHOICES = [*ReturnInspection.Equipment.choices, (VR_HEADSET, 'VR 헤드셋')]

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name='items')
    equipment = models.CharField('예정 품목', max_length=16, choices=EQUIPMENT_CHOICES)
    quantity = models.PositiveIntegerField('예정 수량', validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = '예정 품목'
        verbose_name_plural = '예정 품목'
        constraints = [
            models.UniqueConstraint(fields=['loan', 'equipment'], name='unique_loan_equipment'),
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name='positive_loan_item_quantity'),
        ]


class ReturnConfirmation(models.Model):
    loan = models.OneToOneField(Loan, on_delete=models.PROTECT, related_name='return_confirmation')
    inspection = models.ForeignKey(ReturnInspection, on_delete=models.PROTECT)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    expected_quantities = models.JSONField()


class CheckoutConfirmation(models.Model):
    loan = models.OneToOneField(Loan, on_delete=models.PROTECT, related_name='checkout_confirmation')
    inspection = models.ForeignKey(ReturnInspection, on_delete=models.PROTECT)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    confirmed_at = models.DateTimeField(auto_now_add=True)
    quantities = models.JSONField()


class Inventory(models.Model):
    available = models.JSONField()
