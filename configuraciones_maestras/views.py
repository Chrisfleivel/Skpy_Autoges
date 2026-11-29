# configuraciones_maestras/views.py
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.forms import inlineformset_factory
from django.utils import timezone
from decimal import Decimal

from core.models import Moneda as MonedaFacade, TasaCambio as TasaCambioFacade
from .models import Proveedor, ContactoProveedor, AgenteTransporte, DespachanteAduana, Despachante, TasaCambio, Departamento, Cargo, Moneda, Empresa, Banco, OrdenPagoExterior, PuntoExpedicion, Sucursal, Factura, Cobro
from .forms import (
    EmpresaForm,
    SucursalForm,
    CajaForm,
    AperturaCajaOperativaForm,
    CierreCajaOperativaForm,
    PuntoExpedicionForm,
    ProveedorForm,
    ContactoProveedorForm,
    AgenteTransporteForm,
    DespachanteAduanaForm,
    DespachanteForm,
    TasaCambioForm,
    DepartamentoForm,
    CargoForm,
    MonedaForm,
    BancoForm,
    OrdenPagoExteriorForm,
    RegistroPagoDesdeOrdenForm,
)
from .csv import preparar_csv
from .services import registrar_pago_desde_orden
from seguridad_usuarios.decorators import revisar_permiso
from cobranzas.models import Caja as CajaOperativa, AperturaCaja as AperturaCajaOperativa, CierreCaja as CierreCajaOperativa
# login_required
from django.contrib.auth.decorators import login_required
from django.utils.dateparse import parse_date
from django.shortcuts import HttpResponse
from configuraciones_maestras.pdf import exportar_reporte_a_pdf

# Importar modelos necesarios para registrar la compra
from inventario.models import Repuesto, Vehiculo
from seguridad_usuarios.models import Empleado
from clientes_pedidos.models import Pedido, Cliente as ClientePedido, FacturaCompraProveedor

ContactoProveedorFormSet = inlineformset_factory(
    Proveedor,
    ContactoProveedor,
    form=ContactoProveedorForm,
    extra=1,
    can_delete=True,
)

# Vista principal de datos maestros
def home_maestras(request):
    return render(request, 'configuraciones_maestras/home_maestras.html')


