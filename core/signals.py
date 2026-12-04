"""Copia de categorías predeterminadas al crear una cuenta por cualquier vía."""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Categoria, Usuario


@receiver(post_save, sender=Usuario)
def crear_categorias_iniciales(sender, instance, created, **kwargs):
    if not created:
        return
    with transaction.atomic():
        globales = list(Categoria.objects.filter(usuario__isnull=True).order_by("pk"))
        equivalencias = {}
        for categoria in globales:
            copia = Categoria.objects.create(
                usuario=instance, nombre=categoria.nombre, tipo=categoria.tipo,
                clasificacion=categoria.clasificacion, activa=categoria.activa,
            )
            equivalencias[categoria.pk] = copia
        for categoria in globales:
            if categoria.categoria_padre_id in equivalencias:
                copia = equivalencias[categoria.pk]
                copia.categoria_padre = equivalencias[categoria.categoria_padre_id]
                copia.save(update_fields=["categoria_padre"])
