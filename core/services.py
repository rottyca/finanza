"""Operaciones financieras y recurrencias del dominio."""
import calendar
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    Alerta,
    AsignacionPresupuesto,
    Categoria,
    Deuda,
    Movimiento,
    Ocurrencia,
    PagoDeuda,
    Presupuesto,
    Recurrencia,
)

ZERO = Decimal("0.00")
ESTADOS_INGRESO_REAL = (Movimiento.REALIZADO, Movimiento.RECIBIDO)
ESTADOS_GASTO_REAL = (Movimiento.REALIZADO, Movimiento.PAGADO)


def _sum(qs, field="importe"):
    return qs.aggregate(total=Sum(field))["total"] or ZERO


def total_gastado(presupuesto):
    qs = Movimiento.objects.filter(
        usuario=presupuesto.usuario,
        tipo=Categoria.GASTO,
        estado__in=ESTADOS_GASTO_REAL,
        fecha__gte=presupuesto.fecha_inicio,
        fecha__lte=presupuesto.fecha_fin,
    )
    if presupuesto.categoria_id:
        qs = qs.filter(categoria_id=presupuesto.categoria_id)
    return _sum(qs)


def recalcular_alertas(usuario):
    for presupuesto in Presupuesto.objects.filter(usuario=usuario).select_related("categoria"):
        gasto = total_gastado(presupuesto)
        proporcion = gasto / presupuesto.monto_limite if presupuesto.monto_limite else ZERO
        if proporcion < Decimal("0.8"):
            Alerta.objects.filter(usuario=usuario, presupuesto=presupuesto).delete()
            continue
        alcance = "excedido" if proporcion > 1 else ("alcanzado" if proporcion == 1 else "cerca del límite")
        etiqueta = presupuesto.categoria.nombre if presupuesto.categoria else "todos los gastos"
        mensaje = f"Presupuesto {alcance} ({etiqueta}): ${gasto:,.2f} de ${presupuesto.monto_limite:,.2f}."
        alerta, creada = Alerta.objects.get_or_create(
            usuario=usuario, presupuesto=presupuesto,
            defaults={"mensaje": mensaje, "leida": False},
        )
        if not creada and alerta.mensaje != mensaje:
            alerta.mensaje = mensaje
            alerta.leida = False
            alerta.save(update_fields=["mensaje", "leida"])


def resumen_financiero(usuario, hoy=None):
    hoy = hoy or timezone.localdate()
    movimientos = Movimiento.objects.filter(usuario=usuario)
    ingresos_recibidos = movimientos.filter(
        tipo=Categoria.INGRESO, estado__in=ESTADOS_INGRESO_REAL
    )
    gastos_pagados = movimientos.filter(
        tipo=Categoria.GASTO, estado__in=ESTADOS_GASTO_REAL
    )
    saldo_real = usuario.saldo_inicial + _sum(ingresos_recibidos) - _sum(gastos_pagados)
    ingresos_mes = ingresos_recibidos.filter(fecha__year=hoy.year, fecha__month=hoy.month)
    gastos_mes = gastos_pagados.filter(fecha__year=hoy.year, fecha__month=hoy.month)
    gastos_pendientes = movimientos.filter(
        tipo=Categoria.GASTO, estado=Movimiento.PENDIENTE
    )
    ingresos_previstos = movimientos.filter(
        tipo=Categoria.INGRESO, estado=Movimiento.PREVISTO
    )
    ocurrencias_pendientes = Ocurrencia.objects.filter(
        recurrencia__usuario=usuario, estado=Ocurrencia.PENDIENTE
    )
    gastos_programados = _sum(
        ocurrencias_pendientes.filter(recurrencia__tipo=Categoria.GASTO)
    )
    ingresos_programados = _sum(
        ocurrencias_pendientes.filter(recurrencia__tipo=Categoria.INGRESO)
    )
    presupuestos = Presupuesto.objects.filter(usuario=usuario)
    reservado = ZERO
    for presupuesto in presupuestos:
        asignado = _sum(presupuesto.asignaciones.all())
        reservado += max(asignado - total_gastado(presupuesto), ZERO)
    deudas = Deuda.objects.filter(usuario=usuario)
    return {
        "saldo_real": saldo_real,
        "saldo_disponible": saldo_real - reservado,
        "reservado": reservado,
        "comprometido": _sum(gastos_pendientes) + gastos_programados + reservado,
        "deuda_pendiente": _sum(deudas, "saldo_pendiente"),
        "ingresos_recibidos": _sum(ingresos_recibidos),
        "gastos_pagados": _sum(gastos_pagados),
        "ingresos_mes": _sum(ingresos_mes),
        "gastos_mes": _sum(gastos_mes),
        "ingresos_previstos": _sum(ingresos_previstos) + ingresos_programados,
        "gastos_pendientes": _sum(gastos_pendientes) + gastos_programados,
        "balance_mes": _sum(ingresos_mes) - _sum(gastos_mes),
    }


def asignar_presupuesto(presupuesto, ingreso, importe):
    with transaction.atomic():
        Presupuesto.objects.select_for_update().get(pk=presupuesto.pk)
        Movimiento.objects.select_for_update().get(pk=ingreso.pk)
        disponible = resumen_financiero(presupuesto.usuario)["saldo_disponible"]
        if importe > disponible:
            raise ValidationError("No hay saldo disponible suficiente después de las reservas actuales.")
        asignacion = AsignacionPresupuesto(
            presupuesto=presupuesto, ingreso=ingreso, importe=importe
        )
        asignacion.full_clean()
        try:
            asignacion.save()
        except IntegrityError as exc:
            raise ValidationError("Este ingreso ya tiene una asignación para ese presupuesto.") from exc
        return asignacion


