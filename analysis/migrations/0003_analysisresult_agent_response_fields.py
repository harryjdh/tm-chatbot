from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("analysis", "0002_analysisresult_llm_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="analysisresult",
            name="agent_raw",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="analysisresult",
            name="agent_parsed",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="analysisresult",
            name="agent_response_keys",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
