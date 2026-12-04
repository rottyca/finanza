from decimal import Decimal
from functools import wraps
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .email_utils import enviar_correo_verificacion, verificar_token
from .forms import (
    AccesoForm,
    AhorroForm,
    AporteForm,
    AsignacionPresupuestoForm,
    CategoriaForm,
    DeudaForm,
    MovimientoForm,
    PagoDeudaForm,
    PerfilForm,
    PresupuestoForm,
    RecurrenciaForm,
    ReenvioVerificacionForm,
    RegistroForm,
)
from .models import (
    Ahorro,
    Alerta,
    Categoria,
    Deuda,
    Movimiento,
    Ocurrencia,
    Presupuesto,
    Recurrencia,
    Usuario,
)
from .services import (
    asignar_presupuesto,
    cancelar_ocurrencia,
    completar_ocurrencia,
    crear_primera_ocurrencia,
    pagar_deuda,
    recalcular_alertas,
    resumen_financiero,
    total_gastado,
)


def administrador_requerido(view_func):
    @wraps(view_func)
    @login_required(login_url="login")
    def proteger(request, *args, **kwargs):
        if not request.user.is_staff:
            messages.error(request, "Tu cuenta no tiene permisos de administración.")
            return redirect("home")
        return view_func(request, *args, **kwargs)

    return proteger


class AccesoView(LoginView):
    template_name = "auth/login.html"
    form_class = AccesoForm
    redirect_authenticated_user = True


