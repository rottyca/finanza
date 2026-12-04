from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.urls import reverse


TOKEN_SALT = "core.email-verification"


def crear_enlace_verificacion(request, usuario):
    token = signing.dumps({"usuario": usuario.pk, "correo": usuario.email}, salt=TOKEN_SALT)
    ruta = reverse("verificar_correo", kwargs={"usuario_id": usuario.pk, "token": token})
    return request.build_absolute_uri(ruta)


def enviar_correo_verificacion(request, usuario):
    enlace = crear_enlace_verificacion(request, usuario)
    return send_mail(
        "Confirma tu correo de Finanza",
        f"Hola {usuario.first_name or usuario.username}:\n\n"
        f"Confirma tu correo abriendo este enlace:\n{enlace}\n\n"
        f"El enlace vence en {settings.EMAIL_VERIFICATION_MAX_AGE_SECONDS // 3600} horas.",
        settings.DEFAULT_FROM_EMAIL,
        [usuario.email],
    )


def verificar_token(usuario, token):
    datos = signing.loads(
        token,
        salt=TOKEN_SALT,
        max_age=settings.EMAIL_VERIFICATION_MAX_AGE_SECONDS,
    )
    return datos == {"usuario": usuario.pk, "correo": usuario.email}
