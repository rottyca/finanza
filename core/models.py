from decimal import Decimal
import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Usuario(AbstractUser):
    """Usuario Django, preparado desde la primera migración del proyecto."""

    email_verificado = models.BooleanField(default=False)
    saldo_inicial = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    ultima_actividad = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"


class Categoria(models.Model):
    INGRESO = "INGRESO"
    GASTO = "GASTO"
    TIPOS = [(INGRESO, "Ingreso"), (GASTO, "Gasto")]
    FIJO = "FIJO"
    VARIABLE = "VARIABLE"
    IMPREVISTO = "IMPREVISTO"
    CLASIFICACIONES = [
        (FIJO, "Fijo"),
        (VARIABLE, "Variable"),
        (IMPREVISTO, "Imprevisto"),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        null=True, blank=True, related_name="categorias"
    )
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=7, choices=TIPOS)
    clasificacion = models.CharField(max_length=11, choices=CLASIFICACIONES)
    categoria_padre = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="subcategorias"
    )
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ["tipo", "nombre"]
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "nombre", "tipo"],
                condition=Q(usuario__isnull=False), name="categoria_nombre_usuario_tipo_unico"
            ),
            models.UniqueConstraint(
                fields=["nombre", "tipo"],
                condition=Q(usuario__isnull=True), name="categoria_global_nombre_tipo_unico"
            ),
        ]

    def __str__(self):
        return f"{self.nombre} · {self.get_tipo_display()}"

    def clean(self):
        super().clean()
        self.nombre = (self.nombre or "").strip()
        if not self.nombre:
            raise ValidationError({"nombre": "Escribe un nombre de categoría."})
        if self.categoria_padre_id:
            padre = self.categoria_padre
            if padre.usuario_id != self.usuario_id or padre.tipo != self.tipo:
                raise ValidationError({"categoria_padre": "La categoría padre debe ser del mismo usuario y tipo."})
            visitados = set()
            while padre is not None:
                if padre.pk == self.pk or padre.pk in visitados:
                    raise ValidationError({"categoria_padre": "No se permiten ciclos entre categorías."})
                visitados.add(padre.pk)
                padre = padre.categoria_padre


class Recurrencia(models.Model):
    UNA_VEZ = "UNA_VEZ"
    DIARIA = "DIARIA"
    SEMANAL = "SEMANAL"
    QUINCENAL = "QUINCENAL"
    MENSUAL = "MENSUAL"
    ANUAL = "ANUAL"
    PERIODICIDADES = [
        (UNA_VEZ, "Una vez"),
        (DIARIA, "Diaria"),
        (SEMANAL, "Semanal"),
        (QUINCENAL, "Quincenal"),
        (MENSUAL, "Mensual"),
        (ANUAL, "Anual"),
    ]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recurrencias")
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="recurrencias")
    tipo = models.CharField(max_length=7, choices=Categoria.TIPOS)
    importe = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    descripcion = models.CharField(max_length=220)
    destinatario = models.CharField(max_length=150, blank=True)
    periodicidad = models.CharField(max_length=10, choices=PERIODICIDADES)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ["fecha_inicio", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(tipo=Categoria.GASTO) | Q(destinatario=""),
                name="recurrencia_destinatario_solo_gastos",
            ),
        ]
        verbose_name = "recurrencia"
        verbose_name_plural = "recurrencias"

    def __str__(self):
        return f"{self.descripcion} · {self.get_periodicidad_display()}"

    def clean(self):
        super().clean()
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValidationError({"fecha_fin": "La fecha final debe ser igual o posterior a la inicial."})
        if self.categoria_id:
            if self.categoria.usuario_id != self.usuario_id:
                raise ValidationError({"categoria": "La categoría no pertenece al usuario."})
            if self.categoria.tipo != self.tipo:
                raise ValidationError({"categoria": "La categoría no coincide con el tipo de recurrencia."})
            if self.tipo == Categoria.GASTO and self.categoria.clasificacion != Categoria.FIJO:
                raise ValidationError({"categoria": "Una recurrencia de gasto debe usar una categoría fija."})
        if self.tipo == Categoria.INGRESO and self.destinatario:
            raise ValidationError({"destinatario": "El destinatario solo aplica a gastos."})


class Ocurrencia(models.Model):
    PENDIENTE = "PENDIENTE"
    REALIZADA = "REALIZADA"
    CANCELADA = "CANCELADA"
    ESTADOS = [
        (PENDIENTE, "Pendiente"),
        (REALIZADA, "Realizada"),
        (CANCELADA, "Cancelada"),
    ]

    recurrencia = models.ForeignKey(Recurrencia, on_delete=models.CASCADE, related_name="ocurrencias")
    fecha_programada = models.DateField()
    importe = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    fecha_pago = models.DateField(null=True, blank=True)
    movimiento = models.OneToOneField(
        "Movimiento", on_delete=models.PROTECT, null=True, blank=True, related_name="ocurrencia"
    )

    class Meta:
        ordering = ["fecha_programada", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["recurrencia", "fecha_programada"], name="ocurrencia_fecha_unica"
            )
        ]
        verbose_name = "ocurrencia"
        verbose_name_plural = "ocurrencias"

    @property
    def estado_actual(self):
        if self.estado == self.PENDIENTE and self.fecha_programada < timezone.localdate():
            return "VENCIDA"
        return self.estado