def registro(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = RegistroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        try:
            enviado = enviar_correo_verificacion(request, usuario)
        except (OSError, SMTPException):
            messages.error(
                request,
                "La cuenta se creó, pero no se pudo enviar el correo. Solicita un nuevo enlace de confirmación.",
            )
        else:
            if enviado:
                messages.success(request, "Cuenta creada. Revisa tu correo para confirmar la dirección.")
            else:
                messages.error(
                    request,
                    "La cuenta se creó, pero el servicio no confirmó el envío. Solicita un nuevo enlace de confirmación.",
                )
        return redirect("login")
    return render(request, "auth/registro.html", {"form": form, "page_title": "Crear cuenta"})


def reenviar_verificacion(request):
    form = ReenvioVerificacionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        correo = form.cleaned_data["email"].strip().lower()
        usuario = Usuario.objects.filter(email__iexact=correo, email_verificado=False).first()
        if usuario:
            try:
                enviado = enviar_correo_verificacion(request, usuario)
            except (OSError, SMTPException):
                messages.error(request, "No se pudo enviar el correo. Intenta de nuevo más tarde.")
                return redirect("reenviar_verificacion")
            if not enviado:
                messages.error(request, "El servicio de correo no confirmó el envío. Intenta de nuevo más tarde.")
                return redirect("reenviar_verificacion")
        messages.success(
            request,
            "Si existe una cuenta sin verificar con ese correo, recibirás un enlace de confirmación.",
        )
        return redirect("login")
    return render(request, "auth/reenviar_verificacion.html", {"form": form, "page_title": "Reenviar confirmación"})


def verificar_correo(request, usuario_id, token):
    usuario = get_object_or_404(Usuario, pk=usuario_id)
    try:
        valido = verificar_token(usuario, token)
    except signing.BadSignature:
        valido = False
    if not valido:
        messages.error(request, "El enlace de confirmación es inválido o venció. Solicita uno nuevo.")
        return redirect("reenviar_verificacion")
    if not usuario.email_verificado:
        usuario.email_verificado = True
        usuario.save(update_fields=["email_verificado"])
        messages.success(request, "Correo confirmado. Ya puedes iniciar sesión.")
    else:
        messages.info(request, "Este correo ya estaba confirmado. Inicia sesión.")
    return redirect("login")


def _suma(qs):
    return qs.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")


def _contexto_form(form, titulo, volver, accion="Guardar", **kwargs):
    return {"form": form, "page_title": titulo, "cancel_url": reverse(volver), "action_label": accion, **kwargs}



@login_required
def home(request):
    hoy = timezone.localdate()
    base = Movimiento.objects.filter(usuario=request.user)
    resumen = resumen_financiero(request.user, hoy)
    escala = max(resumen["ingresos_mes"], resumen["gastos_mes"], Decimal("1.00"))
    presupuestos = []
    for p in Presupuesto.objects.filter(usuario=request.user).select_related("categoria")[:4]:
        gastado = total_gastado(p)
        pct = min(100, int(gastado / p.monto_limite * 100)) if p.monto_limite else 0
        asignado = p.asignaciones.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")
        presupuestos.append({
            "item": p, "gastado": gastado, "porcentaje": pct,
            "asignado": asignado, "restante": max(p.monto_limite - gastado, Decimal("0.00")),
        })
    return render(request, "core/home.html", {
        "page_title": "Inicio", "section": "home",
        **resumen,
        "ingresos": resumen["ingresos_mes"], "gastos": resumen["gastos_mes"],
        "balance": resumen["balance_mes"],
        "ingresos_barra": int(resumen["ingresos_mes"] / escala * 100),
        "gastos_barra": int(resumen["gastos_mes"] / escala * 100),
        "movimientos": base.select_related("categoria")[:7],
        "presupuestos": presupuestos,
        "alertas": Alerta.objects.filter(usuario=request.user, leida=False)[:5],
    })


@login_required
def movimientos(request):
    qs = Movimiento.objects.filter(usuario=request.user).select_related("categoria")
    tipo = request.GET.get("tipo", "")
    if tipo in (Categoria.INGRESO, Categoria.GASTO):
        qs = qs.filter(tipo=tipo)
    ingresos_reales = qs.filter(
        tipo=Categoria.INGRESO,
        estado__in=(Movimiento.REALIZADO, Movimiento.RECIBIDO),
    )
    gastos_reales = qs.filter(
        tipo=Categoria.GASTO,
        estado__in=(Movimiento.REALIZADO, Movimiento.PAGADO),
    )
    return render(request, "core/movimientos.html", {
        "page_title": "Movimientos", "section": "movimientos", "movimientos": qs,
        "tipo_actual": tipo, "total_ingresos": _suma(ingresos_reales),
        "total_gastos": _suma(gastos_reales),
    })


@login_required
def movimiento_form(request, pk=None):
    objeto = get_object_or_404(Movimiento, pk=pk, usuario=request.user) if pk else None
    if objeto and (
        hasattr(objeto, "pago_deuda") or hasattr(objeto, "ocurrencia")
        or hasattr(objeto, "deuda_origen") or objeto.asignaciones_presupuesto.exists()
    ):
        messages.error(request, "Este movimiento está vinculado a un pago, deuda o presupuesto y no se puede editar aquí.")
        return redirect("movimientos")
    form = MovimientoForm(request.POST or None, instance=objeto, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            recalcular_alertas(request.user)
        messages.success(request, "Movimiento guardado correctamente.")
        return redirect("movimientos")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Editar movimiento" if objeto else "Nuevo movimiento", "movimientos",
        kind="movimiento", section="movimientos",
        categorias_disponibles=Categoria.objects.filter(usuario=request.user, activa=True),
    ))


@login_required
@require_POST
def movimiento_eliminar(request, pk):
    obj = get_object_or_404(Movimiento, pk=pk, usuario=request.user)
    if (
        hasattr(obj, "pago_deuda") or hasattr(obj, "ocurrencia")
        or hasattr(obj, "deuda_origen") or obj.asignaciones_presupuesto.exists()
    ):
        messages.error(request, "Este movimiento está vinculado a un pago, deuda o presupuesto y no puede eliminarse.")
        return redirect("movimientos")
    with transaction.atomic():
        try:
            obj.delete()
        except ProtectedError:
            messages.error(request, "El movimiento está vinculado a otros registros y no puede eliminarse.")
            return redirect("movimientos")
        recalcular_alertas(request.user)
    messages.success(request, "Movimiento eliminado.")
    return redirect("movimientos")


@login_required
def gastos_por_clasificacion(request, clasificacion):
    opciones = dict(Categoria.CLASIFICACIONES)
    if clasificacion not in opciones:
        raise Http404("Clasificación no encontrada")
    datos = Movimiento.objects.filter(
        usuario=request.user, tipo=Categoria.GASTO,
        categoria__clasificacion=clasificacion,
    ).select_related("categoria")
    return render(request, "core/gastos.html", {
        "page_title": f"Gastos {opciones[clasificacion].lower()}s",
        "section": clasificacion.lower(), "movimientos": datos,
        "total": _suma(datos), "clasificacion": opciones[clasificacion],
    })