def _contexto_ordenes_pago(request):
    """Órdenes de pago exterior filtradas, con totales del resultado."""
    ordenes = OrdenPagoExterior.objects.select_related(
        'moneda', 'banco_corresponsal', 'banco_beneficiario', 'factura', 'embarque',
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    pago = (request.GET.get('pago') or '').strip().upper()
    moneda_codigo = (request.GET.get('moneda') or '').strip().upper()
    fecha_desde_texto = (request.GET.get('fecha_desde') or '').strip()
    fecha_hasta_texto = (request.GET.get('fecha_hasta') or '').strip()

    if q:
        ordenes = ordenes.filter(
            Q(referencia_op__icontains=q) | Q(beneficiario__icontains=q)
            | Q(ordenante__icontains=q) | Q(numero_lote__icontains=q)
            | Q(banco_corresponsal__nombre__icontains=q)
            | Q(banco_beneficiario__nombre__icontains=q)
        )
    if estado in dict(OrdenPagoExterior.Estado.choices):
        ordenes = ordenes.filter(estado=estado)
    if pago == 'REGISTRADO':
        ordenes = ordenes.filter(pago_exterior__isnull=False)
    elif pago == 'PENDIENTE':
        ordenes = ordenes.filter(pago_exterior__isnull=True)
    if moneda_codigo:
        ordenes = ordenes.filter(moneda__codigo=moneda_codigo)

    fecha_desde = parse_date(fecha_desde_texto) if fecha_desde_texto else None
    fecha_hasta = parse_date(fecha_hasta_texto) if fecha_hasta_texto else None
    if fecha_desde:
        ordenes = ordenes.filter(fecha_operacion__gte=fecha_desde)
    if fecha_hasta:
        ordenes = ordenes.filter(fecha_operacion__lte=fecha_hasta)

    ordenes = ordenes.order_by('-fecha_operacion', '-created_at')
    total_ordenes = ordenes.count()
    total_registrados = ordenes.filter(pago_exterior__isnull=False).count()

    return {
        'ordenes': ordenes,
        'total_ordenes': total_ordenes,
        'total_registrados': total_registrados,
        'total_pendientes': total_ordenes - total_registrados,
        'importes_por_moneda': list(
            ordenes.values('moneda__codigo', 'moneda__nombre')
            .annotate(total=Sum('total_orden'), cantidad=Count('id'))
            .order_by('moneda__codigo')
        ),
        'estados': OrdenPagoExterior.Estado.choices,
        'monedas': Moneda.objects.order_by('codigo'),
        'q': q,
        'estado': estado,
        'pago': pago,
        'moneda': moneda_codigo,
        'fecha_desde': fecha_desde_texto,
        'fecha_hasta': fecha_hasta_texto,
    }


@revisar_permiso('configuraciones_maestras.lista_ordenes_pago_exterior')
def lista_ordenes_pago_exterior(request):
    return render(
        request,
        'configuraciones_maestras/lista_ordenes_pago_exterior.html',
        _contexto_ordenes_pago(request),
    )


@revisar_permiso('configuraciones_maestras.exportar_ordenes_pago_exterior_csv')
def exportar_ordenes_pago_exterior_csv(request):
    """Exporta las órdenes de pago exterior (con filtros) a CSV."""
    contexto = _contexto_ordenes_pago(request)
    response, writer = preparar_csv(
        'ordenes_pago_exterior.csv', 'Órdenes de pago exterior')
    writer.writerow([
        'Referencia', 'Fecha', 'Beneficiario', 'Ordenante', 'Banco corresponsal',
        'Banco beneficiario', 'País beneficiario', 'Moneda', 'Importe', 'Comisión',
        'Total', 'Estado', 'Pago', 'Factura', 'Embarque', 'Lote',
    ])
    for orden in contexto['ordenes']:
        writer.writerow([
            orden.referencia_op or f'OP-{orden.pk}',
            orden.fecha_operacion.strftime('%d/%m/%Y') if orden.fecha_operacion else '',
            orden.beneficiario,
            orden.ordenante or '',
            orden.banco_corresponsal.nombre if orden.banco_corresponsal else '',
            orden.banco_beneficiario.nombre if orden.banco_beneficiario else '',
            orden.pais_beneficiario or '',
            orden.moneda.codigo,
            orden.importe_orden,
            orden.comision_orden,
            orden.total_orden,
            orden.get_estado_display(),
            'Registrado' if orden.pago_registrado else 'Pendiente',
            orden.factura.numero if orden.factura else '',
            orden.embarque.referencia_interna or '' if orden.embarque else '',
            orden.numero_lote or '',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_ordenes_pago_exterior_pdf')
def exportar_ordenes_pago_exterior_pdf(request):
    """Exporta el informe de órdenes de pago exterior a PDF."""
    contexto = _contexto_ordenes_pago(request)
    contexto['ordenes_pdf'] = [
        {
            'referencia': orden.referencia_op or f'OP-{orden.pk}',
            'fecha': orden.fecha_operacion,
            'beneficiario': orden.beneficiario,
            'banco': orden.banco_beneficiario.nombre if orden.banco_beneficiario else '-',
            'moneda': orden.moneda.codigo,
            'importe': orden.importe_orden,
            'comision': orden.comision_orden,
            'total': orden.total_orden,
            'estado': orden.get_estado_display(),
            'pago': 'Registrado' if orden.pago_registrado else 'Pendiente',
        }
        for orden in contexto['ordenes']
    ]
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/ordenes_pago_exterior_pdf.html',
        contexto,
        'reporte_ordenes_pago_exterior.pdf',
    )


@revisar_permiso('configuraciones_maestras.agregar_orden_pago_exterior')
def agregar_orden_pago_exterior(request):
    if request.method == 'POST':
        form = OrdenPagoExteriorForm(request.POST, request.FILES)
        if form.is_valid():
            orden = form.save(commit=False)
            orden.usuario_creo = request.user if request.user.is_authenticated else None
            orden.save()
            messages.success(request, 'Orden de pago exterior registrada correctamente.')
            return redirect('lista_ordenes_pago_exterior')
    else:
        form = OrdenPagoExteriorForm(initial={'fecha_operacion': timezone.now().date(), 'estado': 'BORRADOR'})
    return render(request, 'configuraciones_maestras/agregar_orden_pago_exterior.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_orden_pago_exterior')
def editar_orden_pago_exterior(request, pk):
    orden = get_object_or_404(OrdenPagoExterior, pk=pk)
    if request.method == 'POST':
        form = OrdenPagoExteriorForm(request.POST, request.FILES, instance=orden)
        if form.is_valid():
            orden = form.save(commit=False)
            orden.save()
            messages.success(request, 'Orden actualizada correctamente.')
            return redirect('detalle_orden_pago_exterior', pk=orden.pk)
    else:
        form = OrdenPagoExteriorForm(instance=orden)
    return render(request, 'configuraciones_maestras/editar_orden_pago_exterior.html', {'form': form, 'orden': orden})


@revisar_permiso('configuraciones_maestras.detalle_orden_pago_exterior')
def detalle_orden_pago_exterior(request, pk):
    orden = get_object_or_404(
        OrdenPagoExterior.objects.select_related(
            'moneda', 'banco_corresponsal', 'banco_beneficiario', 'factura__proveedor',
            'embarque', 'pago_exterior',
        ),
        pk=pk,
    )
    return render(request, 'configuraciones_maestras/detalle_orden_pago_exterior.html', {'orden': orden})


@revisar_permiso('configuraciones_maestras.eliminar_orden_pago_exterior')
def eliminar_orden_pago_exterior(request, pk):
    orden = get_object_or_404(OrdenPagoExterior, pk=pk)
    if orden.pago_registrado:
        messages.error(request, 'La liquidación tiene un pago registrado: no se puede eliminar.')
        return redirect('detalle_orden_pago_exterior', pk=orden.pk)
    if request.method == 'POST':
        orden.delete()
        messages.success(request, 'Orden eliminada correctamente.')
        return redirect('lista_ordenes_pago_exterior')
    return render(request, 'configuraciones_maestras/eliminar_orden_pago_exterior.html', {'orden': orden})


@revisar_permiso('configuraciones_maestras.registrar_pago_orden_exterior')
def registrar_pago_desde_liquidacion(request, pk):
    """
    Registra el pago al exterior a partir de la liquidación.

    La liquidación aporta los datos bancarios y los importes; el usuario
    confirma a qué factura se imputa y en qué embarque se carga la comisión.
    """
    orden = get_object_or_404(
        OrdenPagoExterior.objects.select_related('moneda', 'factura', 'embarque'),
        pk=pk,
    )

    if orden.pago_registrado:
        messages.info(request, 'Esta liquidación ya tiene un pago registrado.')
        return redirect('detalle_orden_pago_exterior', pk=orden.pk)

    if request.method == 'POST':
        form = RegistroPagoDesdeOrdenForm(request.POST, orden=orden)
        if form.is_valid():
            try:
                pago = registrar_pago_desde_orden(
                    orden,
                    factura=form.cleaned_data['factura'],
                    fecha_operacion=form.cleaned_data['fecha_operacion'],
                    importe=form.cleaned_data['importe'],
                    comision=form.cleaned_data.get('comision') or Decimal('0'),
                    cotizacion=form.cleaned_data.get('cotizacion'),
                    embarque=form.cleaned_data.get('embarque'),
                    forma_pago=form.cleaned_data.get('forma_pago'),
                    referencia_op=form.cleaned_data.get('referencia_op') or '',
                    numero_lote=form.cleaned_data.get('numero_lote') or '',
                    usuario=request.user if request.user.is_authenticated else None,
                )
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
            else:
                messages.success(
                    request,
                    f'Pago {pago.referencia_op or pago.pk} registrado. '
                    f'La factura {pago.factura.numero} quedó con saldo pendiente {pago.factura.saldo_pendiente}.',
                )
                return redirect('detalle_orden_pago_exterior', pk=orden.pk)
    else:
        form = RegistroPagoDesdeOrdenForm(orden=orden)

    return render(
        request,
        'configuraciones_maestras/registrar_pago_orden_pago_exterior.html',
        {'form': form, 'orden': orden},
    )


PAISES_BANCO = {
    'PY': 'Paraguay',
    'KR': 'Corea del Sur',
    'US': 'Estados Unidos',
    'BR': 'Brasil',
    'AR': 'Argentina',
    'OT': 'Otro',
}


def _etiqueta_pais_banco(codigo):
    """Nombre legible del país de un banco (el modelo guarda el código ISO)."""
    if not codigo:
        return '-'
    return PAISES_BANCO.get(codigo.upper(), codigo.upper())


def _contexto_bancos(request):
    """Bancos filtrados por texto, país y estado, con totales del resultado."""
    bancos = Banco.objects.all()

    q = (request.GET.get('q') or '').strip()
    pais = (request.GET.get('pais') or '').strip().upper()
    estado = (request.GET.get('estado') or '').strip()

    if q:
        bancos = bancos.filter(
            Q(codigo__icontains=q) | Q(nombre__icontains=q)
            | Q(swift__icontains=q) | Q(direccion__icontains=q)
        )
    if pais:
        bancos = bancos.filter(pais_codigo__iexact=pais)
    if estado == 'ACTIVO':
        bancos = bancos.filter(activo=True)
    elif estado == 'INACTIVO':
        bancos = bancos.filter(activo=False)

    bancos = bancos.order_by('nombre')
    total_bancos = bancos.count()
    total_activos = bancos.filter(activo=True).count()

    codigos_pais = (
        Banco.objects.exclude(pais_codigo__isnull=True)
        .exclude(pais_codigo='')
        .values_list('pais_codigo', flat=True)
        .distinct()
    )
    paises = [
        {'codigo': codigo.upper(), 'nombre': _etiqueta_pais_banco(codigo)}
        for codigo in sorted({c.upper() for c in codigos_pais})
    ]

    return {
        'bancos': bancos,
        'total_bancos': total_bancos,
        'total_activos': total_activos,
        'total_inactivos': total_bancos - total_activos,
        'paises': paises,
        'q': q,
        'pais': pais,
        'estado': estado,
    }


@revisar_permiso('configuraciones_maestras.lista_bancos')
def lista_bancos(request):
    return render(request, 'configuraciones_maestras/lista_bancos.html', _contexto_bancos(request))


@revisar_permiso('configuraciones_maestras.exportar_bancos_csv')
def exportar_bancos_csv(request):
    """Exporta los bancos (con los filtros actuales) a CSV."""
    contexto = _contexto_bancos(request)
    response, writer = preparar_csv('bancos.csv', 'Bancos')
    writer.writerow([
        'ID', 'Código', 'Nombre', 'País', 'Dirección', 'SWIFT / BIC', 'Estado', 'Creado el',
    ])
    for banco in contexto['bancos']:
        writer.writerow([
            banco.id,
            banco.codigo or '',
            banco.nombre,
            _etiqueta_pais_banco(banco.pais_codigo),
            banco.direccion or '',
            banco.swift or '',
            'Activo' if banco.activo else 'Inactivo',
            banco.created_at.strftime('%d/%m/%Y') if banco.created_at else '',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_bancos_pdf')
def exportar_bancos_pdf(request):
    """Exporta el informe de bancos a PDF con los filtros actuales."""
    contexto = _contexto_bancos(request)
    contexto['bancos_pdf'] = [
        {
            'id': banco.id,
            'codigo': banco.codigo or '-',
            'nombre': banco.nombre,
            'pais': _etiqueta_pais_banco(banco.pais_codigo),
            'direccion': banco.direccion or '-',
            'swift': banco.swift or '-',
            'activo': banco.activo,
        }
        for banco in contexto['bancos']
    ]
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/bancos_pdf.html',
        contexto,
        'reporte_bancos.pdf',
    )


@revisar_permiso('configuraciones_maestras.agregar_banco')
def agregar_banco(request):
    if request.method == 'POST':
        form = BancoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Banco registrado correctamente.')
            return redirect('lista_bancos')
    else:
        form = BancoForm()
    return render(request, 'configuraciones_maestras/agregar_banco.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_banco')
def editar_banco(request, pk):
    banco = get_object_or_404(Banco, pk=pk)
    if request.method == 'POST':
        form = BancoForm(request.POST, instance=banco)
        if form.is_valid():
            form.save()
            messages.success(request, 'Banco actualizado correctamente.')
            return redirect('detalle_banco', pk=banco.pk)
    else:
        form = BancoForm(instance=banco)
    return render(request, 'configuraciones_maestras/editar_banco.html', {'form': form, 'banco': banco})


@revisar_permiso('configuraciones_maestras.detallar_banco')
def detalle_banco(request, pk):
    banco = get_object_or_404(Banco, pk=pk)
    ordenes_corresponsal = (
        banco.ordenes_pago_corresponsal.select_related('moneda').order_by('-fecha_operacion')
    )
    ordenes_beneficiario = (
        banco.ordenes_pago_beneficiario.select_related('moneda').order_by('-fecha_operacion')
    )
    return render(request, 'configuraciones_maestras/detalle_banco.html', {
        'banco': banco,
        'pais_nombre': _etiqueta_pais_banco(banco.pais_codigo),
        'ordenes_corresponsal': ordenes_corresponsal,
        'ordenes_beneficiario': ordenes_beneficiario,
        'total_corresponsal': ordenes_corresponsal.count(),
        'total_beneficiario': ordenes_beneficiario.count(),
    })


@revisar_permiso('configuraciones_maestras.eliminar_banco')
def eliminar_banco(request, pk):
    banco = get_object_or_404(Banco, pk=pk)
    if request.method == 'POST':
        banco.delete()
        messages.success(request, 'Banco eliminado correctamente.')
        return redirect('lista_bancos')
    return render(request, 'configuraciones_maestras/eliminar_banco.html', {
        'banco': banco,
        'total_ordenes': (
            banco.ordenes_pago_corresponsal.count() + banco.ordenes_pago_beneficiario.count()
        ),
    })



# CRUD Empresa
@revisar_permiso('configuraciones_maestras.lista_empresas')
def lista_empresas(request):
    empresa = Empresa.get_empresa_activa()
    puntos = (
        PuntoExpedicion.objects.filter(empresa=empresa)
        if empresa
        else PuntoExpedicion.objects.none()
    )
    sucursales = (
        Sucursal.objects.filter(empresa=empresa)
        if empresa
        else Sucursal.objects.none()
    )
    cajas = (
        CajaOperativa.objects.filter(sucursal__empresa=empresa)
        if empresa
        else CajaOperativa.objects.none()
    )

    accesos = {
        'sucursales': _tiene_permiso_maestras(request, 'configuraciones_maestras.lista_sucursales'),
        'puntos_expedicion': _tiene_permiso_maestras(
            request, 'configuraciones_maestras.lista_puntos_expedicion'),
        'cajas': _tiene_permiso_maestras(request, 'configuraciones_maestras.lista_cajas'),
        'reporte': _tiene_permiso_maestras(request, 'configuraciones_maestras.reporte_empresa'),
    }
    return render(request, 'configuraciones_maestras/lista_empresas.html', {
        'empresa': empresa,
        'total_sucursales': sucursales.count(),
        'total_puntos_expedicion': puntos.count(),
        'total_cajas': cajas.count(),
        'total_cajas_abiertas': cajas.filter(estado='abierta').count(),
        'total_clientes': ClientePedido.objects.count(),
        'puede_listar_sucursales': accesos['sucursales'],
        'puede_listar_puntos_expedicion': accesos['puntos_expedicion'],
        'puede_listar_cajas': accesos['cajas'],
        'puede_reporte_empresa': accesos['reporte'],
        'tiene_accesos_rapidos': bool(empresa) and any(accesos.values()),
    })


@revisar_permiso('configuraciones_maestras.agregar_empresa')
def agregar_empresa(request):
    if Empresa.objects.exists():
        messages.warning(request, 'El sistema solo admite una empresa activa. Se trabaja sobre la empresa registrada.')
        return redirect('lista_empresas')

    if request.method == 'POST':
        form = EmpresaForm(request.POST, request.FILES)
        if form.is_valid():
            empresa = form.save(commit=False)
            empresa.usuario_modifico = request.user if request.user.is_authenticated else None
            empresa.save()
            form.save_m2m()
            messages.success(request, 'Empresa registrada correctamente.')
            return redirect('lista_empresas')
    else:
        form = EmpresaForm()
    return render(request, 'configuraciones_maestras/agregar_empresa.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_empresa')
def editar_empresa(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)
    if request.method == 'POST':
        form = EmpresaForm(request.POST, request.FILES, instance=empresa)
        if form.is_valid():
            empresa = form.save(commit=False)
            empresa.usuario_modifico = request.user if request.user.is_authenticated else None
            empresa.save()
            form.save_m2m()
            return redirect('lista_empresas')
    else:
        form = EmpresaForm(instance=empresa)
    return render(request, 'configuraciones_maestras/editar_empresa.html', {'form': form, 'empresa': empresa})


@revisar_permiso('configuraciones_maestras.detalles_empresa')
def detalle_empresa(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_empresa.html', {'empresa': empresa})


@revisar_permiso('configuraciones_maestras.eliminar_empresa')
def eliminar_empresa(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)
    if request.method == 'POST':
        empresa.delete()
        return redirect('lista_empresas')
    return render(request, 'configuraciones_maestras/eliminar_empresa.html', {'empresa': empresa})


# CRUD Sucursal
def _contexto_sucursales(request):
    empresa_activa = Empresa.get_empresa_activa()
    sucursales = (
        Sucursal.objects.filter(empresa=empresa_activa).order_by('nombre')
        if empresa_activa else Sucursal.objects.none()
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    if q:
        sucursales = sucursales.filter(
            Q(nombre__icontains=q) | Q(direccion__icontains=q)
            | Q(telefono__icontains=q) | Q(email__icontains=q)
        )
    if estado == 'ACTIVO':
        sucursales = sucursales.filter(activa=True)
    elif estado == 'INACTIVO':
        sucursales = sucursales.filter(activa=False)

    total_sucursales = sucursales.count()
    total_activas = sucursales.filter(activa=True).count()
    return {
        'sucursales': sucursales,
        'total_sucursales': total_sucursales,
        'total_activas': total_activas,
        'total_inactivas': total_sucursales - total_activas,
        'q': q,
        'estado': estado,
    }


@revisar_permiso('configuraciones_maestras.lista_sucursales')
def lista_sucursales(request):
    return render(request, 'configuraciones_maestras/lista_sucursales.html', _contexto_sucursales(request))


@revisar_permiso('configuraciones_maestras.exportar_sucursales_csv')
def exportar_sucursales_csv(request):
    contexto = _contexto_sucursales(request)
    response, writer = preparar_csv('sucursales.csv', 'Sucursales')
    writer.writerow(['ID', 'Nombre', 'Dirección', 'Teléfono', 'Email', 'Estado'])
    for sucursal in contexto['sucursales']:
        writer.writerow([
            sucursal.id, sucursal.nombre, sucursal.direccion or '',
            sucursal.telefono or '', sucursal.email or '',
            'Activa' if sucursal.activa else 'Inactiva',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_sucursales_pdf')
def exportar_sucursales_pdf(request):
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/sucursales_pdf.html',
        _contexto_sucursales(request),
        'reporte_sucursales.pdf',
    )


@revisar_permiso('configuraciones_maestras.agregar_sucursal')
def agregar_sucursal(request):
    empresa_activa = Empresa.get_empresa_activa()
    if empresa_activa is None:
        messages.warning(request, 'Primero debe crear la empresa activa antes de registrar sucursales.')
        return redirect('lista_empresas')
    if request.method == 'POST':
        form = SucursalForm(request.POST)
        if form.is_valid():
            sucursal = form.save(commit=False)
            sucursal.empresa = empresa_activa
            sucursal.usuario_modifico = request.user if request.user.is_authenticated else None
            sucursal.save()
            empresa_activa.sucursales.add(sucursal)
            messages.success(request, 'Sucursal registrada correctamente.')
            return redirect('lista_sucursales')
    else:
        form = SucursalForm()
    return render(request, 'configuraciones_maestras/agregar_sucursal.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_sucursal')
def editar_sucursal(request, pk):
    sucursal = get_object_or_404(Sucursal, pk=pk)
    if request.method == 'POST':
        form = SucursalForm(request.POST, instance=sucursal)
        if form.is_valid():
            sucursal = form.save(commit=False)
            sucursal.usuario_modifico = request.user if request.user.is_authenticated else None
            sucursal.save()
            messages.success(request, 'Sucursal actualizada correctamente.')
            return redirect('lista_sucursales')
    else:
        form = SucursalForm(instance=sucursal)
    return render(request, 'configuraciones_maestras/editar_sucursal.html', {'form': form, 'sucursal': sucursal})


@revisar_permiso('configuraciones_maestras.detalles_sucursal')
def detalle_sucursal(request, pk):
    """
    Detalle de la sucursal con empleados, cajas, puntos de expedición,
    depósitos y talleres de la sucursal, y una pestaña de actividad.
    """
    sucursal = get_object_or_404(Sucursal, pk=pk)

    perfil = getattr(request.user, 'perfil', None)
    permisos_simplificados = set(perfil.permisos_simplificados()) if perfil else set()

    # --- Empleados ---
    empleados = sucursal.empleados.select_related('cargo', 'departamento').order_by('nombre')
    total_empleados = empleados.count()
    total_activos = empleados.filter(estado=True).count()
    total_inactivos = total_empleados - total_activos

    # --- Cajas operativas ---
    cajas = sucursal.cajas_operativas.select_related('empleado_actual').order_by('nombre')
    total_cajas = cajas.count()
    total_abiertas = cajas.filter(estado='abierta').count()
    saldo_cajas = cajas.filter(estado='abierta').aggregate(s=Sum('saldo_actual'))['s'] or 0

    # --- Puntos de expedición ---
    puntos = sucursal.puntos_expedicion.order_by('nombre')
    total_puntos = puntos.count()
    total_puntos_activos = puntos.filter(activo=True).count()

    # --- Depósitos ---
    depositos = (
        sucursal.deposito_set
        .annotate(
            total_fisico=Sum('stocks__cantidad'),
            total_repuestos=Count('stocks', distinct=True),
        )
        .order_by('nombre')
    )

    # --- Talleres ---
    talleres = sucursal.talleres.select_related('encargado').order_by('nombre')
    total_talleres = talleres.count()
    total_talleres_activos = talleres.filter(activo=True).count()

    # --- Actividad ---
    facturas = sucursal.facturas.select_related('cliente', 'caja').order_by('-fecha_emision')[:5]
    cobros = sucursal.cobros.select_related('factura').order_by('-fecha_hora')[:5]
    pedidos = sucursal.pedidos.select_related('cliente', 'vendedor').order_by('-fecha_pedido')[:5]
    total_facturado = (
        sucursal.facturas.exclude(estado='ANULADA').aggregate(t=Sum('total'))['t'] or 0
    )
    total_saldo_pendiente = (
        sucursal.facturas.exclude(estado='ANULADA').aggregate(t=Sum('saldo_pendiente'))['t'] or 0
    )
    total_cobrado = (
        sucursal.cobros.filter(estado='COBRADO').aggregate(t=Sum('monto'))['t'] or 0
    )
    total_pedidos = sucursal.pedidos.count()

    return render(request, 'configuraciones_maestras/detalle_sucursal.html', {
        'sucursal': sucursal,
        'empresas': sucursal.empresas.all(),
        'usuario_modifico': sucursal.usuario_modifico,
        'empleados': empleados,
        'total_empleados': total_empleados,
        'total_activos': total_activos,
        'total_inactivos': total_inactivos,
        'cajas': cajas,
        'total_cajas': total_cajas,
        'total_abiertas': total_abiertas,
        'total_cerradas': total_cajas - total_abiertas,
        'saldo_cajas': saldo_cajas,
        'puntos': puntos,
        'total_puntos': total_puntos,
        'total_puntos_activos': total_puntos_activos,
        'depositos': depositos,
        'talleres': talleres,
        'total_talleres': total_talleres,
        'total_talleres_activos': total_talleres_activos,
        'facturas': facturas,
        'cobros': cobros,
        'total_facturado': total_facturado,
        'total_saldo_pendiente': total_saldo_pendiente,
        'total_cobrado': total_cobrado,
        'pedidos': pedidos,
        'total_pedidos': total_pedidos,
        'permisos_simplificados': permisos_simplificados,
    })


@revisar_permiso('configuraciones_maestras.eliminar_sucursal')
def eliminar_sucursal(request, pk):
    sucursal = get_object_or_404(Sucursal, pk=pk)
    if request.method == 'POST':
        sucursal.delete()
        messages.success(request, 'Sucursal eliminada correctamente.')
        return redirect('lista_sucursales')
    return render(request, 'configuraciones_maestras/eliminar_sucursal.html', {'sucursal': sucursal})


# CRUD Punto de Expedición
def _contexto_puntos_expedicion(request):
    empresa_activa = Empresa.get_empresa_activa()
    puntos = (
        PuntoExpedicion.objects.filter(empresa=empresa_activa)
        .select_related('sucursal', 'empresa')
        .order_by('nombre')
        if empresa_activa
        else PuntoExpedicion.objects.none()
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    if q:
        puntos = puntos.filter(
            Q(nombre__icontains=q) | Q(timbrado__icontains=q)
            | Q(establecimiento__icontains=q) | Q(punto_expedicion__icontains=q)
            | Q(sucursal__nombre__icontains=q)
        )
    if estado == 'ACTIVO':
        puntos = puntos.filter(activo=True)
    elif estado == 'INACTIVO':
        puntos = puntos.filter(activo=False)

    return {
        'puntos': puntos,
        'empresa_activa': empresa_activa,
        'total_puntos': puntos.count(),
        'total_activos': puntos.filter(activo=True).count(),
        'q': q,
        'estado': estado,
    }


@revisar_permiso('configuraciones_maestras.lista_puntos_expedicion')
def lista_puntos_expedicion(request):
    """Puntos de expedición de la empresa activa y su próximo número."""
    return render(request, 'configuraciones_maestras/lista_puntos_expedicion.html', _contexto_puntos_expedicion(request))


@revisar_permiso('configuraciones_maestras.exportar_puntos_expedicion_csv')
def exportar_puntos_expedicion_csv(request):
    contexto = _contexto_puntos_expedicion(request)
    response, writer = preparar_csv('puntos_expedicion.csv', 'Puntos de expedición')
    writer.writerow([
        'ID', 'Nombre', 'Sucursal', 'Timbrado', 'Establecimiento', 'Punto',
        'Prefijo', 'Próximo número', 'Último emitido', 'Estado', 'Inicio vigencia',
    ])
    for punto in contexto['puntos']:
        writer.writerow([
            punto.id, punto.nombre,
            punto.sucursal.nombre if punto.sucursal else '-',
            punto.timbrado, punto.establecimiento, punto.punto_expedicion,
            punto.prefijo, punto.proximo_numero,
            punto.numero_secuencial_actual if punto.secuencia_actual else '-',
            'Activo' if punto.activo else 'Inactivo',
            punto.inicio_vigencia.isoformat() if punto.inicio_vigencia else '',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_puntos_expedicion_pdf')
def exportar_puntos_expedicion_pdf(request):
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/puntos_expedicion_pdf.html',
        _contexto_puntos_expedicion(request),
        'reporte_puntos_expedicion.pdf',
    )


@revisar_permiso('configuraciones_maestras.detallar_punto_expedicion')
def detalle_punto_expedicion(request, pk):
    """Detalle del punto de expedición y las facturas emitidas desde él."""
    punto = get_object_or_404(
        PuntoExpedicion.objects.select_related('empresa', 'sucursal'), pk=pk
    )
    facturas = punto.facturas.select_related('cliente').order_by('-fecha_emision')[:20]
    return render(request, 'configuraciones_maestras/detalle_punto_expedicion.html', {
        'punto': punto,
        'facturas': facturas,
        'total_facturas': punto.facturas.count(),
    })


@revisar_permiso('configuraciones_maestras.agregar_punto_expedicion')
def agregar_punto_expedicion(request):
    empresa_activa = Empresa.get_empresa_activa()
    if empresa_activa is None:
        messages.warning(request, 'Primero debe crear la empresa activa antes de registrar puntos de expedición.')
        return redirect('lista_empresas')
    if request.method == 'POST':
        form = PuntoExpedicionForm(request.POST)
        if form.is_valid():
            punto = form.save(commit=False)
            punto.empresa = empresa_activa
            punto.save()
            messages.success(
                request,
                f'Punto de expedición registrado. El primer número será {punto.proximo_numero}.'
            )
            return redirect('lista_puntos_expedicion')
    else:
        form = PuntoExpedicionForm()
    return render(request, 'configuraciones_maestras/agregar_punto_expedicion.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_punto_expedicion')
def editar_punto_expedicion(request, pk):
    punto = get_object_or_404(PuntoExpedicion, pk=pk)
    empresa_activa = Empresa.get_empresa_activa()
    if request.method == 'POST':
        form = PuntoExpedicionForm(request.POST, instance=punto)
        if form.is_valid():
            punto = form.save(commit=False)
            punto.empresa = empresa_activa or punto.empresa
            punto.save()
            messages.success(request, 'Punto de expedición actualizado correctamente.')
            return redirect('lista_puntos_expedicion')
    else:
        form = PuntoExpedicionForm(instance=punto)
    return render(request, 'configuraciones_maestras/editar_punto_expedicion.html', {
        'form': form,
        'punto': punto,
    })


@revisar_permiso('configuraciones_maestras.eliminar_punto_expedicion')
def eliminar_punto_expedicion(request, pk):
    punto = get_object_or_404(PuntoExpedicion, pk=pk)
    if request.method == 'POST':
        if punto.facturas.exists():
            messages.error(
                request,
                'No se puede eliminar: el punto de expedición ya emitió facturas.',
            )
            return redirect('lista_puntos_expedicion')
        punto.delete()
        messages.success(request, 'Punto de expedición eliminado correctamente.')
        return redirect('lista_puntos_expedicion')
    return render(request, 'configuraciones_maestras/eliminar_punto_expedicion.html', {'punto': punto})


# Maestro de Cajas operativas por Sucursal (el modelo vive en cobranzas;
# la apertura/cierre/saldos se manejan desde cobranzas, acá solo datos maestros)
def _caja_tiene_movimientos(caja):
    """Una caja con pagos o historial de aperturas/cierres no se puede eliminar."""
    return caja.pagos.exists() or caja.aperturas.exists() or caja.cierres.exists()


def _empleado_del_usuario(user):
    """Resuelve el Empleado asociado al usuario logueado (misma lógica que cobranzas)."""
    return getattr(getattr(user, 'perfil', None), 'empleado', None) or getattr(user, 'empleado', None)


@revisar_permiso('cobranzas.abrir_caja')
@transaction.atomic
def abrir_caja_operativa(request, sucursal_pk, pk):
    """Abre una caja operativa registrando el monto inicial (usa caja.abrir de cobranzas)."""
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    caja = get_object_or_404(CajaOperativa, pk=pk, sucursal=sucursal)
    if caja.estado == 'abierta':
        messages.warning(request, 'La caja ya está abierta.')
        return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    if request.method == 'POST':
        form = AperturaCajaOperativaForm(request.POST)
        if form.is_valid():
            empleado = _empleado_del_usuario(request.user)
            if not empleado:
                messages.error(request, 'No se pudo determinar el empleado asociado a este usuario.')
                return redirect('lista_cajas', sucursal_pk=sucursal.pk)
            caja.abrir(
                empleado=empleado,
                monto_inicial=form.cleaned_data['monto_inicial'],
                observaciones=form.cleaned_data.get('observaciones') or '',
            )
            AperturaCajaOperativa.objects.create(
                caja=caja,
                empleado=empleado,
                monto_inicial=form.cleaned_data['monto_inicial'],
                observaciones=form.cleaned_data.get('observaciones') or '',
            )
            messages.success(request, f'Caja abierta correctamente: {caja.nombre}')
            return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    else:
        form = AperturaCajaOperativaForm()
    return render(request, 'configuraciones_maestras/abrir_caja_operativa.html', {
        'sucursal': sucursal,
        'caja': caja,
        'form': form,
    })


@revisar_permiso('cobranzas.cerrar_caja')
@transaction.atomic
def cerrar_caja_operativa(request, sucursal_pk, pk):
    """Cierra una caja operativa con arqueo (usa caja.cerrar de cobranzas)."""
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    caja = get_object_or_404(CajaOperativa, pk=pk, sucursal=sucursal)
    if caja.estado != 'abierta':
        messages.warning(request, 'La caja ya está cerrada.')
        return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    monto_esperado = caja.saldo_actual
    if request.method == 'POST':
        form = CierreCajaOperativaForm(request.POST)
        if form.is_valid():
            empleado = _empleado_del_usuario(request.user)
            if not empleado:
                messages.error(request, 'No se pudo determinar el empleado asociado a este usuario.')
                return redirect('lista_cajas', sucursal_pk=sucursal.pk)
            monto_real = form.cleaned_data['monto_real']
            caja.cerrar(
                empleado=empleado,
                monto_real=monto_real,
                observaciones=form.cleaned_data.get('observaciones') or '',
            )
            CierreCajaOperativa.objects.create(
                caja=caja,
                empleado=empleado,
                monto_esperado=monto_esperado,
                monto_real=monto_real,
                diferencia=monto_real - monto_esperado,
                observaciones=form.cleaned_data.get('observaciones') or '',
            )
            messages.success(request, f'Caja cerrada correctamente: {caja.nombre}')
            return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    else:
        form = CierreCajaOperativaForm(initial={'monto_real': caja.saldo_actual})
    return render(request, 'configuraciones_maestras/cerrar_caja_operativa.html', {
        'sucursal': sucursal,
        'caja': caja,
        'form': form,
        'monto_esperado': monto_esperado,
    })


def _tiene_permiso_maestras(request, codename):
    """Indica si el usuario tiene un permiso por autenticación directa o por perfil/rol."""
    usuario = request.user
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    if usuario.has_perm(codename):
        return True
    perfil = getattr(usuario, 'perfil', None)
    return bool(perfil and codename in perfil.permisos_asignados())


def _tiene_algun_permiso_maestras(request, *codenames):
    """Equivale a `revisar_permisos_roles`, pero para usar desde las vistas."""
    return any(_tiene_permiso_maestras(request, codename) for codename in codenames)


# El resumen de caja no tiene un permiso propio: sus vistas exigen uno de estos.
PERMISOS_REPORTE_CAJA = (
    'cobranzas.panel_caja',
    'cobranzas.cobrar_pedido',
    'cobranzas.cerrar_caja',
)


def _contexto_cajas(request, sucursal_pk=None):
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk) if sucursal_pk else None
    cajas = (
        sucursal.cajas_operativas.all().order_by('nombre')
        if sucursal
        else CajaOperativa.objects.select_related('sucursal').all().order_by('sucursal__nombre', 'nombre')
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    if q:
        cajas = cajas.filter(Q(nombre__icontains=q) | Q(observaciones__icontains=q))
    if estado == 'ABIERTA':
        cajas = cajas.filter(estado='abierta')
    elif estado == 'CERRADA':
        cajas = cajas.filter(estado='cerrada')

    total_cajas = cajas.count()
    total_abiertas = cajas.filter(estado='abierta').count()
    return {
        'sucursal': sucursal,
        'cajas': cajas,
        'total_cajas': total_cajas,
        'total_abiertas': total_abiertas,
        'total_cerradas': total_cajas - total_abiertas,
        'q': q,
        'estado': estado,
        'puede_analizar_cajas': _tiene_permiso_maestras(request, 'configuraciones_maestras.analisis_cajas'),
    }


@revisar_permiso('configuraciones_maestras.lista_cajas')
def selector_cajas(request):
    """Selector de sucursales para acceder a la vista de cajas por sucursal."""
    empresa_activa = Empresa.get_empresa_activa()
    sucursales = (
        Sucursal.objects.filter(empresa=empresa_activa, activa=True)
        .annotate(total_cajas=Count('cajas_operativas', distinct=True))
        .order_by('nombre')
        if empresa_activa
        else Sucursal.objects.none()
    )
    return render(request, 'configuraciones_maestras/selector_cajas.html', {
        'sucursales': sucursales,
        'total_sucursales': sucursales.count(),
    })


@revisar_permiso('configuraciones_maestras.lista_cajas')
def todas_las_cajas(request):
    """Acceso global a las cajas de todas las sucursales (punto de entrada del menú)."""
    return render(request, 'configuraciones_maestras/todas_las_cajas.html', _contexto_cajas(request))


@revisar_permiso('configuraciones_maestras.lista_cajas')
def lista_cajas(request, sucursal_pk):
    return render(request, 'configuraciones_maestras/lista_cajas.html', _contexto_cajas(request, sucursal_pk))


@revisar_permiso('configuraciones_maestras.analisis_cajas')
def analisis_cajas(request):
    """Centro de análisis de cajas: resúmenes, comparativos y cajas por sucursal.

    Como en los hubs de vehículos y repuestos, entrar aquí no escala privilegios:
    cada tarjeta exige su propio permiso para ser visible.
    """
    resumenes = [
        {
            'nombre': 'Resumen de caja',
            'descripcion': 'Cobros por día, sucursal y empleado en el rango de fechas elegido.',
            'icono': 'bi-cash-coin',
            'url_name': 'reporte_caja',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
        {
            'nombre': 'Resumen de caja (PDF)',
            'descripcion': 'Descarga el resumen por rango de fechas en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_caja_pdf',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
        {
            'nombre': 'Resumen de caja (CSV)',
            'descripcion': 'Descarga el detalle de cobros por rango de fechas en CSV.',
            'icono': 'bi-file-earmark-spreadsheet',
            'url_name': 'exportar_reporte_caja_csv',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
        {
            'nombre': 'Flujo de caja mensual',
            'descripcion': 'Monto cobrado y cantidad de pagos por año y mes.',
            'icono': 'bi-graph-up',
            'url_name': 'reporte_flujo_caja_mensual',
            'permisos': ('cobranzas.panel_caja',),
        },
        {
            'nombre': 'Flujo de caja mensual (PDF)',
            'descripcion': 'Descarga el flujo mensual en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_flujo_caja_mensual_pdf',
            'permisos': ('cobranzas.panel_caja',),
        },
        {
            'nombre': 'Reporte comparativo',
            'descripcion': 'Compara el periodo actual contra el anterior por sucursal y empleado.',
            'icono': 'bi-bar-chart-line',
            'url_name': 'reporte_comparativo',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
        {
            'nombre': 'Comparativo (PDF)',
            'descripcion': 'Descarga el reporte comparativo en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'reporte_comparativo_pdf',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
        {
            'nombre': 'Comparativo (Excel)',
            'descripcion': 'Descarga el reporte comparativo en formato Excel.',
            'icono': 'bi-file-earmark-excel',
            'url_name': 'reporte_comparativo_excel',
            'permisos': PERMISOS_REPORTE_CAJA,
        },
    ]
    accesos = [
        {
            'nombre': 'Cajas por sucursal',
            'descripcion': 'Lista las cajas de una sucursal y permite abrir su detalle.',
            'icono': 'bi-diagram-3',
            'url_name': 'selector_cajas',
            'permisos': ('configuraciones_maestras.lista_cajas',),
        },
    ]

    for seccion in resumenes + accesos:
        seccion['visible'] = _tiene_algun_permiso_maestras(request, *seccion['permisos'])

    return render(request, 'configuraciones_maestras/analisis_cajas.html', {
        'resumenes': [seccion for seccion in resumenes if seccion['visible']],
        'accesos': [seccion for seccion in accesos if seccion['visible']],
        'total_cajas': CajaOperativa.objects.count(),
        'total_abiertas': CajaOperativa.objects.filter(estado='abierta').count(),
        'total_sucursales': Sucursal.objects.filter(cajas_operativas__isnull=False).distinct().count(),
    })


@revisar_permiso('configuraciones_maestras.exportar_cajas_csv')
def exportar_cajas_csv(request, sucursal_pk=None):
    """Exporta las cajas de una sucursal (o todas) con los filtros actuales."""
    contexto = _contexto_cajas(request, sucursal_pk)
    nombre = 'cajas.csv' if sucursal_pk else 'todas_las_cajas.csv'
    titulo = 'Cajas' if sucursal_pk else 'Todas las cajas'
    response, writer = preparar_csv(nombre, titulo)
    writer.writerow([
        'Sucursal', 'Nombre', 'Tipo', 'Estado', 'Saldo inicial', 'Saldo actual',
        'Empleado actual', 'Apertura', 'Cierre',
    ])
    for caja in contexto['cajas']:
        writer.writerow([
            caja.sucursal.nombre if caja.sucursal else '-',
            caja.nombre,
            caja.get_tipo_display(),
            caja.get_estado_display(),
            caja.saldo_inicial,
            caja.saldo_actual,
            str(caja.empleado_actual) if caja.empleado_actual else '-',
            caja.fecha_apertura.strftime('%d/%m/%Y %H:%M') if caja.fecha_apertura else '',
            caja.fecha_cierre.strftime('%d/%m/%Y %H:%M') if caja.fecha_cierre else '',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_cajas_pdf')
def exportar_cajas_pdf(request, sucursal_pk=None):
    """PDF de cajas de una sucursal (o todas) con los filtros actuales."""
    nombre = 'reporte_cajas.pdf' if sucursal_pk else 'reporte_todas_las_cajas.pdf'
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/cajas_pdf.html',
        _contexto_cajas(request, sucursal_pk),
        nombre,
    )


@revisar_permiso('configuraciones_maestras.agregar_caja')
def agregar_caja(request, sucursal_pk):
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    if request.method == 'POST':
        form = CajaForm(request.POST, sucursal=sucursal)
        if form.is_valid():
            caja = form.save(commit=False)
            caja.sucursal = sucursal
            caja.usuario_modifico = request.user if request.user.is_authenticated else None
            caja.save()
            messages.success(request, 'Caja registrada correctamente.')
            return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    else:
        form = CajaForm(sucursal=sucursal)
    return render(request, 'configuraciones_maestras/agregar_caja.html', {'form': form, 'sucursal': sucursal})


@revisar_permiso('configuraciones_maestras.editar_caja')
def editar_caja(request, sucursal_pk, pk):
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    caja = get_object_or_404(CajaOperativa, pk=pk, sucursal=sucursal)
    if caja.estado == 'abierta':
        messages.warning(request, 'No se puede editar una caja abierta. Ciérrela desde Caja (cobranzas) primero.')
        return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    if request.method == 'POST':
        form = CajaForm(request.POST, instance=caja, sucursal=sucursal)
        if form.is_valid():
            caja = form.save(commit=False)
            caja.usuario_modifico = request.user if request.user.is_authenticated else None
            caja.save()
            messages.success(request, 'Caja actualizada correctamente.')
            return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    else:
        form = CajaForm(instance=caja, sucursal=sucursal)
    return render(request, 'configuraciones_maestras/editar_caja.html', {'form': form, 'sucursal': sucursal, 'caja': caja})


@revisar_permiso('configuraciones_maestras.detalles_caja')
def detalle_caja(request, sucursal_pk, pk):
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    caja = get_object_or_404(CajaOperativa, pk=pk, sucursal=sucursal)
    return render(request, 'configuraciones_maestras/detalle_caja.html', {
        'sucursal': sucursal,
        'caja': caja,
        'tiene_movimientos': _caja_tiene_movimientos(caja),
        'puede_ver_resumen_caja': _tiene_algun_permiso_maestras(request, *PERMISOS_REPORTE_CAJA),
        'puede_ver_analisis_movimientos': _tiene_algun_permiso_maestras(request, *PERMISOS_REPORTE_CAJA),
    })


@revisar_permiso('configuraciones_maestras.eliminar_caja')
def eliminar_caja(request, sucursal_pk, pk):
    sucursal = get_object_or_404(Sucursal, pk=sucursal_pk)
    caja = get_object_or_404(CajaOperativa, pk=pk, sucursal=sucursal)
    tiene_movimientos = _caja_tiene_movimientos(caja)
    if request.method == 'POST':
        if caja.estado == 'abierta':
            messages.warning(request, 'No se puede eliminar una caja abierta. Ciérrela desde Caja (cobranzas) primero.')
        elif tiene_movimientos:
            messages.warning(request, 'No se puede eliminar una caja con pagos o historial de aperturas/cierres.')
        else:
            caja.delete()
            messages.success(request, 'Caja eliminada correctamente.')
        return redirect('lista_cajas', sucursal_pk=sucursal.pk)
    return render(request, 'configuraciones_maestras/eliminar_caja.html', {
        'sucursal': sucursal,
        'caja': caja,
        'tiene_movimientos': tiene_movimientos,
    })


# CRUD Proveedor
@revisar_permiso('configuraciones_maestras.agregar_proveedor')
def agregar_proveedor(request):
    proveedor = Proveedor()
    if request.method == 'POST':
        form = ProveedorForm(request.POST)
        formset = ContactoProveedorFormSet(request.POST, instance=proveedor)
        if form.is_valid() and formset.is_valid():
            proveedor = form.save(commit=False)
            proveedor.save()
            contactos = formset.save(commit=False)
            for contacto in contactos:
                contacto.proveedor = proveedor
                contacto.save()
            for contacto in formset.deleted_objects:
                contacto.delete()
            return redirect('lista_proveedores')
    else:
        form = ProveedorForm()
        formset = ContactoProveedorFormSet(instance=proveedor)
    return render(
        request,
        'configuraciones_maestras/agregar_proveedor.html',
        {'form': form, 'contact_formset': formset},
    )

@revisar_permiso('configuraciones_maestras.editar_proveedor')
def editar_proveedor(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if request.method == 'POST':
        form = ProveedorForm(request.POST, instance=proveedor)
        formset = ContactoProveedorFormSet(request.POST, instance=proveedor)
        if form.is_valid() and formset.is_valid():
            proveedor = form.save()
            contactos = formset.save(commit=False)
            for contacto in contactos:
                contacto.proveedor = proveedor
                contacto.save()
            for contacto in formset.deleted_objects:
                contacto.delete()
            return redirect('lista_proveedores')
    else:
        form = ProveedorForm(instance=proveedor)
        formset = ContactoProveedorFormSet(instance=proveedor)
    return render(
        request,
        'configuraciones_maestras/editar_proveedor.html',
        {'form': form, 'proveedor': proveedor, 'contact_formset': formset},
    )

@revisar_permiso('configuraciones_maestras.inactivar_proveedor')
def inactivar_proveedor(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if request.method == 'POST':
        proveedor.inactivar()
        return redirect('lista_proveedores')
    return render(request, 'configuraciones_maestras/inactivar_proveedor.html', {'proveedor': proveedor})

@revisar_permiso('configuraciones_maestras.eliminar_proveedor')
def eliminar_proveedor(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if request.method == 'POST':
        if proveedor.eliminable():
            proveedor.delete()
        else:
            messages.error(request, 'No se puede eliminar este proveedor porque tiene contactos asociados.')
        return redirect('lista_proveedores')
    return render(request, 'configuraciones_maestras/eliminar_proveedor.html', {'proveedor': proveedor})

def _contexto_detalle_proveedor(pk):
    """Contexto compartido por el detalle del proveedor y su ficha PDF."""
    proveedor = get_object_or_404(Proveedor, pk=pk)
    # Relaciones del proveedor para enriquecer el detalle.
    repuestos = Repuesto.objects.filter(proveedor=proveedor).select_related('categoria').order_by('nombre')
    vehiculos = Vehiculo.objects.filter(proveedor=proveedor).select_related('marca', 'modelo').order_by('nombre')
    contactos = proveedor.contactos.all().order_by('nombre')
    facturas_compra = proveedor.facturas_compra.all().order_by('-fecha_factura')[:20]
    facturas_comerciales = proveedor.facturas_comerciales.all().order_by('-fecha')[:20]
    importaciones = proveedor.importacion_set.all().order_by('-id')[:20]
    # Ofrecer una lista de pedidos de abastecimiento existentes para asociación
    pedidos_abastecimiento = Pedido.objects.filter(tipo='abastecimiento').order_by('-fecha_pedido')[:20]

    total_compras = proveedor.facturas_compra.aggregate(t=Sum('monto_total'))['t'] or 0
    total_declarado = proveedor.facturas_comerciales.aggregate(t=Sum('total_declarado'))['t'] or 0
    total_pagado = proveedor.facturas_comerciales.aggregate(t=Sum('monto_pagado'))['t'] or 0
    total_importaciones_costo = proveedor.importacion_set.aggregate(t=Sum('monto_total_costos'))['t'] or 0

    return {
        'proveedor': proveedor,
        'repuestos': repuestos,
        'vehiculos': vehiculos,
        'contactos': contactos,
        'facturas_compra': facturas_compra,
        'facturas_comerciales': facturas_comerciales,
        'importaciones': importaciones,
        'total_repuestos': repuestos.count(),
        'total_vehiculos': vehiculos.count(),
        'total_contactos': contactos.count(),
        'total_facturas': proveedor.facturas_compra.count() + proveedor.facturas_comerciales.count(),
        'total_importaciones': proveedor.importacion_set.count(),
        'total_compras': total_compras,
        'total_declarado': total_declarado,
        'total_pagado': total_pagado,
        'saldo_pendiente': total_declarado - total_pagado,
        'total_importaciones_costo': total_importaciones_costo,
        'ultima_compra': proveedor.facturas_compra.order_by('-fecha_factura').first(),
        'ultima_importacion': proveedor.importacion_set.order_by('-id').first(),
        'pedidos_abastecimiento': pedidos_abastecimiento,
    }


@revisar_permiso('configuraciones_maestras.detallar_proveedor')
@revisar_permiso('configuraciones_maestras.detallar_proveedor')
def detalle_proveedor(request, pk):
    return render(request, 'configuraciones_maestras/detalle_proveedor.html', _contexto_detalle_proveedor(pk))


@revisar_permiso('configuraciones_maestras.exportar_ficha_proveedor_pdf')
def exportar_ficha_proveedor_pdf(request, pk):
    """Exporta la ficha completa del proveedor a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/ficha_proveedor_pdf.html',
        _contexto_detalle_proveedor(pk),
        f'ficha_proveedor_{pk}.pdf',
    )



@revisar_permiso('configuraciones_maestras.registrar_compra')
def comprar_repuesto_proveedor(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if request.method != 'POST':
        return redirect('detalle_proveedor', pk=pk)

    repuesto_ids = request.POST.getlist('repuesto_id')
    cantidades = request.POST.getlist('cantidad')
    precios = request.POST.getlist('precio_unitario')
    pedido_ids = request.POST.getlist('pedido_ids')
    numero_factura = request.POST.get('numero_factura')
    fecha_factura = request.POST.get('fecha_factura')
    observaciones = request.POST.get('observaciones', '').strip()
    factura_file = request.FILES.get('factura')

    if not repuesto_ids:
        messages.error(request, 'Debe seleccionar al menos un repuesto para registrar la compra.')
        return redirect('detalle_proveedor', pk=pk)

    items_data = []
    for index, repuesto_id in enumerate(repuesto_ids):
        if not repuesto_id:
            continue

        try:
            repuesto = Repuesto.objects.get(pk=repuesto_id, proveedor=proveedor)
        except Repuesto.DoesNotExist:
            messages.error(request, f'Repuesto con ID {repuesto_id} no existe para este proveedor.')
            return redirect('detalle_proveedor', pk=pk)

        cantidad = cantidades[index] if index < len(cantidades) else '1'
        precio_unitario = precios[index] if index < len(precios) else ''

        try:
            cantidad = int(cantidad or 1)
        except (ValueError, TypeError):
            cantidad = 1

        if cantidad <= 0:
            messages.error(request, 'La cantidad debe ser mayor que cero.')
            return redirect('detalle_proveedor', pk=pk)

        try:
            precio = Decimal(precio_unitario) if precio_unitario else repuesto.costo_compra or Decimal('0.00')
        except Exception:
            precio = repuesto.costo_compra or Decimal('0.00')

        items_data.append({
            'repuesto': repuesto,
            'cantidad': cantidad,
            'precio_unitario': precio,
        })

    if not items_data:
        messages.error(request, 'Debe agregar al menos un producto válido para registrar la factura.')
        return redirect('detalle_proveedor', pk=pk)

    factura = FacturaCompraProveedor.objects.create(
        proveedor=proveedor,
        numero_factura=numero_factura or None,
        fecha_factura=parse_date(fecha_factura) if fecha_factura else None,
        factura_pdf=factura_file,
        observaciones=observaciones or None,
    )

    for item_data in items_data:
        factura.items.create(
            repuesto=item_data['repuesto'],
            cantidad=item_data['cantidad'],
            precio_unitario=item_data['precio_unitario'],
        )

    factura.calcular_totales()

    pedidos_asociados = 0
    for pedido_id in pedido_ids:
        if not pedido_id:
            continue
        try:
            pedido = Pedido.objects.get(pk=pedido_id)
        except Pedido.DoesNotExist:
            continue

        factura.pedidos.add(pedido)
        pedido.proveedor_compra = proveedor
        if numero_factura:
            pedido.numero_factura = numero_factura
        if fecha_factura:
            pedido.fecha_factura = factura.fecha_factura
        if factura_file:
            pedido.factura_pdf = factura_file
        pedido.save(update_fields=['proveedor_compra', 'numero_factura', 'fecha_factura', 'factura_pdf'])
        pedidos_asociados += 1

    mensaje = f'Factura registrada con {len(items_data)} producto(s).'
    if pedidos_asociados:
        mensaje += f' Asociada a {pedidos_asociados} pedido(s).'
    else:
        mensaje += ' No se asoció a ningún pedido.'

    messages.success(request, mensaje)
    return redirect('detalle_proveedor', pk=pk)

# Listado de proveedores
@revisar_permiso('configuraciones_maestras.listar_proveedores')
def _obtener_proveedores_filtrados(request):
    """Devuelve el queryset filtrado y los filtros aplicados."""
    proveedores = Proveedor.objects.all()

    q = (request.GET.get('q') or request.GET.get('nombre') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    pais = (request.GET.get('pais') or '').strip()
    tipo_persona = (request.GET.get('tipo_persona') or '').strip()

    if q:
        proveedores = proveedores.filter(
            Q(nombre__icontains=q) | Q(razon_social__icontains=q)
            | Q(contacto__icontains=q) | Q(ruc__icontains=q) | Q(tax_id__icontains=q)
        )
    if estado == 'ACTIVO':
        proveedores = proveedores.filter(estado=True)
    elif estado == 'INACTIVO':
        proveedores = proveedores.filter(estado=False)
    if pais:
        proveedores = proveedores.filter(pais__icontains=pais)
    if tipo_persona in ('FISICA', 'JURIDICA'):
        proveedores = proveedores.filter(tipo_persona=tipo_persona)

    return proveedores.order_by('nombre', 'razon_social'), {
        'q': q, 'estado': estado, 'pais': pais, 'tipo_persona': tipo_persona,
    }


@revisar_permiso('configuraciones_maestras.listar_proveedores')
def lista_proveedores(request):
    proveedores, filtros = _obtener_proveedores_filtrados(request)
    paises = (
        Proveedor.objects
        .exclude(pais__isnull=True)
        .exclude(pais='')
        .order_by('pais')
        .values_list('pais', flat=True)
        .distinct()
    )
    return render(request, 'configuraciones_maestras/lista_proveedores.html', {
        'proveedores': proveedores,
        'paises': paises,
        'total_proveedores': proveedores.count(),
        'total_activos': proveedores.filter(estado=True).count(),
        'total_inactivos': proveedores.filter(estado=False).count(),
        'total_con_ruc': proveedores.exclude(ruc='').exclude(ruc__isnull=True).count(),
        'total_juridicos': proveedores.filter(tipo_persona='JURIDICA').count(),
        **filtros,
    })


@revisar_permiso('configuraciones_maestras.exportar_proveedores_csv')
def exportar_proveedores_csv(request):
    """Exporta el resumen de proveedores (con los filtros actuales) a CSV."""
    proveedores, _ = _obtener_proveedores_filtrados(request)

    response, writer = preparar_csv('proveedores.csv', 'Proveedores')
    writer.writerow([
        'ID', 'Nombre/Razón Social', 'Tipo', 'RUC', 'Tax ID', 'País', 'Contacto',
        'Teléfono', 'Email', 'Dirección', 'Banco', 'Estado',
    ])
    for proveedor in proveedores:
        writer.writerow([
            proveedor.id,
            proveedor.razon_social or proveedor.nombre or '',
            proveedor.get_tipo_persona_display(),
            proveedor.ruc or '',
            proveedor.tax_id or '',
            proveedor.pais or '',
            proveedor.contacto or '',
            proveedor.telefono or '',
            proveedor.email or '',
            proveedor.direccion or '',
            proveedor.banco or '',
            'Activo' if proveedor.estado else 'Inactivo',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_proveedores_pdf')
def exportar_proveedores_pdf(request):
    """Exporta el informe de proveedores a PDF."""
    proveedores, filtros = _obtener_proveedores_filtrados(request)
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/proveedores_pdf.html',
        {'proveedores': proveedores, **filtros},
        'reporte_proveedores.pdf',
    )

# CRUD AgenteTransporte
@revisar_permiso('configuraciones_maestras.agregar_agente_transporte')
def agregar_agente_transporte(request):
    if request.method == 'POST':
        form = AgenteTransporteForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_agentes_transporte')
    else:
        form = AgenteTransporteForm()
    return render(request, 'configuraciones_maestras/agregar_agente_transporte.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_agente_transporte')
def editar_agente_transporte(request, pk):
    agente = get_object_or_404(AgenteTransporte, pk=pk)
    if request.method == 'POST':
        form = AgenteTransporteForm(request.POST, instance=agente)
        if form.is_valid():
            form.save()
            return redirect('lista_agentes_transporte')
    else:
        form = AgenteTransporteForm(instance=agente)
    return render(request, 'configuraciones_maestras/editar_agente_transporte.html', {'form': form, 'agente': agente})

@revisar_permiso('configuraciones_maestras.eliminar_agente_transporte')
def eliminar_agente_transporte(request, pk):
    agente = get_object_or_404(AgenteTransporte, pk=pk)
    if request.method == 'POST':
        agente.delete()
        return redirect('lista_agentes_transporte')
    return render(request, 'configuraciones_maestras/eliminar_agente_transporte.html', {'agente': agente})

@revisar_permiso('configuraciones_maestras.detallar_agente_transporte')
def detalle_agente_transporte(request, pk):
    agente = get_object_or_404(AgenteTransporte, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_agente_transporte.html', {'agente': agente})

# Listado de agentes de transporte
@revisar_permiso('configuraciones_maestras.listar_agentes_transporte')
@revisar_permiso('configuraciones_maestras.listar_agentes_transporte')
def _obtener_agentes_filtrados(request):
    """Devuelve los agentes de transporte con los filtros aplicados."""
    agentes = AgenteTransporte.objects.all()

    nombre = (request.GET.get('nombre') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    pais = (request.GET.get('pais') or '').strip()
    tipo_servicio = (request.GET.get('tipo_servicio') or '').strip()

    if nombre:
        agentes = agentes.filter(nombre__icontains=nombre)
    if estado in ('ACTIVO', 'True'):
        agentes = agentes.filter(estado=True)
    elif estado in ('INACTIVO', 'False'):
        agentes = agentes.filter(estado=False)
    if pais:
        agentes = agentes.filter(pais_operacion=pais)
    if tipo_servicio:
        agentes = agentes.filter(tipo_servicio=tipo_servicio)

    return agentes.order_by('nombre'), {
        'nombre': nombre, 'estado': estado, 'pais': pais, 'tipo_servicio': tipo_servicio,
    }


@revisar_permiso('configuraciones_maestras.listar_agentes_transporte')
def lista_agentes_transporte(request):
    agentes, filtros = _obtener_agentes_filtrados(request)
    return render(request, 'configuraciones_maestras/lista_agentes_transporte.html', {
        'agentes': agentes,
        'total_agentes': agentes.count(),
        'total_activos': agentes.filter(estado=True).count(),
        'total_inactivos': agentes.filter(estado=False).count(),
        'total_kr': agentes.filter(pais_operacion='KR').count(),
        'total_py': agentes.filter(pais_operacion='PY').count(),
        **filtros,
    })


@revisar_permiso('configuraciones_maestras.exportar_agentes_transporte_csv')
def exportar_agentes_transporte_csv(request):
    """Exporta el resumen de agentes de transporte (con los filtros actuales) a CSV."""
    agentes, _ = _obtener_agentes_filtrados(request)

    response, writer = preparar_csv('agentes_transporte.csv', 'Agentes de transporte')
    writer.writerow([
        'ID', 'Nombre/Razón Social', 'RUC', 'País', 'Tipo Servicio', 'Especialidad Carga',
        'Registro Autoridad', 'Lugar Operación', 'Contacto', 'Email', 'Teléfono', 'Estado',
    ])
    for agente in agentes:
        writer.writerow([
            agente.id,
            agente.razon_social or agente.nombre,
            agente.ruc or '',
            agente.get_pais_operacion_display() if agente.pais_operacion else '-',
            agente.get_tipo_servicio_display() if agente.tipo_servicio else '-',
            agente.get_tipo_carga_especialidad_display() if agente.tipo_carga_especialidad else '-',
            agente.registro_autoridad or '',
            agente.lugar_operacion or '',
            agente.contacto or '',
            agente.email or '',
            agente.telefono or '',
            'Activo' if agente.estado else 'Inactivo',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_agentes_transporte_pdf')
def exportar_agentes_transporte_pdf(request):
    """Exporta el informe de agentes de transporte a PDF."""
    agentes, filtros = _obtener_agentes_filtrados(request)
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/agentes_transporte_pdf.html',
        {'agentes': agentes, **filtros},
        'reporte_agentes_transporte.pdf',
    )

# CRUD DespachanteAduana
@revisar_permiso('configuraciones_maestras.agregar_despachante_aduana')
def agregar_despachante_aduana(request):
    if request.method == 'POST':
        form = DespachanteAduanaForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_despachantes_aduana')
    else:
        form = DespachanteAduanaForm()
    return render(request, 'configuraciones_maestras/agregar_despachante_aduana.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_despachante_aduana')
def editar_despachante_aduana(request, pk):
    despachante = get_object_or_404(DespachanteAduana, pk=pk)
    if request.method == 'POST':
        form = DespachanteAduanaForm(request.POST, instance=despachante)
        if form.is_valid():
            form.save()
            return redirect('lista_despachantes_aduana')
    else:
        form = DespachanteAduanaForm(instance=despachante)
    return render(request, 'configuraciones_maestras/editar_despachante_aduana.html', {'form': form, 'despachante': despachante})

@revisar_permiso('configuraciones_maestras.eliminar_despachante_aduana')
def eliminar_despachante_aduana(request, pk):
    despachante = get_object_or_404(DespachanteAduana, pk=pk)
    if request.method == 'POST':
        despachante.delete()
        return redirect('lista_despachantes_aduana')
    return render(request, 'configuraciones_maestras/eliminar_despachante_aduana.html', {'despachante': despachante})

@revisar_permiso('configuraciones_maestras.detallar_despachante_aduana')
def detalle_despachante_aduana(request, pk):
    despachante = get_object_or_404(DespachanteAduana, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_despachante_aduana.html', {'despachante': despachante})


# CRUD Moneda
@revisar_permiso('configuraciones_maestras.listar_monedas')
def lista_monedas(request):
    MonedaFacade.ensure_defaults()
    monedas = Moneda.objects.all().order_by('codigo')
    return render(request, 'configuraciones_maestras/lista_monedas.html', {'monedas': monedas})


@revisar_permiso('configuraciones_maestras.agregar_moneda')
def agregar_moneda(request):
    if request.method == 'POST':
        form = MonedaForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_monedas')
    else:
        form = MonedaForm()
    return render(request, 'configuraciones_maestras/agregar_moneda.html', {'form': form})


@revisar_permiso('configuraciones_maestras.editar_moneda')
def editar_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    if request.method == 'POST':
        form = MonedaForm(request.POST, instance=moneda)
        if form.is_valid():
            form.save()
            return redirect('lista_monedas')
    else:
        form = MonedaForm(instance=moneda)
    return render(request, 'configuraciones_maestras/editar_moneda.html', {'form': form, 'moneda': moneda})


@revisar_permiso('configuraciones_maestras.detalle_moneda')
def detalle_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_moneda.html', {'moneda': moneda})


@revisar_permiso('configuraciones_maestras.eliminar_moneda')
def eliminar_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    if request.method == 'POST':
        moneda.delete()
        return redirect('lista_monedas')
    return render(request, 'configuraciones_maestras/eliminar_moneda.html', {'moneda': moneda})

# Listado de despachantes de aduana
@revisar_permiso('configuraciones_maestras.listar_despachantes_aduana')
def lista_despachantes_aduana(request):
    despachantes = DespachanteAduana.objects.all()
    return render(request, 'configuraciones_maestras/lista_despachantes_aduana.html', {'despachantes': despachantes})

# CRUD Despachante
@revisar_permiso('configuraciones_maestras.agregar_despachante')
def agregar_despachante(request):
    if request.method == 'POST':
        form = DespachanteForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Despachante creado exitosamente.')
            return redirect('lista_despachantes')
    else:
        form = DespachanteForm()
    return render(request, 'configuraciones_maestras/agregar_despachante.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_despachante')
def editar_despachante(request, pk):
    despachante = get_object_or_404(Despachante, pk=pk)
    if request.method == 'POST':
        form = DespachanteForm(request.POST, instance=despachante)
        if form.is_valid():
            form.save()
            messages.success(request, 'Despachante actualizado exitosamente.')
            return redirect('lista_despachantes')
    else:
        form = DespachanteForm(instance=despachante)
    return render(request, 'configuraciones_maestras/editar_despachante.html', {'form': form, 'despachante': despachante})

@revisar_permiso('configuraciones_maestras.eliminar_despachante')
def eliminar_despachante(request, pk):
    despachante = get_object_or_404(Despachante, pk=pk)
    if request.method == 'POST':
        despachante.delete()
        messages.success(request, 'Despachante eliminado exitosamente.')
        return redirect('lista_despachantes')
    return render(request, 'configuraciones_maestras/eliminar_despachante.html', {'despachante': despachante})

@revisar_permiso('configuraciones_maestras.detallar_despachante')
def detalle_despachante(request, pk):
    despachante = get_object_or_404(Despachante, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_despachante.html', {'despachante': despachante})

@revisar_permiso('configuraciones_maestras.listar_despachantes')
def _obtener_despachantes_filtrados(request):
    """Devuelve el queryset filtrado y los filtros aplicados."""
    despachantes = Despachante.objects.all()

    nombre = (request.GET.get('nombre') or '').strip()
    pais = (request.GET.get('pais') or '').strip()
    estado = (request.GET.get('estado') or '').strip()

    if nombre:
        despachantes = despachantes.filter(nombre_razon_social__icontains=nombre)
    if pais:
        despachantes = despachantes.filter(pais_codigo=pais)
    if estado == 'ACTIVO':
        despachantes = despachantes.filter(es_activo=True)
    elif estado == 'INACTIVO':
        despachantes = despachantes.filter(es_activo=False)

    return despachantes.order_by('nombre_razon_social'), {
        'nombre': nombre, 'pais': pais, 'estado': estado,
    }


@revisar_permiso('configuraciones_maestras.listar_despachantes')
def lista_despachantes(request):
    despachantes, filtros = _obtener_despachantes_filtrados(request)
    return render(request, 'configuraciones_maestras/lista_despachantes.html', {
        'despachantes': despachantes,
        'total_despachantes': despachantes.count(),
        'total_activos': despachantes.filter(es_activo=True).count(),
        'total_inactivos': despachantes.filter(es_activo=False).count(),
        'total_py': despachantes.filter(pais_codigo='PY').count(),
        'total_kr': despachantes.filter(pais_codigo='KR').count(),
        **filtros,
    })


@revisar_permiso('configuraciones_maestras.exportar_despachantes_csv')
def exportar_despachantes_csv(request):
    """Exporta el resumen de despachantes (con los filtros actuales) a CSV."""
    despachantes, _ = _obtener_despachantes_filtrados(request)

    response, writer = preparar_csv('despachantes.csv', 'Despachantes')
    writer.writerow([
        'ID', 'Nombre/Razón Social', 'País', 'RUC/BRN', 'Tipo Representación',
        'Sistema', 'Vencimiento Mandato', 'Email', 'Estado',
    ])
    for despachante in despachantes:
        writer.writerow([
            despachante.id,
            despachante.nombre_razon_social,
            despachante.get_pais_codigo_display(),
            despachante.ruc_o_brn or '',
            despachante.get_tipo_representacion_display(),
            despachante.get_sistema_gestion_display() if despachante.sistema_gestion else '-',
            despachante.fecha_vencimiento_mandato.isoformat() if despachante.fecha_vencimiento_mandato else '',
            despachante.contacto_email or '',
            'Activo' if despachante.es_activo else 'Inactivo',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_despachantes_pdf')
def exportar_despachantes_pdf(request):
    """Exporta el informe de despachantes a PDF."""
    despachantes, filtros = _obtener_despachantes_filtrados(request)
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/despachantes_pdf.html',
        {'despachantes': despachantes, **filtros},
        'reporte_despachantes.pdf',
    )

# CRUD TasaCambio
@revisar_permiso('configuraciones_maestras.agregar_tasa_cambio')
def agregar_tasa_cambio(request):
    if request.method == 'POST':
        form = TasaCambioForm(request.POST)
        if form.is_valid():
            tasa = form.save(commit=False)
            tasa.usuario_creo = request.user
            tasa.save()
            return redirect('lista_tasas_cambio')
    else:
        form = TasaCambioForm()
    return render(request, 'configuraciones_maestras/agregar_tasa_cambio.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_tasa_cambio')
def editar_tasa_cambio(request, pk):
    tasa = get_object_or_404(TasaCambio, pk=pk)
    if request.method == 'POST':
        form = TasaCambioForm(request.POST, instance=tasa)
        if form.is_valid():
            form.save()
            return redirect('lista_tasas_cambio')
    else:
        form = TasaCambioForm(instance=tasa)
    return render(request, 'configuraciones_maestras/editar_tasa_cambio.html', {'form': form, 'tasa': tasa})

@revisar_permiso('configuraciones_maestras.eliminar_tasa_cambio')
def eliminar_tasa_cambio(request, pk):
    tasa = get_object_or_404(TasaCambio, pk=pk)
    if request.method == 'POST':
        tasa.delete()
        return redirect('lista_tasas_cambio')
    return render(request, 'configuraciones_maestras/eliminar_tasa_cambio.html', {'tasa': tasa})

@revisar_permiso('configuraciones_maestras.detallar_tasa_cambio')
def detalle_tasa_cambio(request, pk):
    tasa = get_object_or_404(TasaCambio, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_tasa_cambio.html', {'tasa': tasa})

# Listado de tasas de cambio
@revisar_permiso('configuraciones_maestras.listar_tasas_cambio')
def lista_tasas_cambio(request):
    tasas = TasaCambio.objects.all()
    tasa_actual = TasaCambioFacade.obtener_tasa_actual()
    existe_tasa_hoy = TasaCambioFacade.existe_tasa_para_hoy()
    return render(request, 'configuraciones_maestras/lista_tasas_cambio.html', {
        'tasas': tasas,
        'tasa_actual': tasa_actual,
        'existe_tasa_hoy': existe_tasa_hoy
    })

@revisar_permiso('configuraciones_maestras.listar_monedas')
def lista_monedas(request):
    monedas = Moneda.objects.all()
    return render(request, 'configuraciones_maestras/lista_monedas.html', {'monedas': monedas})

@revisar_permiso('configuraciones_maestras.agregar_moneda')
def agregar_moneda(request):
    if request.method == 'POST':
        form = MonedaForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Moneda creada correctamente.')
            return redirect('lista_monedas')
    else:
        form = MonedaForm()
    return render(request, 'configuraciones_maestras/agregar_moneda.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_moneda')
def editar_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    if request.method == 'POST':
        form = MonedaForm(request.POST, instance=moneda)
        if form.is_valid():
            form.save()
            messages.success(request, 'Moneda actualizada correctamente.')
            return redirect('lista_monedas')
    else:
        form = MonedaForm(instance=moneda)
    return render(request, 'configuraciones_maestras/editar_moneda.html', {'form': form, 'moneda': moneda})

@revisar_permiso('configuraciones_maestras.eliminar_moneda')
def eliminar_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    if request.method == 'POST':
        moneda.delete()
        messages.success(request, 'Moneda eliminada correctamente.')
        return redirect('lista_monedas')
    return render(request, 'configuraciones_maestras/eliminar_moneda.html', {'moneda': moneda})

@revisar_permiso('configuraciones_maestras.detallar_moneda')
def detalle_moneda(request, pk):
    moneda = get_object_or_404(Moneda, pk=pk)
    return render(request, 'configuraciones_maestras/detalle_moneda.html', {'moneda': moneda})

# --------------------------------------------------------------------------
# Vista de Departamentos
# --------------------------------------------------------------------------

def _obtener_departamentos_filtrados(request):
    """Devuelve los departamentos de la empresa activa con los filtros aplicados."""
    empresa_activa = Empresa.get_empresa_activa()
    departamentos = (
        Departamento.objects
        .filter(empresa=empresa_activa)
        .select_related('empresa')
        .annotate(total_cargos=Count('cargos', distinct=True))
        if empresa_activa
        else Departamento.objects.none()
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()

    if q:
        departamentos = departamentos.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q))
    if estado == 'ACTIVO':
        departamentos = departamentos.filter(estado=True)
    elif estado == 'INACTIVO':
        departamentos = departamentos.filter(estado=False)

    return departamentos.order_by('nombre'), {'q': q, 'estado': estado}


@revisar_permiso('configuraciones_maestras.listar_departamentos')
def lista_departamentos(request):
    departamentos, filtros = _obtener_departamentos_filtrados(request)
    return render(request, 'configuraciones_maestras/lista_departamentos.html', {
        'departamentos': departamentos,
        'total_departamentos': departamentos.count(),
        'total_activos': departamentos.filter(estado=True).count(),
        'total_inactivos': departamentos.filter(estado=False).count(),
        **filtros,
    })


@revisar_permiso('configuraciones_maestras.exportar_departamentos_csv')
def exportar_departamentos_csv(request):
    """Exporta el resumen de dependencias (con los filtros actuales) a CSV."""
    departamentos, _ = _obtener_departamentos_filtrados(request)

    response, writer = preparar_csv('departamentos.csv', 'Departamentos')
    writer.writerow(['ID', 'Nombre', 'Descripción', 'Empresa', 'Estado', '# Cargos'])
    for departamento in departamentos:
        writer.writerow([
            departamento.id,
            departamento.nombre,
            departamento.descripcion or '',
            departamento.empresa.nombre if departamento.empresa else '-',
            'Activo' if departamento.estado else 'Inactivo',
            departamento.total_cargos,
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_departamentos_pdf')
def exportar_departamentos_pdf(request):
    """Exporta el informe de dependencias a PDF."""
    departamentos, filtros = _obtener_departamentos_filtrados(request)
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/departamentos_pdf.html',
        {'departamentos': departamentos, **filtros},
        'reporte_departamentos.pdf',
    )

@revisar_permiso('configuraciones_maestras.agregar_departamento')
def agregar_departamento(request):
    empresa_activa = Empresa.get_empresa_activa()
    if empresa_activa is None:
        messages.warning(request, 'Primero debe crear la empresa activa antes de registrar dependencias.')
        return redirect('lista_empresas')
    if request.method == 'POST':
        form = DepartamentoForm(request.POST)
        if form.is_valid():
            departamento = form.save(commit=False)
            departamento.empresa = empresa_activa
            departamento.save()
            return redirect('lista_departamentos')
    else:
        form = DepartamentoForm()
    return render(request, 'configuraciones_maestras/agregar_departamento.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_departamento')
def editar_departamento(request, pk):
    departamento = get_object_or_404(Departamento, pk=pk)
    if request.method == 'POST':
        form = DepartamentoForm(request.POST, instance=departamento)
        if form.is_valid():
            if not departamento.editable():
                messages.error(request, 'No se puede editar este departamento porque tiene cargos asociados que no son eliminables.')
                return redirect('lista_departamentos')
            form.save()
            return redirect('lista_departamentos')
    else:
        form = DepartamentoForm(instance=departamento)
    return render(request, 'configuraciones_maestras/editar_departamento.html', {'form': form, 'departamento': departamento})

@revisar_permiso('configuraciones_maestras.eliminar_departamento')
def eliminar_departamento(request, pk):
    departamento = get_object_or_404(Departamento, pk=pk)
    if request.method == 'POST':
        if departamento.eliminable():
            departamento.delete()
        else:
            messages.error(request, 'No se puede eliminar este departamento porque tiene empleados asociados.')
        return redirect('lista_departamentos')
    return render(request, 'configuraciones_maestras/eliminar_departamento.html', {'departamento': departamento})

@revisar_permiso('configuraciones_maestras.detallar_departamento')
def detalle_departamento(request, pk):
    departamento = get_object_or_404(Departamento, pk=pk)
    cargos = departamento.cargos.select_related('departamento').order_by('nombre')
    return render(request, 'configuraciones_maestras/detalle_departamento.html', {
        'departamento': departamento,
        'cargos': cargos,
        'total_cargos': cargos.count(),
    })

#desactivar departamento
@revisar_permiso('configuraciones_maestras.inactivar_departamento')
def inactivar_departamento(request, pk):
    departamento = get_object_or_404(Departamento, pk=pk)
    if request.method == 'POST':
        if not departamento.inactivable():
            messages.error(request, 'No se puede inactivar este departamento porque tiene cargos asociados que no son eliminables.')
            return redirect('lista_departamentos')
        departamento.inactivar()
        return redirect('lista_departamentos')
    return render(request, 'configuraciones_maestras/inactivar_departamento.html', {'departamento': departamento})

# activar departamento
@revisar_permiso('configuraciones_maestras.activar_departamento')
def activar_departamento(request, pk):
    departamento = get_object_or_404(Departamento, pk=pk)
    if request.method == 'POST':
        if not departamento.activable():
            messages.error(request, 'No se puede activar este departamento porque tiene cargos asociados que no son eliminables.')
            return redirect('lista_departamentos')
        departamento.activar()
        return redirect('lista_departamentos')
    return render(request, 'configuraciones_maestras/activar_departamento.html', {'departamento': departamento})


# --------------------------------------------------------------------------
# Vista de Cargos
# --------------------------------------------------------------------------

def _obtener_cargos_filtrados(request):
    """Devuelve los cargos con los filtros aplicados y conteos anotados."""
    cargos = (
        Cargo.objects
        .select_related('departamento')
        .annotate(
            total_empleados=Count('empleados', distinct=True),
            total_roles=Count('roles', distinct=True),
        )
    )

    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    departamento_id = (request.GET.get('departamento_id') or '').strip()

    if q:
        cargos = cargos.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q))
    if estado == 'ACTIVO':
        cargos = cargos.filter(estado=True)
    elif estado == 'INACTIVO':
        cargos = cargos.filter(estado=False)
    if departamento_id:
        cargos = cargos.filter(departamento_id=departamento_id)

    return cargos.order_by('nombre'), {'q': q, 'estado': estado, 'departamento_id': departamento_id}


@revisar_permiso('configuraciones_maestras.listar_cargos')
def lista_cargos(request):
    cargos, filtros = _obtener_cargos_filtrados(request)
    empresa_activa = Empresa.get_empresa_activa()
    departamentos = (
        Departamento.objects.filter(empresa=empresa_activa).order_by('nombre')
        if empresa_activa
        else Departamento.objects.none()
    )
    return render(request, 'configuraciones_maestras/lista_cargos.html', {
        'cargos': cargos,
        'departamentos': departamentos,
        'total_cargos': cargos.count(),
        'total_activos': cargos.filter(estado=True).count(),
        'total_inactivos': cargos.filter(estado=False).count(),
        'total_empleados': Empleado.objects.filter(cargo__in=cargos).count(),
        **filtros,
    })


@revisar_permiso('configuraciones_maestras.exportar_cargos_csv')
def exportar_cargos_csv(request):
    """Exporta el resumen de cargos (con los filtros actuales) a CSV."""
    cargos, _ = _obtener_cargos_filtrados(request)

    response, writer = preparar_csv('cargos.csv', 'Cargos')
    writer.writerow(['ID', 'Nombre', 'Departamento', 'Vacantes', 'Salario', 'Estado', '# Empleados', 'Roles'])
    for cargo in cargos:
        writer.writerow([
            cargo.id,
            cargo.nombre,
            cargo.departamento.nombre if cargo.departamento else '-',
            cargo.vacantes,
            cargo.salario or '',
            'Activo' if cargo.estado else 'Inactivo',
            cargo.total_empleados,
            ', '.join(rol.nombre for rol in cargo.roles.all()) or '-',
        ])
    return response


@revisar_permiso('configuraciones_maestras.exportar_cargos_pdf')
def exportar_cargos_pdf(request):
    """Exporta el informe de cargos a PDF."""
    cargos, filtros = _obtener_cargos_filtrados(request)
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/cargos_pdf.html',
        {'cargos': cargos, **filtros},
        'reporte_cargos.pdf',
    )

@revisar_permiso('configuraciones_maestras.agregar_cargo')
def agregar_cargo(request):
    if request.method == 'POST':
        form = CargoForm(request.POST)
        if form.is_valid():
            cargo = form.save(commit=False)
            cargo.save()
            cargo.roles.set(form.cleaned_data.get('roles', []))
            return redirect('lista_cargos')
    else:
        form = CargoForm()
    return render(request, 'configuraciones_maestras/agregar_cargo.html', {'form': form})

@revisar_permiso('configuraciones_maestras.editar_cargo')
def editar_cargo(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    if request.method == 'POST':
        form = CargoForm(request.POST, instance=cargo)
        if form.is_valid():
            if not cargo.editable():
                messages.error(request, 'No se puede editar este cargo porque tiene empleados asociados que no son eliminables.')
                return redirect('lista_cargos')
            cargo = form.save(commit=False)
            cargo.save()
            cargo.roles.set(form.cleaned_data.get('roles', []))
            return redirect('lista_cargos')
    else:
        form = CargoForm(instance=cargo)
    return render(request, 'configuraciones_maestras/editar_cargo.html', {'form': form, 'cargo': cargo})

@revisar_permiso('configuraciones_maestras.eliminar_cargo')
def eliminar_cargo(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    eliminable = cargo.eliminable()
    if request.method == 'POST':
        if eliminable:
            cargo.delete()
            return redirect('lista_cargos')
        messages.error(request, 'No se puede eliminar este cargo porque tiene empleados asociados.')
    return render(request, 'configuraciones_maestras/eliminar_cargo.html', {'cargo': cargo, 'eliminable': eliminable})

@revisar_permiso('configuraciones_maestras.detallar_cargo')
def detalle_cargo(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    empleados = cargo.empleados.select_related('departamento', 'sucursal').order_by('nombre')
    return render(request, 'configuraciones_maestras/detalle_cargo.html', {
        'cargo': cargo,
        'empleados': empleados,
        'total_empleados': empleados.count(),
    })

# activar cargo
@revisar_permiso('configuraciones_maestras.activar_cargo')
def activar_cargo(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    if request.method == 'POST':
        if not cargo.activable():
            messages.error(request, 'No se puede activar este cargo porque tiene empleados asociados que no son eliminables.')
            return redirect('lista_cargos')
        cargo.activar()
        return redirect('lista_cargos')
    return render(request, 'configuraciones_maestras/activar_cargo.html', {'cargo': cargo})

# desactivar cargo
@revisar_permiso('configuraciones_maestras.inactivar_cargo')
def inactivar_cargo(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    if request.method == 'POST':
        if not cargo.inactivable():
            messages.error(request, 'No se puede inactivar este cargo porque tiene empleados asociados que no son eliminables.')
            return redirect('lista_cargos')
        cargo.inactivar()
        return redirect('lista_cargos')
    return render(request, 'configuraciones_maestras/inactivar_cargo.html', {'cargo': cargo})


permisos_iniciales_configuraciones_maestras = [
        # empresas
        {
            'codename': 'configuraciones_maestras.lista_empresas',
            'nombre': 'Listar Empresas',
            'descripcion': 'Permite ver la lista de Empresas registradas.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.agregar_empresa',
            'nombre': 'Agregar Empresa',
            'descripcion': 'Permite registrar nuevas Empresas.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_empresa',
            'nombre': 'Editar Empresa',
            'descripcion': 'Permite editar los datos de Empresas existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detalles_empresa',
            'nombre': 'Detalles de Empresa',
            'descripcion': 'Permite ver los detalles de una Empresa.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_empresa',
            'nombre': 'Eliminar Empresa',
            'descripcion': 'Permite eliminar Empresas del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        # proveedores
        {
            'codename': 'configuraciones_maestras.agregar_proveedor',
            'nombre': 'Agregar Proveedor',
            'descripcion': 'Permite registrar nuevos Proveedores.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_proveedor',
            'nombre': 'Editar Proveedor',
            'descripcion': 'Permite editar los datos de Proveedores existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_proveedor',
            'nombre': 'Eliminar Proveedor',
            'descripcion': 'Permite eliminar Proveedores del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.inactivar_proveedor',
            'nombre': 'Inactivar Proveedor',
            'descripcion': 'Permite inactivar Proveedores del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_proveedores',
            'nombre': 'Listar Proveedores',
            'descripcion': 'Permite ver la lista de Proveedores registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_proveedores_csv',
            'nombre': 'Exportar Proveedores a CSV',
            'descripcion': 'Permite descargar el resumen de proveedores en CSV.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_proveedores_pdf',
            'nombre': 'Exportar Proveedores a PDF',
            'descripcion': 'Permite descargar el informe de proveedores en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_proveedor',
            'nombre': 'Detalle de Proveedor',
            'descripcion': 'Permite ver el detalle de un Proveedor.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_ficha_proveedor_pdf',
            'nombre': 'Exportar Ficha de Proveedor a PDF',
            'descripcion': 'Permite descargar la ficha completa de un proveedor en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        # agentes de transporte
        {
            'codename': 'configuraciones_maestras.agregar_agente_transporte',
            'nombre': 'Agregar Agente de Transporte',
            'descripcion': 'Permite registrar nuevos Agentes de Transporte.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_agente_transporte',
            'nombre': 'Editar Agente de Transporte',
            'descripcion': 'Permite editar los datos de Agentes de Transporte existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_agente_transporte',
            'nombre': 'Eliminar Agente de Transporte',
            'descripcion': 'Permite eliminar Agentes de Transporte del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_agentes_transporte',
            'nombre': 'Listar Agentes de Transporte',
            'descripcion': 'Permite ver la lista de Agentes de Transporte registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_agentes_transporte_csv',
            'nombre': 'Exportar Agentes de Transporte a CSV',
            'descripcion': 'Permite descargar el resumen de agentes de transporte en CSV.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_agentes_transporte_pdf',
            'nombre': 'Exportar Agentes de Transporte a PDF',
            'descripcion': 'Permite descargar el informe de agentes de transporte en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_agente_transporte',
            'nombre': 'Detalle de Agente de Transporte',
            'descripcion': 'Permite ver el detalle de un Agente de Transporte.',
            'sector': 'Configuraciones Maestras'
        },
        # despachantes de aduana
        {
            'codename': 'configuraciones_maestras.agregar_despachante_aduana',
            'nombre': 'Agregar Despachante de Aduana',
            'descripcion': 'Permite registrar nuevos Despachantes de Aduana.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_despachante_aduana',
            'nombre': 'Editar Despachante de Aduana',
            'descripcion': 'Permite editar los datos de Despachantes de Aduana existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_despachante_aduana',
            'nombre': 'Eliminar Despachante de Aduana',
            'descripcion': 'Permite eliminar Despachantes de Aduana del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_despachantes_aduana',
            'nombre': 'Listar Despachantes de Aduana',
            'descripcion': 'Permite ver la lista de Despachantes de Aduana registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_despachante_aduana',
            'nombre': 'Detalle de Despachante de Aduana',
            'descripcion': 'Permite ver el detalle de un Despachante de Aduana.',
            'sector': 'Configuraciones Maestras'
        },
        # tasas de cambio
        {
            'codename': 'configuraciones_maestras.agregar_tasa_cambio',
            'nombre': 'Agregar Tasa de Cambio',
            'descripcion': 'Permite registrar nuevas Tasas de Cambio.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_tasa_cambio',
            'nombre': 'Editar Tasa de Cambio',
            'descripcion': 'Permite editar los datos de Tasas de Cambio existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_tasa_cambio',
            'nombre': 'Eliminar Tasa de Cambio',
            'descripcion': 'Permite eliminar Tasas de Cambio del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_tasas_cambio',
            'nombre': 'Listar Tasas de Cambio',
            'descripcion': 'Permite ver la lista de Tasas de Cambio registradas.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_tasa_cambio',
            'nombre': 'Detalle de Tasa de Cambio',
            'descripcion': 'Permite ver el detalle de una Tasa de Cambio.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.agregar_departamento',
            'nombre': 'Agregar Departamento',
            'descripcion': 'Permite registrar nuevos Departamentos.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_departamento',
            'nombre': 'Editar Departamento',
            'descripcion': 'Permite editar los datos de Departamentos existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_departamento',
            'nombre': 'Eliminar Departamento',
            'descripcion': 'Permite eliminar Departamentos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.inactivar_departamento',
            'nombre': 'Inactivar Departamento',
            'descripcion': 'Permite inactivar Departamentos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.activar_departamento',
            'nombre': 'Activar Departamento',
            'descripcion': 'Permite activar Departamentos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_departamentos',
            'nombre': 'Listar Departamentos',
            'descripcion': 'Permite ver la lista de Departamentos registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_departamentos_csv',
            'nombre': 'Exportar Departamentos a CSV',
            'descripcion': 'Permite descargar el resumen de dependencias en CSV.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_departamentos_pdf',
            'nombre': 'Exportar Departamentos a PDF',
            'descripcion': 'Permite descargar el informe de dependencias en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_departamento',
            'nombre': 'Detalle de Departamento',
            'descripcion': 'Permite ver el detalle de un Departamento.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.agregar_cargo',
            'nombre': 'Agregar Cargo',
            'descripcion': 'Permite registrar nuevos Cargos.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_cargo',
            'nombre': 'Editar Cargo',
            'descripcion': 'Permite editar los datos de Cargos existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_cargo',
            'nombre': 'Eliminar Cargo',
            'descripcion': 'Permite eliminar Cargos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.inactivar_cargo',
            'nombre': 'Inactivar Cargo',
            'descripcion': 'Permite inactivar Cargos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.activar_cargo',
            'nombre': 'Activar Cargo',
            'descripcion': 'Permite activar Cargos del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_cargos',
            'nombre': 'Listar Cargos',
            'descripcion': 'Permite ver la lista de Cargos registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_cargos_csv',
            'nombre': 'Exportar Cargos a CSV',
            'descripcion': 'Permite descargar el resumen de cargos en CSV.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_cargos_pdf',
            'nombre': 'Exportar Cargos a PDF',
            'descripcion': 'Permite descargar el informe de cargos en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_cargo',
            'nombre': 'Detalle de Cargo',
            'descripcion': 'Permite ver el detalle de un Cargo.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.registrar_compra',
            'nombre': 'Registrar Compra',
            'descripcion': 'Permite registrar nuevas compras en el sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.agregar_despachante',
            'nombre': 'Agregar Despachante',
            'descripcion': 'Permite registrar nuevos despachantes en el sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_despachante',
            'nombre': 'Editar Despachante',
            'descripcion': 'Permite editar los datos de despachantes existentes.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.eliminar_despachante',
            'nombre': 'Eliminar Despachante',
            'descripcion': 'Permite eliminar despachantes del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.detallar_despachante',
            'nombre': 'Detalle de Despachante',
            'descripcion': 'Permite ver el detalle de un Despachante.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_despachantes',
            'nombre': 'Listar Despachantes',
            'descripcion': 'Permite ver la lista de Despachantes registrados.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_despachantes_csv',
            'nombre': 'Exportar Despachantes a CSV',
            'descripcion': 'Permite descargar el resumen de despachantes en CSV.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.exportar_despachantes_pdf',
            'nombre': 'Exportar Despachantes a PDF',
            'descripcion': 'Permite descargar el informe de despachantes en PDF.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.listar_monedas',
            'nombre': 'Listar Monedas',
            'descripcion': 'Permite ver la lista de Monedas registradas.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.agregar_moneda',
            'nombre': 'Agregar Moneda',
            'descripcion': 'Permite registrar nuevas monedas en el sistema.',
            'sector': 'Configuraciones Maestras'
        }
        ,
        {
            'codename': 'configuraciones_maestras.eliminar_moneda',
            'nombre': 'Eliminar Moneda',
            'descripcion': 'Permite eliminar monedas del sistema.',
            'sector': 'Configuraciones Maestras'
        },
        {
            'codename': 'configuraciones_maestras.editar_moneda',
            'nombre': 'Editar Moneda',
            'descripcion': 'Permite editar los datos de monedas existentes.',
            'sector': 'Configuraciones Maestras'
        }
        ,
        {
            'codename': 'configuraciones_maestras.detallar_moneda',
            'nombre': 'Detalle de Moneda',
            'descripcion': 'Permite ver el detalle de una Moneda.',
            'sector': 'Configuraciones Maestras'
        },
        # Informes
        {
            'codename': 'configuraciones_maestras.reporte_empresa',
            'nombre': 'Informe de Estado de la Empresa',
            'descripcion': 'Permite ver el informe de estado de la empresa (clientes, sucursales, empleados, vehículos, pedidos y facturas).',
            'sector': 'Configuraciones Maestras'
        }

    ]


# --------------------------------------------------------------------------
# Informe de estado de la empresa (A8)
# --------------------------------------------------------------------------

def _fecha_del_reporte(valor_raw):
    """Parsea una fecha del GET; devuelve None si está vacía o es inválida."""
    if valor_raw:
        try:
            return parse_date(valor_raw)
        except ValueError:
            pass
    return None


def _contexto_reporte_empresa(request):
    """Contexto compartido por el informe de empresa y su PDF."""
    fecha_inicio = _fecha_del_reporte(request.GET.get('fecha_inicio'))
    fecha_hasta = _fecha_del_reporte(request.GET.get('fecha_hasta'))

    pedidos = Pedido.objects.all()
    if fecha_inicio:
        pedidos = pedidos.filter(fecha_pedido__date__gte=fecha_inicio)
    if fecha_hasta:
        pedidos = pedidos.filter(fecha_pedido__date__lte=fecha_hasta)

    facturas = Factura.objects.all()
    if fecha_inicio:
        facturas = facturas.filter(fecha_emision__date__gte=fecha_inicio)
    if fecha_hasta:
        facturas = facturas.filter(fecha_emision__date__lte=fecha_hasta)

    cobros = Cobro.objects.filter(estado='COBRADO')

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'total_clientes': ClientePedido.objects.count(),
        'total_sucursales': Sucursal.objects.count(),
        'total_empleados': Empleado.objects.count(),
        'empleados_activos': Empleado.objects.filter(estado=True).count(),
        'total_vehiculos': Vehiculo.objects.count(),
        'total_pedidos': pedidos.count(),
        'total_facturas': facturas.count(),
        'total_facturado': facturas.aggregate(t=Sum('total'))['t'] or 0,
        'total_cobros': cobros.count(),
        'monto_cobrado': cobros.aggregate(t=Sum('monto'))['t'] or 0,
        'pedidos_recientes': pedidos.order_by('-fecha_pedido')[:5],
        'facturas_recientes': facturas.select_related('cliente', 'caja').order_by('-fecha_emision')[:5],
    }


@revisar_permiso('configuraciones_maestras.reporte_empresa')
def reporte_empresa(request):
    """
    Informe de estado de la empresa: resumen de clientes, pedidos,
    facturas, cobros, empleados, sucursales y vehículos. El rango de fechas
    (fecha_inicio/fecha_hasta) filtra pedidos y facturas.
    """
    return render(request, 'configuraciones_maestras/reporte_empresa.html', _contexto_reporte_empresa(request))


@revisar_permiso('configuraciones_maestras.reporte_empresa')
def exportar_reporte_empresa_pdf(request):
    """Exporta el informe de estado de la empresa a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'configuraciones_maestras/reporte_empresa_pdf.html',
        _contexto_reporte_empresa(request),
        'reporte_empresa.pdf',
    )


@revisar_permiso('configuraciones_maestras.reporte_empresa')
def exportar_reporte_empresa_csv(request):
    """Exporta el informe de estado de la empresa a CSV."""
    contexto = _contexto_reporte_empresa(request)
    response, writer = preparar_csv('reporte_empresa.csv', 'Estado de la empresa')

    fecha_inicio = contexto['fecha_inicio']
    fecha_hasta = contexto['fecha_hasta']
    writer.writerow([
        'Periodo',
        f'{fecha_inicio.isoformat() if fecha_inicio else "-"} a '
        f'{fecha_hasta.isoformat() if fecha_hasta else "-"}',
    ])
    writer.writerow([])
    writer.writerow(['Indicador', 'Valor'])
    writer.writerow(['Clientes', contexto['total_clientes']])
    writer.writerow(['Sucursales', contexto['total_sucursales']])
    writer.writerow(['Empleados activos', contexto['empleados_activos']])
    writer.writerow(['Empleados totales', contexto['total_empleados']])
    writer.writerow(['Vehículos', contexto['total_vehiculos']])
    writer.writerow(['Pedidos', contexto['total_pedidos']])
    writer.writerow(['Facturas', contexto['total_facturas']])
    writer.writerow(['Total facturado', str(contexto['total_facturado'])])
    writer.writerow(['Cobros', contexto['total_cobros']])
    writer.writerow(['Monto cobrado', str(contexto['monto_cobrado'])])

    writer.writerow([])
    writer.writerow(['Pedidos recientes'])
    writer.writerow(['ID', 'Cliente', 'Fecha', 'Estado', 'Total'])
    for pedido in contexto['pedidos_recientes']:
        writer.writerow([
            pedido.pk,
            str(pedido.cliente) if pedido.cliente else '-',
            pedido.fecha_pedido.strftime('%d/%m/%Y') if pedido.fecha_pedido else '-',
            pedido.get_estado_display(),
            str(pedido.monto_total or 0),
        ])

    writer.writerow([])
    writer.writerow(['Facturas recientes'])
    writer.writerow([
        'Número', 'Cliente', 'Fecha de emisión', 'Estado', 'Total',
        'Saldo pendiente',
    ])
    for factura in contexto['facturas_recientes']:
        writer.writerow([
            factura.numero_factura or '-',
            str(factura.cliente) if factura.cliente else '-',
            (
                factura.fecha_emision.strftime('%d/%m/%Y %H:%M')
                if factura.fecha_emision else '-'
            ),
            factura.get_estado_display(),
            str(factura.total or 0),
            str(factura.saldo_pendiente or 0),
        ])

    return response
