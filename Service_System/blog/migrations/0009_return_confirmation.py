import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('blog', '0008_returninspection_review_note'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ReturnConfirmation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('confirmed_at', models.DateTimeField(auto_now_add=True)),
                ('expected_quantities', models.JSONField()),
                ('confirmed_by', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL,
                )),
                ('inspection', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='blog.returninspection')),
                ('loan', models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT, related_name='return_confirmation', to='blog.loan',
                )),
            ],
        ),
        migrations.CreateModel(
            name='LoanItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('equipment', models.CharField(
                    choices=[('laptop', '노트북'), ('keyboard', '키보드'), ('mouse', '마우스'), ('vr_headset', 'VR 헤드셋')],
                    max_length=16, verbose_name='예정 품목',
                )),
                ('quantity', models.PositiveIntegerField(
                    validators=[django.core.validators.MinValueValidator(1)], verbose_name='예정 수량',
                )),
                ('loan', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='items', to='blog.loan',
                )),
            ],
            options={
                'verbose_name': '예정 품목',
                'verbose_name_plural': '예정 품목',
                'constraints': [
                    models.UniqueConstraint(fields=('loan', 'equipment'), name='unique_loan_equipment'),
                    models.CheckConstraint(condition=models.Q(quantity__gte=1), name='positive_loan_item_quantity'),
                ],
            },
        ),
    ]
