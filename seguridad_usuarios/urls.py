# seguridad_usuarios/urls.py

from django.urls import path
from . import views

urlpatterns = [
    # Autenticación
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('registro/', views.registro_view, name='registro'),
    path('cambiar_contrasena/', views.cambiar_contrasena, name='cambiar_contrasena'),
    path('cambiar_contrasena/done/', views.cambiar_contrasena_done, name='cambiar_contrasena_done'),

    # Contraseña por enlace seguro (sin enviar contraseña por correo)
    path('solicitar_enlace_cambio_contrasena/', views.solicitar_enlace_cambio_contrasena, name='solicitar_enlace_cambio_contrasena'),
    path('password_reset/', views.password_reset, name='password_reset'),
    path('password_reset/done/', views.password_reset_done, name='password_reset_done'),
    path('reset/<uidb64>/<token>/', views.password_reset_confirm, name='password_reset_confirm'),
    path('reset/done/', views.password_reset_complete, name='password_reset_complete'),

    # Usuarios
    # path('usuarios/', views.lista_usuarios, name='lista_usuarios'),
    # path('usuarios/crear/', views.crear_usuario, name='crear_usuario'),
    # path('usuarios/<int:pk>/editar/', views.editar_usuario, name='editar_usuario'),
    # path('usuarios/<int:pk>/eliminar/', views.eliminar_usuario, name='eliminar_usuario'),
    # activar usuario
    path('usuarios/<int:pk>/activar/', views.activar_usuario, name='activar_usuario'),
    # desactivar usuario
    path('usuarios/<int:pk>/desactivar/', views.desactivar_usuario, name='desactivar_usuario'),

    # Permisos
    path('permisos/', views.lista_permisos, name='lista_permisos'),
    path('permisos/crear/', views.agregar_permiso, name='agregar_permiso'),
    # path('permisos/<int:permiso_id>/', views.detalle_permiso, name='detalle_permiso'),
    path('permisos/<int:permiso_id>/editar/', views.editar_permiso, name='editar_permiso'),
    path('permisos/<int:permiso_id>/eliminar/', views.eliminar_permiso, name='eliminar_permiso'),

    # Historial de Cambios
    # path('historial/', views.historial_cambios, name='historial_cambios'),

    # Roles
    path('roles/', views.lista_roles, name='lista_roles'),
    path('roles/exportar_csv/', views.exportar_roles_csv, name='exportar_roles_csv'),
    path('roles/exportar_pdf/', views.exportar_roles_pdf, name='exportar_roles_pdf'),
    path('roles/crear/', views.agregar_rol, name='crear_rol'),
    path('roles/<int:pk>/', views.detalle_rol, name='detalle_rol'),
    path('roles/<int:pk>/editar/', views.editar_rol, name='editar_rol'),
    path('roles/<int:pk>/eliminar/', views.eliminar_rol, name='eliminar_rol'),
    path('roles/<int:pk>/inactivar/', views.inactivar_rol, name='inactivar_rol'),
    path('roles/<int:pk>/activar/', views.activar_rol, name='activar_rol'),

    # Empleados
    path('empleados/', views.lista_empleados, name='lista_empleados'),
    path('empleados/crear/', views.agregar_empleado, name='agregar_empleado'),
    path('empleados/<int:pk>/editar/', views.editar_empleado, name='editar_empleado'),
    path('empleados/<int:pk>/', views.detalle_empleado, name='detalle_empleado'),
    path('empleados/<int:pk>/activar/', views.activar_empleado, name='activar_empleado'),
    path('empleados/<int:pk>/desactivar/', views.desactivar_empleado, name='desactivar_empleado'),
    path('empleados/reporte/', views.reporte_empleados, name='reporte_empleados'),
    path('empleados/reporte/pdf/', views.reporte_empleados_pdf, name='reporte_empleados_pdf'),
    # path('empleados/<int:pk>/eliminar/', views.eliminar_empleado, name='eliminar_empleado'),

    # Perfiles
    path('perfil/', views.lista_perfiles, name='lista_perfiles'),
    path('perfil/exportar_csv/', views.exportar_perfiles_csv, name='exportar_perfiles_csv'),
    path('perfil/exportar_pdf/', views.exportar_perfiles_pdf, name='exportar_perfiles_pdf'),
    # perfil usuario para el admin
    path('perfil/e/<int:empleado_id>/', views.perfil_usuario, name='perfil_usuario'),
    path('perfil/e/<int:empleado_id>/editar/', views.editar_perfil_usuario, name='editar_perfil_usuario'),
    path('perfil/cambiar-tema/', views.cambiar_tema, name='cambiar_tema'),
    # path('perfil/crear/', views.crear_perfil, name='crear_perfil'),
    #lista perfiles
    #path('perfiles/', views.lista_perfiles, name='lista_perfiles'),

    # perfil usuario para el empleado
    path('perfil/<int:pk>/', views.ver_perfil, name='perfil'),
    # crear_usuario_para_empleado 
    path('empleados/<int:empleado_id>/crear_usuario/', views.crear_usuario_para_empleado, name='crear_usuario_para_empleado'),

    path('ajax/obtener_cargos/', views.obtener_cargos, name='obtener_cargos'),

    # Informes de empleados
    path('empleados/reporte/por_sucursal/', views.reporte_empleados_por_sucursal, name='reporte_empleados_por_sucursal'),
    path('empleados/reporte/por_sucursal/exportar_pdf/', views.exportar_reporte_empleados_por_sucursal_pdf, name='exportar_reporte_empleados_por_sucursal_pdf'),
    path('empleados/reporte/por_sucursal/exportar_csv/', views.exportar_reporte_empleados_por_sucursal_csv, name='exportar_reporte_empleados_por_sucursal_csv'),
    path('empleados/reporte/por_cargo/', views.reporte_empleados_por_cargo, name='reporte_empleados_por_cargo'),
    path('empleados/reporte/por_cargo/exportar_pdf/', views.exportar_reporte_empleados_por_cargo_pdf, name='exportar_reporte_empleados_por_cargo_pdf'),
    path('empleados/reporte/por_cargo/exportar_csv/', views.exportar_reporte_empleados_por_cargo_csv, name='exportar_reporte_empleados_por_cargo_csv'),
]