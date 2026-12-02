from unittest.mock import patch

from django.core.mail import EmailMessage
from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend
from django.test import SimpleTestCase, override_settings

from core.email_backends import RedirectEmailBackend


def _mensaje_prueba():
    return EmailMessage(
        subject='Restablecer contraseña',
        body='Enlace de prueba.',
        from_email='no-reply@example.com',
        to=['usuario.falso@example.com'],
        cc=['otro.falso@example.com'],
        bcc=['oculto.falso@example.com'],
    )


class RedirectEmailBackendTests(SimpleTestCase):
    """Pruebas del backend que redirige todo a una sola cuenta."""

    def _enviar_capturando(self, backend, message):
        capturado = {}

        def falso_send_messages(self, messages):
            capturado['messages'] = list(messages)
            return len(messages)

        with patch.object(SMTPEmailBackend, 'send_messages', falso_send_messages):
            resultado = backend.send_messages([message])

        return resultado, capturado.get('messages', [])

    @override_settings(EMAIL_REDIRECT_TO='christianfleitas97@gmail.com')
    def test_redirige_todos_los_destinatarios_a_la_cuenta_de_prueba(self):
        message = _mensaje_prueba()
        backend = RedirectEmailBackend(fail_silently=True)

        resultado, enviados = self._enviar_capturando(backend, message)

        self.assertEqual(resultado, 1)
        self.assertEqual(len(enviados), 1)
        msg = enviados[0]
        self.assertEqual(msg.to, ['christianfleitas97@gmail.com'])
        self.assertEqual(msg.cc, [])
        self.assertEqual(msg.bcc, [])
        # Se conserva quién recibiría el correo original.
        self.assertIn('usuario.falso@example.com', msg.subject)
        self.assertIn('otro.falso@example.com', msg.subject)
        self.assertIn('oculto.falso@example.com', msg.subject)
        self.assertTrue(msg.subject.startswith('[REDIRIGIDO '))
        self.assertTrue(msg.subject.endswith('] Restablecer contraseña'))
        # No se altera el remitente.
        self.assertEqual(msg.from_email, 'no-reply@example.com')

    @override_settings(EMAIL_REDIRECT_TO='')
    def test_sin_redireccion_no_toca_destinatarios(self):
        message = _mensaje_prueba()
        backend = RedirectEmailBackend(fail_silently=True)

        _resultado, enviados = self._enviar_capturando(backend, message)

        msg = enviados[0]
        self.assertEqual(msg.to, ['usuario.falso@example.com'])
        self.assertEqual(msg.cc, ['otro.falso@example.com'])
        self.assertEqual(msg.bcc, ['oculto.falso@example.com'])
        self.assertEqual(msg.subject, 'Restablecer contraseña')

    @override_settings(EMAIL_REDIRECT_TO='christianfleitas97@gmail.com')
    def test_redirect_to_explicito_gana_sobre_settings(self):
        message = _mensaje_prueba()
        backend = RedirectEmailBackend(fail_silently=True, redirect_to='otra@example.com')

        _resultado, enviados = self._enviar_capturando(backend, message)

        self.assertEqual(enviados[0].to, ['otra@example.com'])
