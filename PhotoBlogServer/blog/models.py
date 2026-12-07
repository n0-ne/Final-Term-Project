from django.conf import settings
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

    def __str__(self):
        return str(self.number)


class ReturnInspection(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '검수 대기'
        PROCESSING = 'processing', '분석 중'
        ANALYZED = 'analyzed', '분석 완료'

    class Equipment(models.TextChoices):
        LAPTOP = 'laptop', '노트북'
        KEYBOARD = 'keyboard', '키보드'
        MOUSE = 'mouse', '마우스'

    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, related_name='inspections')
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    photo = models.ImageField(upload_to='returns/%Y/%m/%d/')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='claimed_return_inspections',
    )
    result_image = models.ImageField(upload_to='returns/results/%Y/%m/%d/', blank=True)
    detections = models.JSONField(default=list, blank=True)
    review_note = models.TextField('검수 메모', blank=True)

    @property
    def detection_counts(self):
        counts = dict.fromkeys(self.Equipment.values, 0)
        for detection in self.detections:
            counts[detection['label']] += 1
        return counts

    def __str__(self):
        return f'{self.loan.number} / {self.pk}'
