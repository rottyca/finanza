from decimal import Decimal
import uuid

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    Ahorro,
    AsignacionPresupuesto,
    Categoria,
    Deuda,
    Movimiento,
    Presupuesto,
    Recurrencia,
    Usuario,
)


class RegistroForm(UserCreationForm):
    email = forms.EmailField(label="Correo electrónico", required=True)
    first_name = forms.CharField(label="Nombre", max_length=150)

    class Meta(UserCreationForm.Meta):
        model = Usuario
        fields = ("username", "first_name", "email", "password1", "password2")
        labels = {"username": "Nombre de usuario"}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise ValidationError("Ya hay una cuenta registrada con este correo.")
        return email

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.email_verificado = False
        if commit:
            usuario.save()
            self.save_m2m()
        return usuario


class AccesoForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.email_verificado and not user.is_staff:
            raise ValidationError(
                "Debes verificar tu correo antes de iniciar sesión. Puedes solicitar otro enlace de confirmación.",
                code="email_unverified",
            )


class ReenvioVerificacionForm(forms.Form):
    email = forms.EmailField(label="Correo electrónico")


class PerfilForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "email", "saldo_inicial")
        labels = {
            "first_name": "Nombre", "last_name": "Apellidos",
            "email": "Correo electrónico", "saldo_inicial": "Saldo inicial ($)",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Este correo ya está en uso.")
        return email


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ("nombre", "tipo", "clasificacion", "categoria_padre", "activa")
        labels = {"categoria_padre": "Categoría padre (opcional)"}

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        self.fields["categoria_padre"].queryset = Categoria.objects.filter(usuario=usuario).exclude(pk=self.instance.pk)
        self.fields["categoria_padre"].required = False

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        if not nombre:
            raise ValidationError("El nombre no puede estar vacío.")
        return nombre

    def clean(self):
        data = super().clean()
        nombre, tipo = data.get("nombre"), data.get("tipo")
        if nombre and tipo:
            duplicados = Categoria.objects.filter(
                usuario=self.instance.usuario, nombre__iexact=nombre, tipo=tipo
            ).exclude(pk=self.instance.pk)
            if duplicados.exists():
                self.add_error("nombre", "Ya existe una categoría con este nombre y tipo.")
        if self.instance.pk and tipo and tipo != self.instance.tipo:
            if self.instance.movimientos.exists() or self.instance.presupuestos.exists() or self.instance.subcategorias.exists():
                self.add_error("tipo", "No cambies el tipo de una categoría que tenga registros, presupuestos o subcategorías.")
        return data


class MovimientoForm(forms.ModelForm):
    class Meta:
        model = Movimiento
        fields = (
            "tipo", "categoria", "importe", "descripcion", "destinatario", "fecha",
            "estado", "fecha_vencimiento", "fecha_pago",
        )
        labels = {
            "descripcion": "Descripción", "importe": "Importe ($)",
            "destinatario": "Persona a quien se realizará el pago (opcional)",
            "fecha": "Fecha de registro", "estado": "Estado",
            "fecha_vencimiento": "Fecha de vencimiento",
            "fecha_pago": "Fecha de pago o recepción",
        }
        widgets = {
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_pago": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        self.fields["categoria"].queryset = Categoria.objects.filter(usuario=usuario, activa=True)
        for campo in ("fecha", "fecha_vencimiento", "fecha_pago"):
            self.fields[campo].input_formats = ["%Y-%m-%d"]
        tipo = self.data.get("tipo") or getattr(self.instance, "tipo", Categoria.GASTO)
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault("tipo", Categoria.GASTO)
        if tipo == Categoria.INGRESO:
            estados = (Movimiento.REALIZADO, Movimiento.RECIBIDO, Movimiento.PREVISTO, Movimiento.CANCELADO)
            self.initial.setdefault("estado", Movimiento.RECIBIDO)
        else:
            estados = (Movimiento.REALIZADO, Movimiento.PAGADO, Movimiento.PENDIENTE, Movimiento.CANCELADO)
            self.initial.setdefault("estado", Movimiento.PAGADO)
        self.fields["estado"].choices = [
            (valor, etiqueta) for valor, etiqueta in Movimiento.ESTADOS if valor in estados
        ]
        self.fields["estado"].required = False

    def clean(self):
        cleaned = super().clean()
        categoria, tipo = cleaned.get("categoria"), cleaned.get("tipo")
        if categoria and tipo and categoria.tipo != tipo:
            self.add_error("categoria", "Selecciona una categoría del mismo tipo de movimiento.")
        if tipo == Categoria.INGRESO and cleaned.get("destinatario"):
            self.add_error("destinatario", "El destinatario solo aplica a gastos.")
        estado = cleaned.get("estado")
        if tipo and not estado:
            estado = Movimiento.RECIBIDO if tipo == Categoria.INGRESO else Movimiento.PAGADO
            cleaned["estado"] = estado
        if tipo == Categoria.INGRESO and estado in (Movimiento.PAGADO, Movimiento.PENDIENTE):
            self.add_error("estado", "Selecciona un estado válido para un ingreso.")
        if tipo == Categoria.GASTO and estado in (Movimiento.RECIBIDO, Movimiento.PREVISTO):
            self.add_error("estado", "Selecciona un estado válido para un gasto.")
        if estado in (Movimiento.REALIZADO, Movimiento.RECIBIDO, Movimiento.PAGADO) and not cleaned.get("fecha_pago"):
            cleaned["fecha_pago"] = timezone.localdate()
        return cleaned


class PresupuestoForm(forms.ModelForm):
    class Meta:
        model = Presupuesto
        fields = ("categoria", "monto_limite", "periodo", "fecha_inicio", "fecha_fin")
        labels = {
            "categoria": "Categoría (vacío para todos los gastos)",
            "monto_limite": "Monto límite ($)",
            "fecha_inicio": "Fecha inicial", "fecha_fin": "Fecha final",
        }
        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        self.fields["categoria"].queryset = Categoria.objects.filter(usuario=usuario, tipo=Categoria.GASTO, activa=True)
        self.fields["categoria"].required = False
        for campo in ("fecha_inicio", "fecha_fin"):
            self.fields[campo].input_formats = ["%Y-%m-%d"]


class AhorroForm(forms.ModelForm):
    class Meta:
        model = Ahorro
        fields = ("titulo", "monto_objetivo", "monto_actual", "porcentaje_sugerido", "fecha_limite")
        labels = {
            "titulo": "Meta de ahorro", "monto_objetivo": "Monto objetivo ($)",
            "monto_actual": "Monto ahorrado ($)",
            "porcentaje_sugerido": "Porcentaje sugerido de ahorro (%)",
            "fecha_limite": "Fecha límite (opcional)",
        }
        widgets = {"fecha_limite": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        self.fields["fecha_limite"].input_formats = ["%Y-%m-%d"]


class AporteForm(forms.Form):
    importe = forms.DecimalField(
        label="Importe del aporte ($)", max_digits=10, decimal_places=2,
        min_value=Decimal("0.01")
    )


class RecurrenciaForm(forms.ModelForm):
    class Meta:
        model = Recurrencia
        fields = (
            "tipo", "categoria", "importe", "descripcion", "destinatario",
            "periodicidad", "fecha_inicio", "fecha_fin",
        )
        labels = {
            "tipo": "Tipo", "categoria": "Categoría", "importe": "Importe ($)",
            "descripcion": "Concepto", "destinatario": "Persona a quien se realizará el pago (opcional)",
            "periodicidad": "Periodicidad",
            "fecha_inicio": "Fecha de inicio", "fecha_fin": "Fecha final (opcional)",
        }
        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        tipo = self.data.get("tipo") or getattr(self.instance, "tipo", Categoria.GASTO)
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault("tipo", Categoria.GASTO)
        categorias = Categoria.objects.filter(usuario=usuario, activa=True, tipo=tipo)
        if tipo == Categoria.GASTO:
            categorias = categorias.filter(clasificacion=Categoria.FIJO)
        self.fields["categoria"].queryset = categorias
        for campo in ("fecha_inicio", "fecha_fin"):
            self.fields[campo].input_formats = ["%Y-%m-%d"]


class AsignacionPresupuestoForm(forms.ModelForm):
    class Meta:
        model = AsignacionPresupuesto
        fields = ("ingreso", "importe")
        labels = {"ingreso": "Ingreso recibido", "importe": "Importe a reservar ($)"}

    def __init__(self, *args, usuario, presupuesto, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.presupuesto = presupuesto
        self.fields["ingreso"].queryset = Movimiento.objects.filter(
            usuario=usuario,
            tipo=Categoria.INGRESO,
            estado__in=(Movimiento.REALIZADO, Movimiento.RECIBIDO),
        ).order_by("-fecha", "-pk")


class DeudaForm(forms.ModelForm):
    class Meta:
        model = Deuda
        fields = (
            "concepto", "acreedor", "importe_original", "fecha_registro",
            "fecha_vencimiento", "movimiento_origen",
        )
        labels = {
            "concepto": "Concepto", "acreedor": "Acreedor",
            "importe_original": "Importe original ($)",
            "fecha_registro": "Fecha de registro", "fecha_vencimiento": "Fecha de vencimiento",
            "movimiento_origen": "Gasto pendiente relacionado (opcional)",
        }
        widgets = {
            "fecha_registro": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.usuario = usuario
        self.fields["movimiento_origen"].queryset = Movimiento.objects.filter(
            usuario=usuario,
            tipo=Categoria.GASTO,
            estado=Movimiento.PENDIENTE,
        )
        for campo in ("fecha_registro", "fecha_vencimiento"):
            self.fields[campo].input_formats = ["%Y-%m-%d"]

    def clean(self):
        cleaned = super().clean()
        movimiento = cleaned.get("movimiento_origen")
        importe = cleaned.get("importe_original")
        if movimiento and importe and movimiento.importe != importe:
            self.add_error("importe_original", "El importe debe coincidir con el gasto pendiente seleccionado.")
        return cleaned


class PagoDeudaForm(forms.Form):
    importe = forms.DecimalField(
        label="Importe del pago ($)", max_digits=10, decimal_places=2,
        min_value=Decimal("0.01"),
    )
    fecha = forms.DateField(
        label="Fecha de pago", initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
    )
    categoria = forms.ModelChoiceField(
        queryset=Categoria.objects.none(), label="Categoría de gasto"
    )
    clave_idempotencia = forms.UUIDField(
        initial=uuid.uuid4, widget=forms.HiddenInput
    )

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categoria"].queryset = Categoria.objects.filter(
            usuario=usuario, tipo=Categoria.GASTO, activa=True
        )
