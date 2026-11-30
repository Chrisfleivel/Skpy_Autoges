"""Permisos iniciales del módulo de documentos fiscales (SIFEN/DNIT)."""


def generar_permisos_iniciales_documentos_fiscales():
    return [
        {
            'codename': 'documentos_fiscales.ver_dte',
            'nombre': 'Ver documentos fiscales',
            'descripcion': 'Permite ver DTE emitidos, pendientes, rechazados, eventos e inutilizaciones.',
            'sector': 'Documentos Fiscales',
        },
        {
            'codename': 'documentos_fiscales.emitir_dte',
            'nombre': 'Emitir documentos fiscales',
            'descripcion': 'Permite generar y emitir documentos fiscales electrónicos.',
            'sector': 'Documentos Fiscales',
        },
        {
            'codename': 'documentos_fiscales.cancelar_inutilizar',
            'nombre': 'Cancelar o inutilizar documentos fiscales',
            'descripcion': 'Permite cancelar DTE aprobados o inutilizar numeraciones consumidas.',
            'sector': 'Documentos Fiscales',
        },
        {
            'codename': 'documentos_fiscales.registrar_respuesta_manual',
            'nombre': 'Registrar respuesta manual SIFEN',
            'descripcion': 'Permite registrar manualmente respuestas de SIFEN o del simulador. Solo superusuario.',
            'sector': 'Documentos Fiscales',
        },
    ]
