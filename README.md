# ClipMac

Editor de escritorio para macOS que captura video de una cámara, organiza tomas en una línea de tiempo y exporta Shorts de YouTube en formato vertical.

## Cómo abrirlo

1. Instala Python con Tk y FFmpeg. Con Homebrew, ejecuta `brew install ffmpeg python-tk@3.13`.
2. Abre `Abrir.command` desde Finder o ejecuta `bash Abrir.command` desde la carpeta del proyecto.

Consulta la [guía de uso](docs/LEEME.txt) para grabar, ajustar el encuadre, recortar y exportar.

## Estructura

| Ruta | Contenido |
| --- | --- |
| [`clipsmac/`](clipsmac/) | Inicio de la app, coordinación y guardado de sesiones |
| [`clipsmac/ui/`](clipsmac/ui/) | Paneles, visor y línea de tiempo |
| [`clipsmac/video/`](clipsmac/video/) | Captura, reproducción y procesamiento con FFmpeg |
| [`docs/`](docs/) | Guía de uso |
