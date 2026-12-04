
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import (
    Usuario,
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
)


class Command(BaseCommand):
    help = "Genera datos ficticios para Finanza"

    @transaction.atomic
    def handle(self, *args, **options):

        hoy = timezone.localdate()

        def crear(modelo, **datos):
            objeto = modelo(**datos)
            objeto.full_clean()
            objeto.save()
            return objeto

        def obtener_o_crear_categoria(usuario, nombre, tipo, clasificacion):
            categoria = Categoria.objects.filter(
                usuario=usuario,
                nombre=nombre,
                tipo=tipo,
            ).first()
            if categoria:
                return categoria
            return crear(
                Categoria,
                usuario=usuario,
                nombre=nombre,
                tipo=tipo,
                clasificacion=clasificacion,
            )

        nombres = [
            "Ana",
            "Carlos",
            "Sofia",
            "Daniel",
            "Valeria",
        ]

        for i, nombre in enumerate(nombres, start=1):

            username = f"finanza_demo_{i}"

            if Usuario.objects.filter(username=username).exists():
                self.stdout.write(
                    f"{username} ya existe. Se omite."
                )
                continue

            usuario = Usuario(
                username=username,
                first_name=nombre,
                last_name="Demostracion",
                email=f"{username}@example.com",
                email_verificado=True,
                saldo_inicial=Decimal("2500.00"),
                ultima_actividad=timezone.now(),
            )

            usuario.set_unusable_password()
            usuario.full_clean()
            usuario.save()

            # CATEGORIAS

            salario = obtener_o_crear_categoria(
                usuario,
                nombre="Salario",
                tipo=Categoria.INGRESO,
                clasificacion=Categoria.FIJO,
            )

            extra = obtener_o_crear_categoria(
                usuario,
                nombre="Ingresos adicionales",
                tipo=Categoria.INGRESO,
                clasificacion=Categoria.VARIABLE,
            )

            comida = obtener_o_crear_categoria(
                usuario,
                nombre="Alimentacion",
                tipo=Categoria.GASTO,
                clasificacion=Categoria.VARIABLE,
            )

            renta = obtener_o_crear_categoria(
                usuario,
                nombre="Renta",
                tipo=Categoria.GASTO,
                clasificacion=Categoria.FIJO,
            )

            transporte = obtener_o_crear_categoria(
                usuario,
                nombre="Transporte",
                tipo=Categoria.GASTO,
                clasificacion=Categoria.VARIABLE,
            )

            servicios = obtener_o_crear_categoria(
                usuario,
                nombre="Servicios",
                tipo=Categoria.GASTO,
                clasificacion=Categoria.FIJO,
            )

            prestamos = obtener_o_crear_categoria(
                usuario,
                nombre="Pago de prestamos",
                tipo=Categoria.GASTO,
                clasificacion=Categoria.VARIABLE,
            )

            # INGRESOS

            ingresos = []

            for j, monto in enumerate(
                ["8500.00", "1500.00", "900.00", "1200.00"]
            ):
                ingreso = crear(
                    Movimiento,
                    usuario=usuario,
                    categoria=salario if j == 0 else extra,
                    tipo=Categoria.INGRESO,
                    importe=Decimal(monto),
                    descripcion=f"Ingreso de prueba {j + 1}",
                    fecha=hoy,
                    fecha_pago=hoy,
                    estado=Movimiento.RECIBIDO,
                )

                ingresos.append(ingreso)

            # GASTOS

            gastos = [
                (comida, "850.00", "Compra de alimentos"),
                (renta, "2500.00", "Pago de renta"),
                (transporte, "450.00", "Transporte mensual"),
                (servicios, "350.00", "Pago de internet"),
                (comida, "400.00", "Supermercado"),
                (transporte, "250.00", "Gasolina"),
            ]

            for categoria, monto, descripcion in gastos:

                crear(
                    Movimiento,
                    usuario=usuario,
                    categoria=categoria,
                    tipo=Categoria.GASTO,
                    importe=Decimal(monto),
                    descripcion=descripcion,
                    fecha=hoy,
                    fecha_pago=hoy,
                    estado=Movimiento.PAGADO,
                )

            # PRESUPUESTOS Y ASIGNACIONES

            presupuestos = [
                (comida, "1500.00"),
                (transporte, "1000.00"),
            ]

            for categoria, limite in presupuestos:

                presupuesto = crear(
                    Presupuesto,
                    usuario=usuario,
                    categoria=categoria,
                    monto_limite=Decimal(limite),
                    periodo="MENSUAL",
                    fecha_inicio=hoy,
                    fecha_fin=hoy + timedelta(days=29),
                )

                crear(
                    AsignacionPresupuesto,
                    presupuesto=presupuesto,
                    ingreso=ingresos[0],
                    importe=Decimal(limite),
                )

                # ALERTAS

                crear(
                    Alerta,
                    usuario=usuario,
                    presupuesto=presupuesto,
                    mensaje=(
                        f"Has utilizado mas del 80% "
                        f"de tu presupuesto de {categoria.nombre}."
                        if categoria == comida
                        else "Recuerda revisar tu presupuesto de transporte."
                    ),
                    leida=False,
                )

            # RECURRENCIAS Y OCURRENCIAS

            recurrentes = [
                (renta, "2500.00", "Renta mensual"),
                (servicios, "350.00", "Internet mensual"),
            ]

            for categoria, monto, descripcion in recurrentes:

                recurrencia = crear(
                    Recurrencia,
                    usuario=usuario,
                    categoria=categoria,
                    tipo=Categoria.GASTO,
                    importe=Decimal(monto),
                    descripcion=descripcion,
                    periodicidad=Recurrencia.MENSUAL,
                    fecha_inicio=hoy + timedelta(days=7),
                    activa=True,
                )

                crear(
                    Ocurrencia,
                    recurrencia=recurrencia,
                    fecha_programada=hoy + timedelta(days=7),
                    importe=Decimal(monto),
                    estado=Ocurrencia.PENDIENTE,
                )

            # DEUDAS Y PAGOS

            datos_deudas = [
                ("Prestamo personal", "3000.00", 2),
                ("Compra a credito", "2000.00", 1),
            ]

            for concepto, monto, numero_pagos in datos_deudas:

                deuda = crear(
                    Deuda,
                    usuario=usuario,
                    concepto=concepto,
                    acreedor="Acreedor de demostracion",
                    importe_original=Decimal(monto),
                    saldo_pendiente=Decimal(monto),
                    fecha_registro=hoy,
                    fecha_vencimiento=hoy + timedelta(days=60),
                )

                for j in range(numero_pagos):

                    abono = Decimal("300.00")

                    movimiento = crear(
                        Movimiento,
                        usuario=usuario,
                        categoria=prestamos,
                        tipo=Categoria.GASTO,
                        importe=abono,
                        descripcion=f"Abono {j + 1}: {concepto}",
                        destinatario=deuda.acreedor,
                        fecha=hoy,
                        fecha_pago=hoy,
                        estado=Movimiento.PAGADO,
                    )

                    crear(
                        PagoDeuda,
                        deuda=deuda,
                        importe=abono,
                        fecha=hoy,
                        movimiento=movimiento,
                    )

                    deuda.saldo_pendiente -= abono
                    deuda.full_clean()
                    deuda.save(update_fields=["saldo_pendiente"])

            # AHORROS

            crear(
                Ahorro,
                usuario=usuario,
                titulo="Fondo de emergencia",
                monto_objetivo=Decimal("10000.00"),
                monto_actual=Decimal("1500.00"),
                porcentaje_sugerido=10,
                fecha_limite=hoy + timedelta(days=180),
            )

            crear(
                Ahorro,
                usuario=usuario,
                titulo="Compra de computadora",
                monto_objetivo=Decimal("15000.00"),
                monto_actual=Decimal("3500.00"),
                porcentaje_sugerido=15,
                fecha_limite=hoy + timedelta(days=365),
            )

            self.stdout.write(
                self.style.SUCCESS(
                    f"Datos creados para {nombre}"
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Carga de datos de demostracion finalizada."
            )
        )