class Movimiento(models.Model):
    REALIZADO = "REALIZADO"
    RECIBIDO = "RECIBIDO"
    PREVISTO = "PREVISTO"
    PAGADO = "PAGADO"
    PENDIENTE = "PENDIENTE"
    VENCIDO = "VENCIDO"
    CANCELADO = "CANCELADO"
    ESTADOS = [
        (REALIZADO, "Realizado"),
        (RECIBIDO, "Recibido"),
        (PREVISTO, "Previsto"),
        (PAGADO, "Pagado"),
        (PENDIENTE, "Pendiente"),
        (VENCIDO, "Vencido"),
        (CANCELADO, "Cancelado"),
    ]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="movimientos")
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=7, choices=Categoria.TIPOS)
    importe = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )
    descripcion = models.CharField(max_length=220)
    destinatario = models.CharField(max_length=150, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=REALIZADO)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    fecha_pago = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(tipo=Categoria.GASTO) | Q(destinatario=""),
                name="destinatario_solo_para_gastos",
            ),
        ]
        verbose_name = "movimiento"
        verbose_name_plural = "movimientos"

    def __str__(self):
        return f"{self.descripcion} ({self.importe})"

    @property
    def estado_actual(self):
        if (
            self.estado == self.PENDIENTE
            and self.fecha_vencimiento
            and self.fecha_vencimiento < timezone.localdate()
        ):
            return self.VENCIDO
        return self.estado

    def clean(self):
        super().clean()
        if self.categoria_id:
            if self.usuario_id is not None and self.categoria.usuario_id != self.usuario_id:
                raise ValidationError({"categoria": "La categoría no pertenece al usuario."})
            if self.categoria.tipo != self.tipo:
                raise ValidationError({"categoria": "La categoría no coincide con el tipo de movimiento."})
        if self.tipo == Categoria.INGRESO and self.destinatario:
            raise ValidationError({"destinatario": "El destinatario solo aplica a gastos."})
        estados_ingreso = {self.REALIZADO, self.RECIBIDO, self.PREVISTO, self.CANCELADO}
        estados_gasto = {self.REALIZADO, self.PAGADO, self.PENDIENTE, self.VENCIDO, self.CANCELADO}
        permitidos = estados_ingreso if self.tipo == Categoria.INGRESO else estados_gasto
        if self.estado not in permitidos:
            raise ValidationError({"estado": "El estado no corresponde al tipo de movimiento."})
        if self.fecha_pago and self.estado not in {self.REALIZADO, self.RECIBIDO, self.PAGADO}:
            raise ValidationError({"fecha_pago": "Solo los movimientos realizados pueden tener fecha de pago."})


class Presupuesto(models.Model):
    PERIODOS = [
        ("UNA_VEZ", "Una vez"),
        ("DIARIA", "Diaria"),
        ("SEMANAL", "Semanal"),
        ("QUINCENAL", "Quincenal"),
        ("MENSUAL", "Mensual"),
        ("ANUAL", "Anual"),
    ]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="presupuestos")
    categoria = models.ForeignKey(
        Categoria, on_delete=models.PROTECT, null=True, blank=True, related_name="presupuestos"
    )
    monto_limite = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    periodo = models.CharField(max_length=10, choices=PERIODOS)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()

    class Meta:
        ordering = ["-fecha_inicio", "-pk"]
        verbose_name = "presupuesto"
        verbose_name_plural = "presupuestos"

    def __str__(self):
        return f"{self.get_periodo_display()} · {self.fecha_inicio} a {self.fecha_fin}"

    def clean(self):
        super().clean()
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValidationError({"fecha_fin": "La fecha final debe ser igual o posterior a la inicial."})
        if self.pk:
            asignado = self.asignaciones.aggregate(total=models.Sum("importe"))["total"] or Decimal("0.00")
            if self.monto_limite and self.monto_limite < asignado:
                raise ValidationError({"monto_limite": "El límite no puede ser menor que el importe ya asignado."})
        if self.categoria_id:
            if self.usuario_id is not None and self.categoria.usuario_id != self.usuario_id:
                raise ValidationError({"categoria": "La categoría no pertenece al usuario."})
            if self.categoria.tipo != Categoria.GASTO:
                raise ValidationError({"categoria": "El presupuesto solamente puede aplicarse a gastos."})


