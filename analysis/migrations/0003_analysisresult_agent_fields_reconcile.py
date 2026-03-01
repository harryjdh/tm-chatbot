from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("analysis", "0002_analysisresult_llm_fields"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    ALTER TABLE analysis_analysisresult
                    ADD COLUMN IF NOT EXISTS agent_raw text;
                    ALTER TABLE analysis_analysisresult
                    ALTER COLUMN agent_raw SET DEFAULT '';
                    UPDATE analysis_analysisresult
                    SET agent_raw = ''
                    WHERE agent_raw IS NULL;
                    ALTER TABLE analysis_analysisresult
                    ALTER COLUMN agent_raw SET NOT NULL;

                    ALTER TABLE analysis_analysisresult
                    ADD COLUMN IF NOT EXISTS agent_parsed jsonb;

                    ALTER TABLE analysis_analysisresult
                    ADD COLUMN IF NOT EXISTS agent_response_keys jsonb;
                    """,
                    reverse_sql="""
                    ALTER TABLE analysis_analysisresult DROP COLUMN IF EXISTS agent_response_keys;
                    ALTER TABLE analysis_analysisresult DROP COLUMN IF EXISTS agent_parsed;
                    ALTER TABLE analysis_analysisresult DROP COLUMN IF EXISTS agent_raw;
                    """,
                )
            ],
            state_operations=[
                migrations.AddField(
                    model_name="analysisresult",
                    name="agent_raw",
                    field=models.TextField(blank=True, default=""),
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
            ],
        ),
    ]
