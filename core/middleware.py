from django.utils import timezone


class RegistrarActividadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            request.user.__class__.objects.filter(pk=request.user.pk).update(
                ultima_actividad=timezone.now()
            )
        return self.get_response(request)