def fecha_siguiente(fecha, periodicidad):
    if periodicidad == Recurrencia.UNA_VEZ:
        return None
    if periodicidad == Recurrencia.DIARIA:
        from datetime import timedelta
        return fecha + timedelta(days=1)
    if periodicidad == Recurrencia.SEMANAL:
        from datetime import timedelta
        return fecha + timedelta(days=7)
    if periodicidad == Recurrencia.QUINCENAL:
        from datetime import timedelta
        return fecha + timedelta(days=14)
    years = fecha.year + (1 if periodicidad == Recurrencia.ANUAL else 0)
    months = fecha.month + (1 if periodicidad == Recurrencia.MENSUAL else 0)
    if months == 13:
        years += 1
        months = 1
    day = min(fecha.day, calendar.monthrange(years, months)[1])
    return fecha.replace(year=years, month=months, day=day)


def crear_primera_ocurrencia(recurrencia):
    return Ocurrencia.objects.get_or_create(
        recurrencia=recurrencia,
        fecha_programada=recurrencia.fecha_inicio,
        defaults={"importe": recurrencia.importe},
    )[0]


def _crear_siguiente_ocurrencia(ocurrencia):
    recurrencia = ocurrencia.recurrencia
    if not recurrencia.activa:
        return
    siguiente = fecha_siguiente(ocurrencia.fecha_programada, recurrencia.periodicidad)
    if siguiente is None or (recurrencia.fecha_fin and siguiente > recurrencia.fecha_fin):
        recurrencia.activa = False
        recurrencia.save(update_fields=["activa"])
        return
    Ocurrencia.objects.get_or_create(
        recurrencia=recurrencia,
        fecha_programada=siguiente,
        defaults={"importe": recurrencia.importe},
    )


def completar_ocurrencia(ocurrencia_id, usuario):
    with transaction.atomic():
        ocurrencia = Ocurrencia.objects.select_for_update().select_related(
            "recurrencia", "recurrencia__categoria"
        ).get(pk=ocurrencia_id, recurrencia__usuario=usuario)
        if ocurrencia.estado != Ocurrencia.PENDIENTE:
            raise ValidationError("Esta ocurrencia ya fue procesada.")
        recurrencia = ocurrencia.recurrencia
        hoy = timezone.localdate()
        estado_movimiento = (
            Movimiento.RECIBIDO if recurrencia.tipo == Categoria.INGRESO else Movimiento.PAGADO
        )
        movimiento = Movimiento.objects.create(
            usuario=usuario,
            categoria=recurrencia.categoria,
            tipo=recurrencia.tipo,
            importe=ocurrencia.importe,
            descripcion=recurrencia.descripcion,
            destinatario=recurrencia.destinatario,
            fecha=hoy,
            estado=estado_movimiento,
            fecha_pago=hoy,
        )
        ocurrencia.estado = Ocurrencia.REALIZADA
        ocurrencia.fecha_pago = hoy
        ocurrencia.movimiento = movimiento
        ocurrencia.save(update_fields=["estado", "fecha_pago", "movimiento"])
        _crear_siguiente_ocurrencia(ocurrencia)
        recalcular_alertas(usuario)
        return ocurrencia


def cancelar_ocurrencia(ocurrencia_id, usuario):
    with transaction.atomic():
        ocurrencia = Ocurrencia.objects.select_for_update().select_related("recurrencia").get(
            pk=ocurrencia_id, recurrencia__usuario=usuario
        )
        if ocurrencia.estado != Ocurrencia.PENDIENTE:
            raise ValidationError("Solo se pueden cancelar ocurrencias pendientes.")
        ocurrencia.estado = Ocurrencia.CANCELADA
        ocurrencia.save(update_fields=["estado"])
        _crear_siguiente_ocurrencia(ocurrencia)
        return ocurrencia


def pagar_deuda(deuda_id, usuario, importe, categoria, fecha, clave_idempotencia):
    existente = PagoDeuda.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        if existente.deuda.usuario_id != usuario.pk:
            raise ValidationError("La clave de operación ya fue utilizada.")
        return existente
    with transaction.atomic():
        deuda = Deuda.objects.select_for_update().get(pk=deuda_id, usuario=usuario)
        existente = PagoDeuda.objects.filter(clave_idempotencia=clave_idempotencia).first()
        if existente:
            if existente.deuda.usuario_id != usuario.pk:
                raise ValidationError("La clave de operación ya fue utilizada.")
            return existente
        if importe > deuda.saldo_pendiente:
            raise ValidationError({"importe": "El pago supera el saldo pendiente de la deuda."})
        if categoria.usuario_id != usuario.pk or categoria.tipo != Categoria.GASTO:
            raise ValidationError({"categoria": "Selecciona una categoría de gasto propia."})
        movimiento = Movimiento.objects.create(
            usuario=usuario,
            categoria=categoria,
            tipo=Categoria.GASTO,
            importe=importe,
            descripcion=f"Pago de deuda: {deuda.concepto}",
            fecha=fecha,
            estado=Movimiento.PAGADO,
            fecha_pago=fecha,
        )
        pago = PagoDeuda.objects.create(
            deuda=deuda,
            importe=importe,
            fecha=fecha,
            movimiento=movimiento,
            clave_idempotencia=clave_idempotencia,
        )
        deuda.saldo_pendiente -= importe
        deuda.save(update_fields=["saldo_pendiente"])
        recalcular_alertas(usuario)
        return pago
