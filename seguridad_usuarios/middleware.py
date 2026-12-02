"""Middleware de seguridad de contraseñas."""
from django.shortcuts import redirect


class ContrasenaActualizadaMiddleware:
    """Bloquea acceso si la contraseña venció o se debe cambiar.

    Se permiten las rutas necesarias para salir, recibir el enlace seguro y
    restablecer la contraseña, además de estáticos/média.
    Los superusuarios quedan exentos de cambio obligatorio y vencimiento.
    """

    RUTAS_PERMITIDAS = (
        '/seguridad_usuarios/login',
        '/seguridad_usuarios/logout',
        '/seguridad_usuarios/password_reset',
        '/seguridad_usuarios/reset/',
        '/seguridad_usuarios/solicitar_enlace_cambio_contrasena',
        '/static/',
        '/media/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._requiere_cambio(request) and not self._permitido(request.path):
            return redirect('solicitar_enlace_cambio_contrasena')
        return self.get_response(request)

    def _requiere_cambio(self, request):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        # Los superusuarios no son obligados a cambiar ni vencen su contraseña.
        if getattr(user, 'is_superuser', False):
            return False
        perfil = getattr(user, 'perfil', None)
        if perfil is None:
            return False
        return bool(perfil.debe_cambiar_contrasena or perfil.contrasena_vencida())

    def _permitido(self, path):
        return any(path.startswith(prefijo) for prefijo in self.RUTAS_PERMITIDAS)
