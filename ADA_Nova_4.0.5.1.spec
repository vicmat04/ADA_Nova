# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['ADA_Nova.py'],
    pathex=[],
    binaries=[
        (r'C:\Program Files\GTK3-Runtime Win64\bin\*.dll', '.'),
    ],
    datas=[
        ('ada_nova.qss', '.'),
        ('credentials.json', '.'),
        ('supabase_credentials.json', '.'),
        ('csv.png', '.'),
        ('pdf.png', '.'),
        ('AcuerdoMetas.html', '.'),
        ('manualADA4.html', '.'),
        ('manualGuerrero.html', '.'),
        ('reporte_template.html', '.'),
        ('informe_cuatrimestral_template.html', '.'),
        ('icons', 'icons'),
        ('iconBDVicTor_D.ico', '.'),
        (r'C:\Program Files\GTK3-Runtime Win64\etc\fonts', r'etc\fonts'),
    ],
    hiddenimports=['gspread', 'oauth2client', 'jinja2', 'weasyprint', 'openpyxl'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=['weasyprint_runtime_hook.py'],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
# splash_pyi.png = splash.png a 760 px de ancho (limite max_img_size de PyInstaller, misma proporcion):
# asi PyInstaller no la reescala. El splash de PyInstaller es una ventana Tk cuyo fondo por defecto es blanco
# y se ve hasta que se dibuja la imagen; Splash no ofrece opcion de fondo, por eso se parchea su script Tcl
# para que la ventana raiz y el marco usen el azul medio del borde de la imagen.
splash = Splash(
    'splash_pyi.png',
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    text_size=12,
    minify_script=True,
    always_on_top=True,
)
_MARCADOR_SPLASH = 'wm attributes . -transparentcolor magenta'
_FONDO_SPLASH = '#1c64c2'
if _MARCADOR_SPLASH not in splash.script:
    raise SystemExit('splash: el script Tcl de PyInstaller cambio; revisar el parche de fondo')
splash.script = splash.script.replace(
    _MARCADOR_SPLASH,
    '\n'.join((
        '. configure -background ' + _FONDO_SPLASH,
        '.root configure -background ' + _FONDO_SPLASH,
        _MARCADOR_SPLASH,
    )),
    1,
)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    splash,
    splash.binaries,
    [],
    name='ADA Nova 4.0.5.1',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['iconBDVicTor_D.ico'],
)