@login_required
def categorias(request):
    return render(request, "core/categorias.html", {
        "page_title": "Mis categorías", "section": "categorias",
        "categorias": Categoria.objects.filter(usuario=request.user).select_related("categoria_padre"),
    })


@login_required
def categoria_form(request, pk=None):
    obj = get_object_or_404(Categoria, pk=pk, usuario=request.user) if pk else None
    form = CategoriaForm(request.POST or None, instance=obj, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoría guardada.")
        return redirect("categorias")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Editar categoría" if obj else "Nueva categoría", "categorias", section="categorias"
    ))


@login_required
@require_POST
def categoria_eliminar(request, pk):
    obj = get_object_or_404(Categoria, pk=pk, usuario=request.user)
    try:
        obj.delete()
        messages.success(request, "Categoría eliminada.")
    except ProtectedError:
        messages.error(request, "No puedes eliminar una categoría usada en movimientos o presupuestos. Puedes desactivarla.")
    return redirect("categorias")


@login_required
def presupuestos(request):
    resultado = []
    for p in Presupuesto.objects.filter(usuario=request.user).select_related("categoria"):
        gastado = total_gastado(p)
        porcentaje = (gastado / p.monto_limite * 100) if p.monto_limite else Decimal("0")
        asignado = p.asignaciones.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")
        resultado.append({
            "item": p, "gastado": gastado,
            "porcentaje": round(porcentaje), "barra": min(100, round(porcentaje)),
            "excedido": gastado > p.monto_limite,
            "asignado": asignado,
            "restante": max(p.monto_limite - gastado, Decimal("0.00")),
        })
    return render(request, "core/presupuestos.html", {
        "page_title": "Presupuestos", "section": "presupuestos", "presupuestos": resultado,
    })


@login_required
def presupuesto_form(request, pk=None):
    obj = get_object_or_404(Presupuesto, pk=pk, usuario=request.user) if pk else None
    form = PresupuestoForm(request.POST or None, instance=obj, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            recalcular_alertas(request.user)
        messages.success(request, "Presupuesto guardado.")
        return redirect("presupuestos")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Editar presupuesto" if obj else "Nuevo presupuesto", "presupuestos", section="presupuestos",
        help_note="El periodo describe la frecuencia; las fechas inicial y final determinan exactamente los gastos incluidos.",
    ))


@login_required
def presupuesto_asignar(request, pk):
    presupuesto = get_object_or_404(Presupuesto, pk=pk, usuario=request.user)
    form = AsignacionPresupuestoForm(
        request.POST or None, usuario=request.user, presupuesto=presupuesto
    )
    if request.method == "POST" and form.is_valid():
        try:
            asignar_presupuesto(
                presupuesto,
                form.cleaned_data["ingreso"],
                form.cleaned_data["importe"],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Importe reservado para el presupuesto.")
            return redirect("presupuestos")
    return render(request, "core/form_page.html", _contexto_form(
        form, f"Asignar fondos: {presupuesto}", "presupuestos",
        section="presupuestos",
        help_note="Solo puedes reservar ingresos recibidos y no asignados previamente. La reserva no se registra como gasto.",
    ))


@login_required
@require_POST
def presupuesto_eliminar(request, pk):
    get_object_or_404(Presupuesto, pk=pk, usuario=request.user).delete()
    messages.success(request, "Presupuesto eliminado.")
    return redirect("presupuestos")


@login_required
def ahorros(request):
    return render(request, "core/ahorros.html", {
        "page_title": "Ahorro", "section": "ahorro",
        "ahorros": Ahorro.objects.filter(usuario=request.user),
    })


@login_required
def ahorro_form(request, pk=None):
    obj = get_object_or_404(Ahorro, pk=pk, usuario=request.user) if pk else None
    form = AhorroForm(request.POST or None, instance=obj, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Meta de ahorro guardada.")
        return redirect("ahorros")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Editar meta" if obj else "Nueva meta de ahorro", "ahorros", section="ahorro"
    ))


@login_required
@require_POST
def ahorro_eliminar(request, pk):
    get_object_or_404(Ahorro, pk=pk, usuario=request.user).delete()
    messages.success(request, "Meta de ahorro eliminada.")
    return redirect("ahorros")


