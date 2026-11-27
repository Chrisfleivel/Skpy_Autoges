from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from inventario.forms import VehiculoForm
from inventario.models import es_vin_valido, normalizar_vin, validar_vin


class ValidarVinTests(SimpleTestCase):
    def test_normaliza_espacios_guiones_y_minusculas(self):
        self.assertEqual(normalizar_vin(' kmhu-dm 2026 0000001 '), 'KMHUDM20260000001')
        self.assertTrue(es_vin_valido('kmhu-dm20260000001'))

    def test_acepta_vin_canonical_uidemo(self):
        for vin in ('KMHUDM20260000001', 'KNMUDM20260000002', 'KPTUDM20260000003'):
            with self.subTest(vin=vin):
                self.assertTrue(es_vin_valido(vin))
                validar_vin(vin)

    def test_rechaza_longitud_incorrecta(self):
        self.assertFalse(es_vin_valido('KMHUDM2026000001'))
        self.assertFalse(es_vin_valido('KMHUDM202600000011'))

    def test_rechaza_letras_prohibidas(self):
        for vin in ('KMHUID20260000001', 'KNMUOD20260000002', 'KPTUQD20260000003'):
            with self.subTest(vin=vin):
                self.assertFalse(es_vin_valido(vin))

    def test_rechaza_caracteres_no_alfanumericos(self):
        self.assertFalse(es_vin_valido('KMHUDM2026Ñ000001'))
        self.assertFalse(es_vin_valido(''))

    def test_mensaje_explica_la_regla(self):
        with self.assertRaises(ValidationError) as ctx:
            validar_vin('KMHUID20260000001')
        mensaje = ' '.join(ctx.exception.messages)
        self.assertIn('17 caracteres', mensaje)
        self.assertIn('I, O ni Q', mensaje)


class VehiculoFormVinTests(TestCase):
    def test_widget_expone_la_regla_al_navegador(self):
        widget = VehiculoForm().fields['codigo_chasis'].widget
        self.assertEqual(widget.attrs['maxlength'], '17')
        self.assertEqual(widget.attrs['pattern'], '[A-HJ-NPR-Z0-9]{17}')
        self.assertIn('No usar I, O ni Q', widget.attrs['title'])
