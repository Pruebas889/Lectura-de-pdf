# Lectura de PDFs e imágenes - servidor local

Este proyecto expone una pequeña aplicación web que permite subir un PDF o una imagen (o pasar un enlace público de Google Drive o un URI S3). La aplicación extrae el texto y lo muestra en la interfaz.

Puntos clave
- Servidor Flask escuchando en el puerto 5011 (`server.py`).
- Bibliotecas usadas: `pdfplumber`, `pdfminer.six`, `pdf2image`, `easyocr`, `pytesseract`, `Pillow`, `boto3`.
- Flujo para PDFs:
	1. Intentamos extraer texto con `pdfplumber`.
	2. Si no hay texto, intentamos con `pdfminer`.
	3. Si sigue sin texto, convertimos páginas a imágenes con `pdf2image` y aplicamos OCR por página (EasyOCR/pytesseract).
- Flujo para imágenes: intentamos `easyocr` y si falla, `pytesseract`.

Requisitos del sistema
- Python 3.8+
- Tesseract OCR (para `pytesseract`) — en Windows instalar desde el instalador de Tesseract y añadir a PATH: https://github.com/tesseract-ocr/tesseract
- Poppler (para `pdf2image`) — Windows: descargar el binario (poppler for windows) y añadir la carpeta `bin` al PATH, o exportar POPPLER_PATH.
- Para descargar desde S3: configurar credenciales AWS (variables de entorno, perfil o IAM). `boto3` usará las credenciales estándar.

Instalación rápida

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Notas
- `easyocr` descarga modelos de caracteres la primera vez que se inicializa — puede tardar un poco.
- Para Google Drive, el archivo debe ser público. El servidor busca el file id en el enlace y descarga usando `uc?export=download&id=...`.
- Si necesitas soporte para abrir archivos privados de Drive, habría que implementar OAuth (no incluido).

Ejecución

```powershell
python server.py
```

Abre en el navegador: http://localhost:5011

Problemas comunes
- Si `pdf2image` falla, asegúrate de que Poppler está instalado y que `convert_from_path` puede localizarlo. En Windows puedes fijar la variable de entorno `POPPLER_PATH` con la ruta al `bin` de Poppler.
- Si `easyocr` da errores, revisa que `torch` y dependencias se instalaron correctamente (en algunos sistemas `easyocr` instala sus requisitos grandes automáticamente).

Futuras mejoras
- Agregar preview de la primera página/imagen.
- Soporte OAuth para Drive.
- Procesamiento en background y cola de tareas para archivos grandes.