class AsignacionPresupuesto(models.Model):
    presupuesto = models.ForeignKey(Presupuesto, on_delete=models.CASCADE, related_name="asignaciones")
    ingreso = models.ForeignKey(Movimiento, on_delete=models.PROTECT, related_name="asignaciones_presupuesto")
    importe = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    fecha_asignacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["presupuesto", "ingreso"], name="asignacion_ingreso_presupuesto_unica"
            ),
            models.CheckConstraint(condition=Q(importe__gt=0), name="asignacion_importe_positivo"),
        ]
        verbose_name = "asignación de presupuesto"
        verbose_name_plural = "asignaciones de presupuesto"

    def clean(self):
        super().clean()
        if not self.presupuesto_id or not self.ingreso_id:
            return
        if self.presupuesto.usuario_id != self.ingreso.usuario_id:
            raise ValidationError({"ingreso": "El ingreso y presupuesto deben pertenecer al mismo usuario."})
        if self.ingreso.tipo != Categoria.INGRESO or self.ingreso.estado not in {
            Movimiento.REALIZADO, Movimiento.RECIBIDO,
        }:
            raise ValidationError({"ingreso": "Solo se pueden asignar ingresos efectivamente recibidos."})
        otras_asignaciones = AsignacionPresupuesto.objects.filter(ingreso=self.ingreso).exclude(pk=self.pk)
        total_asignado = otras_asignaciones.aggregate(total=models.Sum("importe"))["total"] or Decimal("0.00")
        if total_asignado + self.importe > self.ingreso.importe:
            raise ValidationError({"importe": "La asignación supera el saldo no asignado de este ingreso."})
        otras_del_presupuesto = AsignacionPresupuesto.objects.filter(presupuesto=self.presupuesto).exclude(pk=self.pk)
        total_presupuesto = otras_del_presupuesto.aggregate(total=models.Sum("importe"))["total"] or Decimal("0.00")
        if total_presupuesto + self.importe > self.presupuesto.monto_limite:
            raise ValidationError({"importe": "La asignación supera el límite del presupuesto."})


class Deuda(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="deudas")
    concepto = models.CharField(max_length=180)
    acreedor = models.CharField(max_length=180)
    importe_original = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    saldo_pendiente = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))]
    )
    fecha_registro = models.DateField(default=timezone.localdate)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    movimiento_origen = models.OneToOneField(
        Movimiento, on_delete=models.PROTECT, null=True, blank=True, related_name="deuda_origen"
    )

    class Meta:
        ordering = ["fecha_vencimiento", "-fecha_registro", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    importe_original__gt=0,
                    saldo_pendiente__gte=0,
                    saldo_pendiente__lte=models.F("importe_original"),
                ),
                name="deuda_saldo_valido",
            ),
        ]
        verbose_name = "deuda"
        verbose_name_plural = "deudas"

    @property
    def estado(self):
        if self.saldo_pendiente <= 0:
            return "PAGADA"
        if self.fecha_vencimiento and self.fecha_vencimiento < timezone.localdate():
            return "VENCIDA"
        if self.saldo_pendiente < self.importe_original:
            return "PARCIALMENTE PAGADA"
        return "PENDIENTE"


class PagoDeuda(models.Model):
    deuda = models.ForeignKey(Deuda, on_delete=models.CASCADE, related_name="pagos")
    importe = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    fecha = models.DateField(default=timezone.localdate)
    movimiento = models.OneToOneField(
        Movimiento, on_delete=models.PROTECT, related_name="pago_deuda"
    )
    clave_idempotencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ["fecha", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(importe__gt=0), name="pago_deuda_importe_positivo"),
        ]
        verbose_name = "pago de deuda"
        verbose_name_plural = "pagos de deuda"


class Ahorro(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ahorros")
    titulo = models.CharField(max_length=120)
    monto_objetivo = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    monto_actual = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))]
    )
    porcentaje_sugerido = models.IntegerField(default=10, validators=[MinValueValidator(0), MaxValueValidator(100)])
    fecha_limite = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]
        verbose_name = "ahorro"
        verbose_name_plural = "ahorros"

    def __str__(self):
        return self.titulo

    @property
    def porcentaje(self):
        if not self.monto_objetivo:
            return 0
        return min(100, round(self.monto_actual / self.monto_objetivo * 100))


class Alerta(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alertas")
    presupuesto = models.ForeignKey(
        Presupuesto, on_delete=models.CASCADE, null=True, blank=True, related_name="alertas"
    )
    mensaje = models.CharField(max_length=250)
    leida = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["leida", "-fecha_creacion"]
        verbose_name = "alerta"
        verbose_name_plural = "alertas"
        constraints = [
            models.UniqueConstraint(
                fields=["presupuesto"], condition=Q(presupuesto__isnull=False),
                name="alerta_unica_por_presupuesto"
            )
        ]

    def __str__(self):
        return self.mensaje

    def clean(self):
        super().clean()
        if self.presupuesto_id and self.usuario_id is not None and self.presupuesto.usuario_id != self.usuario_id:
            raise ValidationError({"presupuesto": "El presupuesto debe pertenecer al usuario."})
