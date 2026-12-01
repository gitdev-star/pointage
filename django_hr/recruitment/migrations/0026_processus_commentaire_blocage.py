# Liste des processus : commentaire de blocage (texte, date, auteur).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0018_hrprofile_perm_employees_bank_write'),
        ('recruitment', '0025_candidat_cv'),
    ]

    operations = [
        migrations.AddField(
            model_name='processusrecrutement',
            name='commentaire_blocage',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='processusrecrutement',
            name='commentaire_blocage_date',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='processusrecrutement',
            name='commentaire_blocage_par',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='processus_recrutement_commentaires_blocage',
                to='accounts.hrprofile',
            ),
        ),
    ]
