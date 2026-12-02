from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from .middleware import ContrasenaActualizadaMiddleware
from .models import UsuarioPerfil
from .views import _enviar_enlace_cambio_contrasena, _perfil_requiere_cambio_contrasena


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@example.com',
)
class ContrasenaSeguraTests(TestCase):
    def test_contrasena_vencida_sin_fecha_y_a_365_dias(self):
        user = User.objects.create_user(username='x', email='x@example.com', password='secreto-largo')
        perfil = user.perfil

        # Sin registro previo => se considera que debe actualizarse.
        self.assertTrue(perfil.contrasena_vencida())

        perfil.ultimo_cambio_contrasena = timezone.now()
        self.assertFalse(perfil.contrasena_vencida())

        perfil.ultimo_cambio_contrasena = timezone.now() - timedelta(days=365)
        self.assertTrue(perfil.contrasena_vencida())

    def test_superusuario_no_tiene_limite_de_contrasena(self):
        user = User.objects.create_superuser(username='super', email='super@example.com', password='secreto-largo')
        perfil = user.perfil
        perfil.debe_cambiar_contrasena = True
        perfil.ultimo_cambio_contrasena = None
        perfil.save()

        # Aunque el perfil diga que debe cambiar, no hay vencimiento ni bloqueo.
        self.assertFalse(perfil.contrasena_vencida())
        self.assertFalse(_perfil_requiere_cambio_contrasena(user))

        perfil.ultimo_cambio_contrasena = timezone.now() - timedelta(days=9999)
        perfil.save()
        self.assertFalse(perfil.contrasena_vencida(dias_maximo=365))
        self.assertFalse(_perfil_requiere_cambio_contrasena(user))

    def test_middleware_no_bloquea_superusuario(self):
        user = User.objects.create_superuser(username='super', email='super@example.com', password='secreto-largo')
        perfil = user.perfil
        perfil.debe_cambiar_contrasena = True
        perfil.ultimo_cambio_contrasena = None
        perfil.save()

        request = RequestFactory().get('/cualquier-ruta/')
        request.user = user
        middleware = ContrasenaActualizadaMiddleware(lambda request: None)

        self.assertFalse(middleware._requiere_cambio(request))

    def test_marcar_contrasena_actualizada_limpia_debe_cambiar(self):
        user = User.objects.create_user(username='x', email='x@example.com', password='secreto-largo')
        perfil = user.perfil
        perfil.debe_cambiar_contrasena = True
        perfil.ultimo_cambio_contrasena = None
        perfil.save()

        perfil.marcar_contrasena_actualizada()
        perfil.refresh_from_db()

        self.assertFalse(perfil.debe_cambiar_contrasena)
        self.assertIsNotNone(perfil.ultimo_cambio_contrasena)
        self.assertFalse(perfil.contrasena_vencida())

    def test_enviar_enlace_cambio_contrasena_no_envia_contrasena(self):
        user = User.objects.create_user(username='x', email='x@example.com', password='SECRETO_NO_ENVIAR')
        request = RequestFactory().get('/seguridad_usuarios/login/', SERVER_NAME='127.0.0.1', SERVER_PORT='8000')

        enviado = _enviar_enlace_cambio_contrasena(request, user)

        self.assertTrue(enviado)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['x@example.com'])
        self.assertNotIn('SECRETO_NO_ENVIAR', correo.body)
        self.assertNotIn('12345678', correo.body)
        self.assertIn('/seguridad_usuarios/reset/', correo.body)

    def test_no_envia_enlace_si_no_hay_email(self):
        user = User.objects.create_user(username='x', email='', password='secreto-largo')
        request = RequestFactory().get('/seguridad_usuarios/login/', SERVER_NAME='127.0.0.1', SERVER_PORT='8000')

        self.assertFalse(_enviar_enlace_cambio_contrasena(request, user))
        self.assertEqual(len(mail.outbox), 0)
