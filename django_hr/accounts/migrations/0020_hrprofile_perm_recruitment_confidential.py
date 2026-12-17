from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0019_hrprofile_perm_presence_physique'),
    ]

    operations = [
        migrations.AddField(
            model_name='hrprofile',
            name='perm_recruitment_confidential',
            field=models.BooleanField(default=False),
        ),
    ]
