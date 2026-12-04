from datetime import date, timedelta
from decimal import Decimal
import uuid

from django.core import signing
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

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
from .services import (
    asignar_presupuesto,
    completar_ocurrencia,
    fecha_siguiente,
    pagar_deuda,
    resumen_financiero,
    total_gastado,
)


class FinanzaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_categorias", verbosity=0)
        cls.ana = Usuario.objects.create_user(username="ana", email="ana@example.com", password="ClaveSegura123!")
        cls.luis = Usuario.objects.create_user(username="luis", email="luis@example.com", password="ClaveSegura123!")
        cls.admin = Usuario.objects.create_superuser(username="admin_prueba", email="adm@example.com", password="ClaveSegura123!")
        cls.cat_ana = Categoria.objects.get(usuario=cls.ana, nombre="Alimentación", tipo=Categoria.GASTO)
        cls.cat_luis = Categoria.objects.get(usuario=cls.luis, nombre="Alimentación", tipo=Categoria.GASTO)

    def test_categorias_iniciales_privadas(self):
        self.assertNotEqual(self.cat_ana.pk, self.cat_luis.pk)
        self.assertEqual(Categoria.objects.filter(usuario=self.ana).count(), 10)

    def test_registro_clona_categorias(self):
        mail.outbox.clear()
        respuesta = self.client.post(reverse("registro"), {
            "username": "nueva", "first_name": "María", "email": "nueva@example.com",
            "password1": "ClaveSegura123!", "password2": "ClaveSegura123!",
        })
        self.assertRedirects(respuesta, reverse("login"))
        nueva = Usuario.objects.get(username="nueva")
        self.assertEqual(Categoria.objects.filter(usuario=nueva).count(), 10)
        self.assertFalse(nueva.email_verificado)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("correo/verificar/", mail.outbox[0].body)

    def test_verificacion_y_bloqueo_hasta_confirmar(self):
        usuario = Usuario.objects.create_user(
            username="sinconfirmar", email="pendiente@example.com",
            password="ClaveSegura123!", email_verificado=False,
        )
        respuesta = self.client.post(reverse("login"), {
            "username": usuario.username, "password": "ClaveSegura123!",
        })
        self.assertEqual(respuesta.status_code, 200)
        usuario.refresh_from_db()
        self.assertIsNone(usuario.last_login)
        token = signing.dumps(
            {"usuario": usuario.pk, "correo": usuario.email},
            salt="core.email-verification",
        )
        respuesta = self.client.get(reverse(
            "verificar_correo", args=[usuario.pk, token]
        ))
        self.assertRedirects(respuesta, reverse("login"))
        usuario.refresh_from_db()
        self.assertTrue(usuario.email_verificado)
        respuesta = self.client.post(reverse("login"), {
            "username": usuario.username, "password": "ClaveSegura123!",
        })
        self.assertRedirects(respuesta, reverse("home"))

    @override_settings(EMAIL_VERIFICATION_MAX_AGE_SECONDS=-1)
    def test_token_verificacion_vencido_no_confirma_cuenta(self):
        usuario = Usuario.objects.create_user(
            username="tokenvencido", email="vencido@example.com",
            password="ClaveSegura123!", email_verificado=False,
        )
        token = signing.dumps(
            {"usuario": usuario.pk, "correo": usuario.email},
            salt="core.email-verification",
        )
        respuesta = self.client.get(reverse(
            "verificar_correo", args=[usuario.pk, token]
        ))
        self.assertRedirects(respuesta, reverse("reenviar_verificacion"))
        usuario.refresh_from_db()
        self.assertFalse(usuario.email_verificado)

    def test_token_verificacion_invalido_y_reenvio_no_revela_cuenta(self):
        usuario = Usuario.objects.create_user(
            username="caducable", email="pendiente2@example.com",
            password="ClaveSegura123!", email_verificado=False,
        )
        respuesta = self.client.get(reverse(
            "verificar_correo", args=[usuario.pk, "token-invalido"]
        ))
        self.assertRedirects(respuesta, reverse("reenviar_verificacion"))
        usuario.refresh_from_db()
        self.assertFalse(usuario.email_verificado)
        self.client.logout()
        respuesta = self.client.post(reverse("reenviar_verificacion"), {"email": "no-existe@example.com"})
        self.assertRedirects(respuesta, reverse("login"), fetch_redirect_response=False)
        respuesta = self.client.get(reverse("login"))
        self.assertContains(respuesta, "Si existe una cuenta sin verificar")

    def test_aislamiento_edicion_movimiento(self):
        mov = Movimiento.objects.create(
            usuario=self.luis, categoria=self.cat_luis, tipo=Categoria.GASTO,
            importe=Decimal("40.00"), descripcion="Café", fecha=date(2026, 11, 12),
        )
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("movimiento_editar", args=[mov.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("movimiento_eliminar", args=[mov.pk])).status_code, 404)
        self.assertTrue(Movimiento.objects.filter(pk=mov.pk).exists())

    def test_movimiento_rechaza_categoria_de_otro_usuario(self):
        self.client.force_login(self.ana)
        respuesta = self.client.post(reverse("movimiento_nuevo"), {
            "tipo": Categoria.GASTO, "categoria": self.cat_luis.pk,
            "importe": "15.50", "descripcion": "Prueba", "fecha": "2026-11-12",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Movimiento.objects.filter(usuario=self.ana).count(), 0)

    def test_movimiento_rechaza_categoria_de_tipo_incorrecto(self):
        self.client.force_login(self.ana)
        respuesta = self.client.post(reverse("movimiento_nuevo"), {
            "tipo": Categoria.INGRESO, "categoria": self.cat_ana.pk,
            "importe": "15.50", "descripcion": "Prueba", "fecha": "2026-11-12",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Movimiento.objects.filter(usuario=self.ana).exists())

    def test_movimiento_gasto_guarda_y_muestra_destinatario(self):
        self.client.force_login(self.ana)
        formulario = self.client.get(reverse("movimiento_nuevo"))
        self.assertContains(formulario, "Persona a quien se realizará el pago")
        self.assertEqual(formulario.context["form"].initial["tipo"], Categoria.GASTO)
        respuesta = self.client.post(reverse("movimiento_nuevo"), {
            "tipo": Categoria.GASTO, "categoria": self.cat_ana.pk,
            "importe": "250.00", "descripcion": "Pago de servicio",
            "destinatario": "Proveedor Uno", "fecha": "2026-12-03",
            "estado": Movimiento.PAGADO,
        })
        self.assertRedirects(respuesta, reverse("movimientos"))
        movimiento = Movimiento.objects.get(usuario=self.ana, descripcion="Pago de servicio")
        self.assertEqual(movimiento.destinatario, "Proveedor Uno")
        listado = self.client.get(reverse("movimientos"))
        self.assertContains(listado, "Para: Proveedor Uno")
        respuesta = self.client.post(reverse("movimiento_editar", args=[movimiento.pk]), {
            "tipo": Categoria.GASTO, "categoria": self.cat_ana.pk,
            "importe": "250.00", "descripcion": "Pago de servicio",
            "destinatario": "Proveedor Dos", "fecha": "2026-12-03",
            "estado": Movimiento.PAGADO,
        })
        self.assertRedirects(respuesta, reverse("movimientos"))
        movimiento.refresh_from_db()
        self.assertEqual(movimiento.destinatario, "Proveedor Dos")

    def test_movimiento_ingreso_no_acepta_destinatario(self):
        ingreso_categoria = Categoria.objects.filter(
            usuario=self.ana, tipo=Categoria.INGRESO
        ).first()
        self.client.force_login(self.ana)
        respuesta = self.client.post(reverse("movimiento_nuevo"), {
            "tipo": Categoria.INGRESO, "categoria": ingreso_categoria.pk,
            "importe": "150.00", "descripcion": "Ingreso",
            "destinatario": "No corresponde", "fecha": "2026-12-03",
            "estado": Movimiento.RECIBIDO,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Movimiento.objects.filter(usuario=self.ana).exists())

    def test_presupuesto_alerta_al_80_porciento(self):
        p = Presupuesto.objects.create(
            usuario=self.ana, categoria=self.cat_ana, monto_limite=Decimal("100.00"),
            periodo="MENSUAL", fecha_inicio=date(2026, 11, 1), fecha_fin=date(2026, 11, 30),
        )
        self.client.force_login(self.ana)
        respuesta = self.client.post(reverse("movimiento_nuevo"), {
            "tipo": Categoria.GASTO, "categoria": self.cat_ana.pk,
            "importe": "80.00", "descripcion": "Super", "fecha": "2026-11-12",
        })
        self.assertRedirects(respuesta, reverse("movimientos"))
        self.assertTrue(Alerta.objects.filter(usuario=self.ana, presupuesto=p, leida=False).exists())

    def test_admin_restringido(self):
        self.client.force_login(self.ana)
        respuesta = self.client.get(reverse("admin_dashboard"))
        self.assertRedirects(respuesta, reverse("home"))
        respuesta = self.client.get(reverse("admin_dashboard"), follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.redirect_chain, [(reverse("home"), 302)])
        self.assertContains(respuesta, "Tu cuenta no tiene permisos de administración.")
        self.client.logout()
        respuesta = self.client.get(reverse("admin_dashboard"))
        self.assertRedirects(respuesta, f"{reverse('login')}?next={reverse('admin_dashboard')}")
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Resumen global")

    def test_staff_solo_puede_abrir_el_panel_admin_personalizado(self):
        operador = Usuario.objects.create_user(
            username="operador", email="operador@example.com",
            password="ClaveSegura123!", is_staff=True,
        )
        self.client.force_login(operador)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 200)
        respuesta = self.client.get("/django-admin/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("login", respuesta.url)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/django-admin/").status_code, 200)

    def test_admin_detalle_no_expone_datos_financieros(self):
        Movimiento.objects.create(
            usuario=self.ana, categoria=self.cat_ana, tipo=Categoria.GASTO,
            importe=Decimal("983.47"), descripcion="Compra confidencial",
        )
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("admin_usuario_detalle", args=[self.ana.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "Compra confidencial")
        self.assertNotContains(respuesta, "983.47")
        self.assertContains(respuesta, "Última utilización del sistema")

    def test_admin_busca_y_filtra_usuarios(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("admin_usuarios"), {"q": "ana", "estado": "activo"})
        self.assertContains(respuesta, "ana")
        self.assertNotContains(respuesta, "luis")

    def test_cierre_de_sesion_protege_rutas_privadas(self):
        self.client.force_login(self.ana)
        respuesta = self.client.post(reverse("logout"))
        self.assertRedirects(respuesta, reverse("login"))
        respuesta = self.client.get(reverse("home"))
        self.assertRedirects(respuesta, f"{reverse('login')}?next=/")

    def test_admin_no_puede_desactivar_superusuario(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("admin_usuario_estado", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_inactivo_no_puede_entrar(self):
        self.luis.is_active = False
        self.luis.save(update_fields=["is_active"])
        acceso = self.client.login(username="luis", password="ClaveSegura123!")
        self.assertFalse(acceso)

    def test_copia_no_se_borra_al_eliminar_global(self):
        global_cat = Categoria.objects.get(usuario=None, nombre="Alimentación")
        global_cat.delete()
        self.assertTrue(Categoria.objects.filter(pk=self.cat_ana.pk).exists())

    def test_ahorro_aporte(self):
        meta = Ahorro.objects.create(
            usuario=self.ana, titulo="Computadora", monto_objetivo=Decimal("1000.00"),
            monto_actual=Decimal("100.00"), porcentaje_sugerido=10,
        )
        self.client.force_login(self.ana)
        self.client.post(reverse("ahorro_aporte", args=[meta.pk]), {"importe": "100.00"})
        meta.refresh_from_db()
        self.assertEqual(meta.monto_actual, Decimal("200.00"))

    def test_saldo_real_separa_recibido_previsto_pagado_y_pendiente(self):
        self.ana.saldo_inicial = Decimal("100.00")
        self.ana.save(update_fields=["saldo_inicial"])
        ingreso = Categoria.objects.filter(usuario=self.ana, tipo=Categoria.INGRESO).first()
        Movimiento.objects.create(
            usuario=self.ana, categoria=ingreso, tipo=Categoria.INGRESO,
            importe=Decimal("500.00"), descripcion="Ingreso recibido",
            estado=Movimiento.RECIBIDO,
        )
        Movimiento.objects.create(
            usuario=self.ana, categoria=ingreso, tipo=Categoria.INGRESO,
            importe=Decimal("200.00"), descripcion="Ingreso previsto",
            estado=Movimiento.PREVISTO,
        )
        Movimiento.objects.create(
            usuario=self.ana, categoria=self.cat_ana, tipo=Categoria.GASTO,
            importe=Decimal("80.00"), descripcion="Gasto pagado",
            estado=Movimiento.PAGADO,
        )
        Movimiento.objects.create(
            usuario=self.ana, categoria=self.cat_ana, tipo=Categoria.GASTO,
            importe=Decimal("40.00"), descripcion="Gasto pendiente",
            estado=Movimiento.PENDIENTE,
        )
        resumen = resumen_financiero(self.ana)
        self.assertEqual(resumen["saldo_real"], Decimal("520.00"))
        self.assertEqual(resumen["ingresos_previstos"], Decimal("200.00"))
        self.assertEqual(resumen["gastos_pendientes"], Decimal("40.00"))

    def test_movimiento_edicion_y_eliminacion_actualizan_balance_y_alerta(self):
        presupuesto = Presupuesto.objects.create(
            usuario=self.ana, categoria=self.cat_ana, monto_limite=Decimal("100.00"),
            periodo="MENSUAL", fecha_inicio=date(2026, 11, 1), fecha_fin=date(2026, 11, 30),
        )
        self.client.force_login(self.ana)
        data = {
            "tipo": Categoria.GASTO, "categoria": self.cat_ana.pk,
            "importe": "85.00", "descripcion": "Gasto por estados",
            "fecha": "2026-11-12", "estado": Movimiento.PENDIENTE,
        }
        respuesta = self.client.post(reverse("movimiento_nuevo"), data)
        self.assertRedirects(respuesta, reverse("movimientos"))
        movimiento = Movimiento.objects.get(descripcion="Gasto por estados")
        self.assertEqual(resumen_financiero(self.ana)["saldo_real"], Decimal("0.00"))
        self.assertEqual(total_gastado(presupuesto), Decimal("0.00"))
        data["estado"] = Movimiento.PAGADO
        self.client.post(reverse("movimiento_editar", args=[movimiento.pk]), data)
        movimiento.refresh_from_db()
        self.assertEqual(resumen_financiero(self.ana)["saldo_real"], Decimal("-85.00"))
        self.assertTrue(Alerta.objects.filter(presupuesto=presupuesto, leida=False).exists())
        self.client.post(reverse("movimiento_eliminar", args=[movimiento.pk]))
        self.assertEqual(resumen_financiero(self.ana)["saldo_real"], Decimal("0.00"))
        self.assertFalse(Alerta.objects.filter(presupuesto=presupuesto).exists())

    def test_asignacion_presupuesto_limita_doble_asignacion_de_ingreso(self):
        ingreso_categoria = Categoria.objects.filter(usuario=self.ana, tipo=Categoria.INGRESO).first()
        ingreso = Movimiento.objects.create(
            usuario=self.ana, categoria=ingreso_categoria, tipo=Categoria.INGRESO,
            importe=Decimal("100.00"), descripcion="Ingreso para asignar",
            estado=Movimiento.RECIBIDO,
        )
        presupuesto1 = Presupuesto.objects.create(
            usuario=self.ana, categoria=self.cat_ana, monto_limite=Decimal("80.00"),
            periodo="MENSUAL", fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
        )
        presupuesto2 = Presupuesto.objects.create(
            usuario=self.ana, categoria=None, monto_limite=Decimal("80.00"),
            periodo="MENSUAL", fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
        )
        asignar_presupuesto(presupuesto1, ingreso, Decimal("60.00"))
        with self.assertRaises(ValidationError):
            asignar_presupuesto(presupuesto2, ingreso, Decimal("50.00"))
        self.assertEqual(AsignacionPresupuesto.objects.count(), 1)
        presupuesto1.monto_limite = Decimal("50.00")
        with self.assertRaises(ValidationError):
            presupuesto1.full_clean()
        self.client.force_login(self.ana)
        self.client.post(reverse("movimiento_eliminar", args=[ingreso.pk]))
        self.assertTrue(Movimiento.objects.filter(pk=ingreso.pk).exists())

    def test_periodicidad_y_ocurrencia_sin_duplicar_movimiento(self):
        self.assertEqual(fecha_siguiente(date(2026, 1, 31), Recurrencia.MENSUAL), date(2026, 2, 28))
        self.assertEqual(fecha_siguiente(date(2026, 2, 28), Recurrencia.ANUAL), date(2027, 2, 28))
        recurrencia = Recurrencia.objects.create(
            usuario=self.ana, categoria=self.cat_ana, tipo=Categoria.GASTO,
            importe=Decimal("30.00"), descripcion="Renta recurrente",
            destinatario="Arrendador",
            periodicidad=Recurrencia.MENSUAL, fecha_inicio=date(2026, 11, 1),
        )
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("recurrencias")).status_code, 200)
        formulario = self.client.get(reverse("recurrencia_nueva"))
        self.assertEqual(formulario.status_code, 200)
        self.assertContains(formulario, "Persona a quien se realizará el pago")
        ocurrencia = Ocurrencia.objects.create(
            recurrencia=recurrencia, fecha_programada=date(2026, 11, 1),
            importe=Decimal("30.00"),
        )
        completada = completar_ocurrencia(ocurrencia.pk, self.ana)
        self.assertEqual(completada.estado, Ocurrencia.REALIZADA)
        with self.assertRaises(ValidationError):
            completar_ocurrencia(ocurrencia.pk, self.ana)
        self.assertEqual(Movimiento.objects.filter(usuario=self.ana, descripcion="Renta recurrente").count(), 1)
        self.assertEqual(
            Movimiento.objects.get(usuario=self.ana, descripcion="Renta recurrente").destinatario,
            "Arrendador",
        )
        self.assertEqual(resumen_financiero(self.ana)["gastos_pagados"], Decimal("30.00"))
        self.assertEqual(Ocurrencia.objects.filter(recurrencia=recurrencia).count(), 2)

    def test_recurrencia_acepta_categoria_variable_y_reporte_mensual(self):
        self.client.force_login(self.ana)
        formulario = self.client.get(reverse("recurrencia_nueva"))
        # Alimentación es una categoría variable y debe aparecer en el selector.
        self.assertContains(formulario, self.cat_ana.nombre)
        respuesta = self.client.post(reverse("recurrencia_nueva"), {
            "tipo": Categoria.GASTO,
            "categoria": self.cat_ana.pk,
            "importe": "200.00",
            "descripcion": "Comida diaria",
            "periodicidad": Recurrencia.DIARIA,
            "fecha_inicio": "2026-12-04",
        })
        self.assertRedirects(respuesta, reverse("recurrencias"))
        reporte = self.client.get(reverse("reportes"))
        self.assertEqual(reporte.status_code, 200)
        self.assertContains(reporte, "Comida diaria")
        self.assertContains(reporte, "6000.00")

    def test_deuda_pago_parcial_idempotente_y_vencimiento(self):
        deuda = Deuda.objects.create(
            usuario=self.ana, concepto="Compra financiada", acreedor="Comercio",
            importe_original=Decimal("100.00"), saldo_pendiente=Decimal("100.00"),
            fecha_registro=date(2026, 1, 1), fecha_vencimiento=date.today() - timedelta(days=1),
        )
        self.assertEqual(deuda.estado, "VENCIDA")
        self.client.force_login(self.luis)
        self.assertEqual(self.client.get(reverse("deuda_pago", args=[deuda.pk])).status_code, 404)
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse("deudas")), "Compra financiada")
        self.assertEqual(self.client.get(reverse("deuda_nueva")).status_code, 200)
        clave = uuid.uuid4()
        pago = pagar_deuda(
            deuda.pk, self.ana, Decimal("25.00"), self.cat_ana,
            date.today(), clave,
        )
        pago_repetido = pagar_deuda(
            deuda.pk, self.ana, Decimal("25.00"), self.cat_ana,
            date.today(), clave,
        )
        deuda.refresh_from_db()
        self.assertEqual(pago.pk, pago_repetido.pk)
        self.assertEqual(deuda.saldo_pendiente, Decimal("75.00"))
        self.assertEqual(PagoDeuda.objects.filter(deuda=deuda).count(), 1)
        self.assertEqual(Movimiento.objects.filter(usuario=self.ana, descripcion="Pago de deuda: Compra financiada").count(), 1)
        self.assertEqual(resumen_financiero(self.ana)["gastos_pagados"], Decimal("25.00"))

    def test_middleware_registra_actividad_sin_cambiar_fecha_de_ultimo_login(self):
        self.client.force_login(self.ana)
        self.ana.refresh_from_db()
        ultimo_login = self.ana.last_login
        respuesta = self.client.get(reverse("home"))
        self.assertEqual(respuesta.status_code, 200)
        self.ana.refresh_from_db()
        self.assertIsNotNone(self.ana.ultima_actividad)
        self.assertEqual(self.ana.last_login, ultimo_login)
