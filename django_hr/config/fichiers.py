"""Pièces jointes confidentielles : contrôle, rangement et lecture.

Ces fichiers sont sous MEDIA_ROOT/prive/ : nginx refuse /media/prive/, ils ne
s'ouvrent donc que par une vue qui vérifie les droits (reponse_fichier).
"""
import os
import uuid

from django.http import FileResponse, Http404
from rest_framework import serializers

TAILLE_MAX = 10 * 1024 * 1024
TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
SIGNATURES = {".pdf": b"%PDF", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG"}


def extension(nom):
    return os.path.splitext(nom or "")[1].lower()


def valider_piece_jointe(fichier):
    ext = extension(fichier.name)
    if ext not in TYPES:
        raise serializers.ValidationError("Formats autorisés : PDF, JPG ou PNG.")
    if fichier.size > TAILLE_MAX:
        raise serializers.ValidationError("Le fichier ne doit pas dépasser 10 Mo.")
    debut = fichier.read(1024)
    fichier.seek(0)
    # Certains scanners ajoutent quelques octets avant « %PDF »
    valide = SIGNATURES[ext] in debut if ext == ".pdf" else debut.startswith(SIGNATURES[ext])
    if not valide:
        raise serializers.ValidationError("Le fichier est illisible ou n'est pas un vrai PDF, JPG ou PNG.")
    return fichier


def nom_prive(dossier, nom):
    return f"prive/{dossier}/{uuid.uuid4().hex}{extension(nom)}"


def reponse_fichier(champ, nom):
    """Ouvre le fichier dans le navigateur ; « nom » est donné sans extension."""
    ext = extension(champ.name)
    try:
        contenu = champ.open("rb")
    except FileNotFoundError:
        raise Http404("Fichier introuvable.")
    reponse = FileResponse(contenu, filename=f"{nom}{ext}", content_type=TYPES.get(ext, "application/octet-stream"))
    reponse["Cache-Control"] = "private, no-store"
    reponse["X-Content-Type-Options"] = "nosniff"
    return reponse
