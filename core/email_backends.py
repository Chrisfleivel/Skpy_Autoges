"""Backends de correo para entornos de prueba."""
from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend


class RedirectEmailBackend(SMTPEmailBackend):
    """Redirige todos los correos a `EMAIL_REDIRECT_TO`.

    Sirve para probar flujos (restablecer contraseña, avisos, etc.) sin enviar
    nada a los destinatarios reales. Cuando los correos sean válidos, basta con
    dejar `EMAIL_REDIRECT_TO` vacío o volver al backend SMTP normal.

    Conserva `from_email`, asunto, cuerpo y adjuntos; solo reescribe
    `to`/`cc`/`bcc`, agrega un prefijo `[REDIRIGIDO ...]` al asunto con los
    destinatarios originales, y envía todo a la dirección de redirección.
    """

    def __init__(self, *args, **kwargs):
        # Permite pasar redirect_to=... al instanciar el backend; si no se
        # pasa, se usa settings.EMAIL_REDIRECT_TO.
        self.redirect_to = kwargs.pop('redirect_to', None)
        super().__init__(*args, **kwargs)

    def send_messages(self, email_messages):
        redirect_to = self.redirect_to
        if redirect_to is None:
            redirect_to = getattr(settings, 'EMAIL_REDIRECT_TO', '')

        if redirect_to:
            for message in email_messages:
                originales = message.recipients()
                message.to = [redirect_to]
                message.cc = []
                message.bcc = []
                message.subject = f"[REDIRIGIDO {originales}] {message.subject}"

        return super().send_messages(email_messages)


class EmpresaEmailBackend(RedirectEmailBackend):
    """SMTP dinámico que toma la configuración de `Empresa` cuando está activa.

    - Remitente por defecto: `Empresa.email`.
    - Con `email_smtp_activo`, usa host/puerto/TLS/SSL/usuario/contraseña
      desencriptada de Empresa, con fallback a `settings.EMAIL_*`.
    - `EMAIL_REDIRECT_TO` o `Empresa.email_redirect_to` pueden redirigir pruebas.
    - Si no hay empresa o faltan datos, conserva el comportamiento SMTP por env.
    - Redirección explícita `redirect_to=` en el backend siempre gana.
    """

    def __init__(self, *args, **kwargs):
        self._redirect_to_explicito = kwargs.get('redirect_to', None)
        super().__init__(*args, **kwargs)

    def send_messages(self, email_messages):
        empresa = self._empresa_activa()
        if empresa is not None:
            self._aplicar_empresa(empresa, email_messages)
        return super().send_messages(email_messages)

    def _empresa_activa(self):
        try:
            from django.apps import apps
            from django.db import DatabaseError, transaction

            if not apps.is_installed('configuraciones_maestras'):
                return None
            Empresa = apps.get_model('configuraciones_maestras', 'Empresa')
            with transaction.atomic():
                return Empresa.get_empresa_activa()
        except DatabaseError:
            return None
        except Exception:
            # No romper envío de correo ni system checks por configuración BD.
            return None

    def _aplicar_empresa(self, empresa, email_messages):
        # Remitente de la empresa cuando el llamador no fijó otro válido.
        remitente = empresa.email_remitente() if hasattr(empresa, 'email_remitente') else (empresa.email or '')
        if remitente:
            for message in email_messages:
                message.from_email = remitente

        if getattr(empresa, 'email_smtp_activo', False):
            self.host = empresa.email_smtp_host or self.host
            self.port = empresa.email_smtp_port or self.port
            # Login SMTP separado del remitente (`Empresa.email`).
            username = empresa.email_smtp_user or self.username
            password = empresa.get_email_smtp_password() if hasattr(empresa, 'get_email_smtp_password') else ''
            self.username = username or self.username
            self.password = password or self.password
            self.use_tls = bool(empresa.email_smtp_use_tls)
            self.use_ssl = bool(empresa.email_smtp_use_ssl)
            if self.use_tls and self.use_ssl:
                # Django lo prohíbe; TLS tiene precedencia en envío.
                self.use_ssl = False

        if self._redirect_to_explicito is None:
            redirect_empresa = getattr(empresa, 'email_redirect_to', None)
            self.redirect_to = redirect_empresa or None
