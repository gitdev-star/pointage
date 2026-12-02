# Compte rendu cadre : décision et soumission séparées pour chaque
# partie (RH, Manager). Champs ajoutés, aucune donnée modifiée.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0018_hrprofile_perm_employees_bank_write'),
        ('recruitment', '0026_processus_commentaire_blocage'),
    ]

    operations = [
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='decision_rh',
            field=models.CharField(
                blank=True,
                choices=[('RETENU', 'Retenu'), ('NON_RETENU', 'Non retenu')],
                default='',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='partie_rh_soumise',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='date_soumission_rh',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='soumis_par_rh',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='comptes_rendus_cadres_parties_rh',
                to='accounts.hrprofile',
            ),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='decision_manager',
            field=models.CharField(
                blank=True,
                choices=[('RETENU', 'Retenu'), ('NON_RETENU', 'Non retenu')],
                default='',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='partie_manager_soumise',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='date_soumission_manager',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='compterenduentretiencadre',
            name='soumis_par_manager',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='comptes_rendus_cadres_parties_manager',
                to='accounts.hrprofile',
            ),
        ),
    ]