@login_required
def ahorro_aporte(request, pk):
    ahorro = get_object_or_404(Ahorro, pk=pk, usuario=request.user)
    form = AporteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            ahorro = Ahorro.objects.select_for_update().get(pk=ahorro.pk, usuario=request.user)
            nuevo = ahorro.monto_actual + form.cleaned_data["importe"]
            if nuevo > Decimal("99999999.99"):
                form.add_error("importe", "El total supera el importe máximo permitido.")
            else:
                ahorro.monto_actual = nuevo
                ahorro.save(update_fields=["monto_actual"])
                messages.success(request, "Aporte agregado.")
                return redirect("ahorros")
    return render(request, "core/form_page.html", _contexto_form(
        form, f"Agregar aporte: {ahorro.titulo}", "ahorros", action="Agregar aporte", section="ahorro"
    ))


@login_required
def perfil(request):
    form = PerfilForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        usuario = form.save(commit=False)
        if form.changed_data and "email" in form.changed_data:
            usuario.email_verificado = False
        usuario.save()
        if "email" in form.changed_data:
            try:
                enviado = enviar_correo_verificacion(request, usuario)
            except (OSError, SMTPException):
                logout(request)
                messages.error(request, "Perfil actualizado, pero no se pudo enviar la confirmación del correo.")
                return redirect("login")
            if not enviado:
                logout(request)
                messages.error(request, "Perfil actualizado, pero el servicio no confirmó el envío del correo.")
                return redirect("login")
            logout(request)
            messages.info(request, "Confirma tu nueva dirección de correo antes de volver a iniciar sesión.")
            return redirect("login")
        messages.success(request, "Perfil actualizado.")
        return redirect("perfil")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Mi perfil", "home", section="perfil"
    ))


@login_required
def cambiar_contrasena(request):
    form = PasswordChangeForm(user=request.user, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        update_session_auth_hash(request, usuario)
        messages.success(request, "Contraseña cambiada. Tu sesión sigue activa.")
        return redirect("perfil")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Cambiar contraseña", "perfil", section="contrasena"
    ))


@login_required
@require_POST
def alerta_leida(request, pk):
    alerta = get_object_or_404(Alerta, pk=pk, usuario=request.user)
    alerta.leida = True
    alerta.save(update_fields=["leida"])
    return redirect("home")


@login_required
def recurrencias(request):
    elementos = []
    for recurrencia in Recurrencia.objects.filter(usuario=request.user).select_related("categoria"):
        siguiente = recurrencia.ocurrencias.filter(estado=Ocurrencia.PENDIENTE).first()
        elementos.append({"item": recurrencia, "siguiente": siguiente})
    return render(request, "core/recurrencias.html", {
        "page_title": "Ingresos y gastos recurrentes",
        "section": "recurrencias",
        "recurrencias": elementos,
    })


@login_required
def reportes(request):
    """Reporte de los gastos que el usuario tiene de forma recurrente."""
    factores_mensuales = {
        Recurrencia.DIARIA: Decimal("30"),
        Recurrencia.SEMANAL: Decimal("52") / Decimal("12"),
        Recurrencia.QUINCENAL: Decimal("2"),
        Recurrencia.MENSUAL: Decimal("1"),
        Recurrencia.ANUAL: Decimal("1") / Decimal("12"),
        Recurrencia.UNA_VEZ: Decimal("0"),
    }
    factores_diarios = {
        Recurrencia.DIARIA: Decimal("1"),
        Recurrencia.SEMANAL: Decimal("1") / Decimal("7"),
        Recurrencia.QUINCENAL: Decimal("1") / Decimal("15"),
        Recurrencia.MENSUAL: Decimal("1") / Decimal("30"),
        Recurrencia.ANUAL: Decimal("1") / Decimal("365"),
        Recurrencia.UNA_VEZ: Decimal("0"),
    }
    hoy = timezone.localdate()
    filas = []
    total_mensual = Decimal("0.00")
    total_diario = Decimal("0.00")
    por_categoria = {}

    gastos = Recurrencia.objects.filter(
        usuario=request.user, tipo=Categoria.GASTO, activa=True
    ).select_related("categoria")
    for recurrencia in gastos:
        if recurrencia.fecha_fin and recurrencia.fecha_fin < hoy:
            continue
        mensual = (
            recurrencia.importe * factores_mensuales.get(recurrencia.periodicidad, Decimal("0"))
        ).quantize(Decimal("0.01"))
        diario = (
            recurrencia.importe * factores_diarios.get(recurrencia.periodicidad, Decimal("0"))
        ).quantize(Decimal("0.01"))
        total_mensual += mensual
        total_diario += diario
        filas.append({"item": recurrencia, "mensual": mensual, "diario": diario})
        nombre = recurrencia.categoria.nombre
        por_categoria[nombre] = por_categoria.get(nombre, Decimal("0.00")) + mensual

    categorias = sorted(
        ({"nombre": nombre, "total": total} for nombre, total in por_categoria.items()),
        key=lambda fila: fila["total"],
        reverse=True,
    )
    return render(request, "core/reportes.html", {
        "page_title": "Reporte de gastos recurrentes",
        "section": "reportes",
        "filas": filas,
        "total_mensual": total_mensual,
        "total_diario": total_diario,
        "categorias": categorias,
        "cantidad": len(filas),
    })


