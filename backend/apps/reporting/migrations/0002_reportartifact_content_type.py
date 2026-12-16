"""Store what a report artefact's bytes actually are.

``_render_pdf`` degrades to storing HTML under the ``pdf`` format when no
browser is available, and computed the content type to say so — but there was
nowhere to put it, so the download endpoint served markup as
``application/pdf``. Existing rows are left blank and readers fall back to the
format's usual type, which is what they did before this column existed.
"""

from __future__ import annotations

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("reporting", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="reportartifact",
            name="content_type",
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
