import unicodedata


from django.core.management.base import BaseCommand


def normalizar_correo(valor):
    """Convierte texto a minúsculas y elimina tildes y separa palabras."""
    texto = unicodedata.normalize('NFKD', valor)
    texto = ''.join(caracter for caracter in texto if not unicodedata.combining(caracter))
    return texto.replace(' ', '').lower()


from configuraciones_maestras.models import Cargo, Departamento
from seguridad_usuarios.models import Empleado, ContactoEmpleado


EMPLEADOS_DE_PRUEBA = [
    {"nombre": "Juan Carlos", "apellidos": "Benítez", "direccion": "Av. Mariscal López 1234, Asunción"},
    {"nombre": "Maria Elena", "apellidos": "González", "direccion": "Calle Palma 567, Asunción"},
    {"nombre": "Pedro Antonio", "apellidos": "Duarte", "direccion": "Av. España 987, Asunción"},
    {"nombre": "Laura Beatriz", "apellidos": "Rojas", "direccion": "Calle Cerro Corá 432, Asunción"},
    {"nombre": "Carlos Alberto", "apellidos": "Silva", "direccion": "Calle Antequera 789, Luque"},
    {"nombre": "Ana María", "apellidos": "Fernández", "direccion": "Av. Aviadores del Chaco 210, Asunción"},
    {"nombre": "Jorge Luis", "apellidos": "Medina", "direccion": "Calle Iturbe 654, San Lorenzo"},
    {"nombre": "Silvia Patricia", "apellidos": "Giménez", "direccion": "Av. Fernando de la Mora 321, Asunción"},
    {"nombre": "Roberto Daniel", "apellidos": "Ayala", "direccion": "Calle Brasil 456, Fernando de la Mora"},
    {"nombre": "Carmen Rosa", "apellidos": "Villalba", "direccion": "Av. Primer Presidente 890, Asunción"},
    {"nombre": "Víctor Hugo", "apellidos": "Ortiz", "direccion": "Calle Herrera 112, Lambaré"},
    {"nombre": "Patricia Beatriz", "apellidos": "Ríos", "direccion": "Av. Sacramento 543, Asunción"},
    {"nombre": "Gustavo Adolfo", "apellidos": "Vera", "direccion": "Calle Colón 678, Asunción"},
    {"nombre": "Natalia Soledad", "apellidos": "Cáceres", "direccion": "Av. Defensores del Chaco 901, Fernando de la Mora"},
    {"nombre": "Francisco Javier", "apellidos": "Paredes", "direccion": "Calle Eligio Ayala 234, Asunción"},
    {"nombre": "Claudia Marcela", "apellidos": "Mendoza", "direccion": "Av. Eusebio Ayala 345, Asunción"},
    {"nombre": "Diego Armando", "apellidos": "Escobar", "direccion": "Calle General Díaz 456, Luque"},
    {"nombre": "Sonia Raquel", "apellidos": "Marecos", "direccion": "Av. Molas López 789, Asunción"},
    {"nombre": "Rubén Darío", "apellidos": "Espínola", "direccion": "Calle Tacuary 123, Asunción"},
    {"nombre": "Teresa Beatriz", "apellidos": "Portillo", "direccion": "Av. Artigas 567, Asunción"},
    {"nombre": "Luis Fernando", "apellidos": "Aquino", "direccion": "Calle Estados Unidos 890, Lambaré"},
    {"nombre": "Gabriela Alejandra", "apellidos": "Franco", "direccion": "Av. Santa Teresa 210, Asunción"},
    {"nombre": "Hugo César", "apellidos": "Bogado", "direccion": "Calle Azara 432, Asunción"},
    {"nombre": "María José", "apellidos": "Pereira", "direccion": "Av. Félix Bogado 654, Asunción"},
    {"nombre": "Ricardo Manuel", "apellidos": "Ovelar", "direccion": "Calle 14 de Mayo 987, San Lorenzo"},
    {"nombre": "Fátima Luján", "apellidos": "Zárate", "direccion": "Av. República Argentina 112, Asunción"},
    {"nombre": "Cristian David", "apellidos": "Ramírez", "direccion": "Calle Caballero 321, Asunción"},
    {"nombre": "Elena Beatriz", "apellidos": "Valdez", "direccion": "Av. Cacique Lambaré 543, Lambaré"},
    {"nombre": "Alberto Ramón", "apellidos": "Salinas", "direccion": "Calle Gral. Santos 789, Asunción"},
    {"nombre": "Rosa María", "apellidos": "Acosta", "direccion": "Av. España 234, Asunción"},
]


class Command(BaseCommand):
    help = 'Crea empleados de prueba usando los nombres, apellidos y direcciones proporcionados.'

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=30, help='Cantidad de empleados a crear')

    def handle(self, *args, **options):
        count = min(options.get('count', 30) or 30, len(EMPLEADOS_DE_PRUEBA))

        departamentos_disponibles = list(Departamento.objects.filter(estado=True).order_by('id'))
        if not departamentos_disponibles:
            departamentos_disponibles = list(Departamento.objects.order_by('id'))

        cargos_por_departamento = {}
        for departamento in departamentos_disponibles:
            cargos = list(Cargo.objects.filter(departamento=departamento, estado=True).order_by('id'))
            if not cargos:
                cargos = list(Cargo.objects.filter(departamento=departamento).order_by('id'))
            cargos_por_departamento[departamento.id] = cargos

        empleados_creados = 0

        for index, data in enumerate(EMPLEADOS_DE_PRUEBA[:count], start=1):
            documento = str(50000000 + index)
            nombre_correo = normalizar_correo(data['nombre'])
            apellidos_correo = normalizar_correo(data['apellidos'])
            email = f'{nombre_correo}.{apellidos_correo}@example.com'

            departamento_asignado = None
            cargo_asignado = None
            if departamentos_disponibles:
                departamento_asignado = departamentos_disponibles[(index - 1) % len(departamentos_disponibles)]
                cargos_departamento = cargos_por_departamento.get(departamento_asignado.id, [])
                if cargos_departamento:
                    cargo_asignado = cargos_departamento[(index - 1) % len(cargos_departamento)]

            empleado, creado = Empleado.objects.update_or_create(
                documento_identidad=documento,
                defaults={
                    'tipo_persona': 'FISICA',
                    'nombre': data['nombre'],
                    'apellidos': data['apellidos'],
                    'ruc': f'{documento}-0',
                    'email': email,
                    'cargo': cargo_asignado,
                    'departamento': departamento_asignado,
                },
            )

            contacto, _ = ContactoEmpleado.objects.update_or_create(
                empleado=empleado,
                es_principal=True,
                defaults={
                    'categoria': 'PERSONAL',
                    'tipo_persona': 'FISICA',
                    'nombre': empleado.nombre,
                    'apellidos': empleado.apellidos,
                    'telefono': f'09{index:08d}',
                    'direccion': data['direccion'],
                    'email': empleado.email,
                },
            )

            if creado:
                empleados_creados += 1

        self.stdout.write(self.style.SUCCESS(
            f'Procesados {count} empleados: {empleados_creados} creados y el resto actualizados.'
        ))