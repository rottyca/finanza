from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Ahorro,
    Alerta,
    AsignacionPresupuesto,
    Categoria,
    Deuda,
    Movimiento,
    Ocurrencia,
    PagoDeuda,
    Presupuesto,
    Recurrencia,
    Usuario,
)


class SuperuserAdminSite(admin.AdminSite):
    def has_permission(self, request):
        return super().has_permission(request) and request.user.is_superuser


technical_admin_site = SuperuserAdminSite(name="technical_admin")
technical_admin_site.site_header = "Finanza · Administración técnica"
technical_admin_site.register(Usuario, UserAdmin)
for model in (
    Categoria,
    Movimiento,
    Presupuesto,
    AsignacionPresupuesto,
    Recurrencia,
    Ocurrencia,
    Deuda,
    PagoDeuda,
    Ahorro,
    Alerta,
):
    technical_admin_site.register(model)