@login_required
def recurrencia_form(request):
    form = RecurrenciaForm(request.POST or None, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            recurrencia = form.save(commit=False)
            recurrencia.usuario = request.user
            recurrencia.save()
            crear_primera_ocurrencia(recurrencia)
        messages.success(request, "Periodicidad guardada; la ocurrencia está pendiente de confirmación.")
        return redirect("recurrencias")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Nueva programación", "recurrencias", section="recurrencias",
        kind="recurrencia",
        categorias_disponibles=Categoria.objects.filter(usuario=request.user, activa=True),
        help_note="Los ingresos previstos y gastos pendientes no cambian tu saldo hasta confirmar su recepción o pago.",
    ))


@login_required
@require_POST
def recurrencia_estado(request, pk):
    item = get_object_or_404(Recurrencia, pk=pk, usuario=request.user)
    item.activa = not item.activa
    item.save(update_fields=["activa"])
    messages.success(request, "Programación actualizada.")
    return redirect("recurrencias")


@login_required
@require_POST
def ocurrencia_completar(request, pk):
    try:
        ocurrencia = completar_ocurrencia(pk, request.user)
    except Ocurrencia.DoesNotExist:
        raise Http404("Ocurrencia no disponible.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("recurrencias")
    etiqueta = "Ingreso recibido" if ocurrencia.recurrencia.tipo == Categoria.INGRESO else "Gasto pagado"
    messages.success(request, f"{etiqueta}; movimiento registrado una sola vez.")
    return redirect("recurrencias")


@login_required
@require_POST
def ocurrencia_cancelar(request, pk):
    try:
        cancelar_ocurrencia(pk, request.user)
    except Ocurrencia.DoesNotExist:
        raise Http404("Ocurrencia no disponible.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("recurrencias")
    messages.success(request, "Ocurrencia cancelada.")
    return redirect("recurrencias")


@login_required
def deudas(request):
    elementos = Deuda.objects.filter(usuario=request.user).prefetch_related("pagos")
    return render(request, "core/deudas.html", {
        "page_title": "Deudas",
        "section": "deudas",
        "deudas": elementos,
    })


@login_required
def deuda_form(request):
    form = DeudaForm(request.POST or None, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            deuda = form.save(commit=False)
            deuda.usuario = request.user
            deuda.saldo_pendiente = form.cleaned_data["importe_original"]
            origen = form.cleaned_data.get("movimiento_origen")
            deuda.save()
            if origen:
                origen.estado = Movimiento.CANCELADO
                origen.save(update_fields=["estado"])
                recalcular_alertas(request.user)
        messages.success(request, "Deuda registrada. El gasto no se convierte en deuda automáticamente.")
        return redirect("deudas")
    return render(request, "core/form_page.html", _contexto_form(
        form, "Registrar deuda", "deudas", section="deudas",
        help_note="Registra una deuda solo cuando confirmes que el gasto fue financiado o quedó pendiente de pago.",
    ))


@login_required
def deuda_pago(request, pk):
    deuda = get_object_or_404(Deuda, pk=pk, usuario=request.user)
    form = PagoDeudaForm(request.POST or None, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            pagar_deuda(
                deuda.pk,
                request.user,
                form.cleaned_data["importe"],
                form.cleaned_data["categoria"],
                form.cleaned_data["fecha"],
                form.cleaned_data["clave_idempotencia"],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Pago registrado y saldo pendiente actualizado.")
            return redirect("deudas")
    return render(request, "core/form_page.html", _contexto_form(
        form, f"Registrar pago: {deuda.concepto}", "deudas", section="deudas",
        help_note=f"Saldo pendiente: ${deuda.saldo_pendiente:,.2f}. El pago también se registra como un único gasto.",
    ))


# Panel independiente; los usuarios autenticados sin rol administrativo vuelven a Inicio.
@administrador_requerido
def admin_dashboard(request):
    usuarios = Usuario.objects.filter(is_active=True).order_by("-date_joined")
    return render(request, "admin/dashboard.html", {
        "page_title": "Panel de administración", "section": "admin_inicio", "is_admin_panel": True,
        "usuarios_total": Usuario.objects.count(),
        "usuarios_activos": Usuario.objects.filter(is_active=True).count(),
        "usuarios_inactivos": Usuario.objects.filter(is_active=False).count(),
        "correos_verificados": Usuario.objects.filter(email_verificado=True).count(),
        "correos_pendientes": Usuario.objects.filter(email_verificado=False).count(),
        "movimientos_total": Movimiento.objects.count(),
        "categorias_total": Categoria.objects.count(),
        "usuarios": usuarios[:12],
    })


@administrador_requerido
def admin_usuarios(request):
    usuarios = Usuario.objects.all()
    consulta = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "")
    verificacion = request.GET.get("verificacion", "")
    if consulta:
        usuarios = usuarios.filter(
            Q(username__icontains=consulta) | Q(first_name__icontains=consulta)
            | Q(last_name__icontains=consulta) | Q(email__icontains=consulta)
        )
    if estado in ("activo", "inactivo"):
        usuarios = usuarios.filter(is_active=(estado == "activo"))
    if verificacion in ("verificado", "pendiente"):
        usuarios = usuarios.filter(email_verificado=(verificacion == "verificado"))
    usuarios = usuarios.order_by("-date_joined")
    return render(request, "admin/usuarios.html", {
        "page_title": "Usuarios registrados", "section": "admin_usuarios", "is_admin_panel": True,
        "usuarios": usuarios,
        "consulta": consulta,
        "estado_actual": estado,
        "verificacion_actual": verificacion,
    })


@administrador_requerido
def admin_usuario_detalle(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    return render(request, "admin/usuario_detalle.html", {
        "page_title": "Detalle de usuario", "section": "admin_usuarios", "is_admin_panel": True,
        "usuario_obj": usuario,
    })


@administrador_requerido
@require_POST
def admin_usuario_estado(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if usuario.pk == request.user.pk or usuario.is_superuser or usuario.is_staff:
        messages.error(request, "No está permitido cambiar el estado de cuentas administrativas desde este módulo.")
    else:
        usuario.is_active = not usuario.is_active
        usuario.save(update_fields=["is_active"])
        messages.success(request, "Estado del usuario actualizado.")
    return redirect("admin_usuarios")


@administrador_requerido
def admin_categorias(request):
    return render(request, "admin/categorias.html", {
        "page_title": "Categorías predeterminadas", "section": "admin_categorias", "is_admin_panel": True,
        "categorias": Categoria.objects.filter(usuario__isnull=True).select_related("categoria_padre"),
    })


@administrador_requerido
def admin_categoria_form(request, pk=None):
    obj = get_object_or_404(Categoria, pk=pk, usuario__isnull=True) if pk else None
    form = CategoriaForm(request.POST or None, instance=obj, usuario=None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoría predeterminada guardada. Se aplicará a las nuevas cuentas.")
        return redirect("admin_categorias")
    contexto = _contexto_form(
        form, "Editar categoría base" if obj else "Nueva categoría base", "admin_categorias",
        section="admin_categorias", is_admin_panel=True,
        help_note="Las modificaciones afectan a nuevas cuentas. Las categorías ya copiadas a cuentas existentes no se modifican.",
    )
    return render(request, "core/form_page.html", contexto)


@administrador_requerido
@require_POST
def admin_categoria_eliminar(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk, usuario__isnull=True)
    try:
        categoria.delete()
        messages.success(request, "Categoría predeterminada eliminada.")
    except ProtectedError:
        messages.error(request, "No puede eliminarse porque está en uso.")
    return redirect("admin_categorias")
