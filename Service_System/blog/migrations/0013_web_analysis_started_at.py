from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('blog', '0012_inspection_manual_quantities')]

    operations = [
        migrations.AddField(
            model_name='returninspection',
            name='web_analysis_started_at',
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
    ]
