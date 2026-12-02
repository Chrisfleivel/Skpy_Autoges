from unittest.mock import patch

from django.core.mail import EmailMessage
from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend
from django.test import TestCase, override_settings

from configuraciones_maestras.models import Empresa
from core.email_backends import EmpresaEmailBackend
from core.email_crypto import decrypt_text, encrypt_text


class EmailCryptoTests(TestCase):
    def test_roundtrip_y_token_invalido(self):
        token = encrypt_text('contraseña-aplicación-secreta')
        self.assertNotEqual(token, 'contraseña-aplicación-secreta')
        self.assertEqual(decrypt_text(token), 'contraseña-aplicación-secreta')
        self.assertEqual(decrypt_text('token-inválido'), '')
        self.assertEqual(encrypt_text(''), '')

    def test_empresa_guarda_contrasena_cifrada(self):
        empresa = Empresa.objects.create(nombre='SKPY', email='skpy@example.com')
        empresa.set_email_smtp_password('app-password-16', save=True)
        empresa.refresh_from_db()

        self.assertNotEqual(empresa.email_smtp_password_encrypted, 'app-password-16')
        self.assertNotIn('app-password-16', empresa.email_smtp_password_encrypted)
        self.assertEqual(empresa.get_email_smtp_password(), 'app-password-16')
        self.assertTrue(empresa.tiene_email_smtp_password())


@override_settings(
    EMAIL_HOST='smtp.env.example.com',
    EMAIL_PORT=2525,
    EMAIL_HOST_USER='env@example.com',
    EMAIL_HOST_PASSWORD='env-password',
    EMAIL_USE_TLS=False,
    EMAIL_USE_SSL=False,
    DEFAULT_FROM_EMAIL='env@example.com',
    EMAIL_REDIRECT_TO='',
)
class EmpresaEmailBackendTests(TestCase):
    def _mensaje(self):
        return EmailMessage(
            subject='Prueba',
            body='Cuerpo',
            from_email='ignorado@example.com',
            to=['usuario.falso@example.com'],
        )

    def _enviar_capturando(self, backend, message):
        capturado = {}

        def falso_send_messages(self, messages):
            capturado['messages'] = list(messages)
            capturado['host'] = self.host
            capturado['port'] = self.port
            capturado['username'] = self.username
            capturado['password'] = self.password
            capturado['use_tls'] = self.use_tls
            capturado['use_ssl'] = self.use_ssl
            return len(messages)

        with patch.object(SMTPEmailBackend, 'send_messages', falso_send_messages):
            resultado = backend.send_messages([message])

        return resultado, capturado

    def test_usa_empresa_smtp_y_remitente(self):
        empresa = Empresa.objects.create(
            nombre='SKPY',
            email='correo.empresa@example.com',
            email_smtp_activo=True,
            email_smtp_host='smtp.gmail.com',
            email_smtp_port=587,
            email_smtp_use_tls=True,
            email_smtp_use_ssl=False,
            email_smtp_user='smtp.empresa@example.com',
        )
        empresa.set_email_smtp_password('clave-app-empresa', save=True)

        message = self._mensaje()
        _resultado, capturado = self._enviar_capturando(EmpresaEmailBackend(), message)

        self.assertEqual(capturado['host'], 'smtp.gmail.com')
        self.assertEqual(capturado['port'], 587)
        self.assertEqual(capturado['username'], 'smtp.empresa@example.com')
        self.assertEqual(capturado['password'], 'clave-app-empresa')
        self.assertTrue(capturado['use_tls'])
        self.assertFalse(capturado['use_ssl'])
        self.assertEqual(message.from_email, 'correo.empresa@example.com')
        self.assertNotEqual(message.from_email, 'ignorado@example.com')

    def test_fallback_a_settings_sin_empresa_smtp(self):
        Empresa.objects.create(nombre='SKPY', email='correo.empresa@example.com', email_smtp_activo=False)

        message = self._mensaje()
        _resultado, capturado = self._enviar_capturando(EmpresaEmailBackend(), message)

        self.assertEqual(capturado['host'], 'smtp.env.example.com')
        self.assertEqual(capturado['port'], 2525)
        self.assertEqual(capturado['username'], 'env@example.com')
        self.assertEqual(capturado['password'], 'env-password')
        # El remitente sigue siendo la empresa cuando hay correo válido.
        self.assertEqual(message.from_email, 'correo.empresa@example.com')

    def test_redireccion_de_empresa(self):
        Empresa.objects.create(
            nombre='SKPY',
            email='correo.empresa@example.com',
            email_redirect_to='pruebas@example.com',
        )

        message = self._mensaje()
        with patch.object(SMTPEmailBackend, 'send_messages', lambda self, messages: len(messages)):
            EmpresaEmailBackend().send_messages([message])

        self.assertEqual(message.to, ['pruebas@example.com'])
        self.assertEqual(message.cc, [])
        self.assertEqual(message.bcc, [])
        self.assertTrue(message.subject.startswith('[REDIRIGIDO '))
