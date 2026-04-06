# server.py
import os
from typing import Optional
import re
import tempfile
import shutil
import traceback

from flask import Flask, request, jsonify, send_from_directory, send_file
from flask_cors import CORS

import requests
import glob
import io

# Usar el nuevo procesador con EasyOCR
from invoice_processor_easyocr import procesar_factura

APP = Flask(__name__)
CORS(APP)

# Optional libraries for PDF text extraction (fallback)
try:
    import pdfplumber
except Exception:
    pdfplumber = None

try:
    from pdfminer.high_level import extract_text as pdfminer_extract_text
except Exception:
    pdfminer_extract_text = None

try:
    import boto3
except Exception:
    boto3 = None


def locate_poppler() -> Optional[str]:
    """Try to locate a poppler bin folder."""
    poppler_env = os.environ.get('POPPLER_PATH')
    if poppler_env and os.path.isdir(poppler_env):
        return poppler_env
    
    if shutil.which('pdftoppm'):
        return None
    
    home = os.path.expanduser('~')
    common_roots = [os.path.join(home, 'Pictures'), os.path.join(home, 'Downloads'), home, os.getcwd()]
    for root in common_roots:
        try:
            for p in glob.glob(os.path.join(root, 'poppler*')):
                for bin_path in [os.path.join(p, 'Library', 'bin'), os.path.join(p, 'bin')]:
                    if os.path.isdir(bin_path) and (os.path.exists(os.path.join(bin_path, 'pdftoppm.exe')) or os.path.exists(os.path.join(bin_path, 'pdftoppm'))):
                        return bin_path
        except Exception:
            pass
    return None


def download_drive_file(drive_url, dest_path):
    """Download a public Google Drive file."""
    file_id = None
    m = re.search(r"/d/([a-zA-Z0-9_-]+)", drive_url)
    if m:
        file_id = m.group(1)
    else:
        m = re.search(r"[?&]id=([a-zA-Z0-9_-]+)", drive_url)
        if m:
            file_id = m.group(1)
    
    if not file_id:
        raise ValueError("No Google Drive file id found in the provided link.")
    
    download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
    resp = requests.get(download_url, stream=True, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"Failed to download file from Drive (status {resp.status_code})")
    
    with open(dest_path, 'wb') as f:
        for chunk in resp.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)
    return dest_path


def download_s3_file(s3_url, dest_path):
    if boto3 is None:
        raise RuntimeError('boto3 not installed')
    m = re.match(r'^s3://([^/]+)/(.+)$', s3_url)
    if not m:
        raise ValueError('S3 URL not recognized (expected s3://bucket/key)')
    bucket, key = m.group(1), m.group(2)
    s3 = boto3.client('s3')
    s3.download_file(bucket, key, dest_path)
    return dest_path


@APP.route('/')
def index():
    base = os.path.dirname(os.path.abspath(__file__))
    return send_from_directory(base, 'index.html')


@APP.route('/export_xlsx', methods=['POST'])
def export_xlsx():
    """Export data to Excel."""
    data = request.get_json() or {}
    empresa = data.get('empresa', '')
    referencia = data.get('referencia', '')
    subtotal = data.get('subtotal', '')
    total = data.get('total', '')
    texto = data.get('texto', '')
    
    try:
        from openpyxl import Workbook
    except Exception:
        return jsonify({'error': 'openpyxl no está instalado'}), 500
    
    wb = Workbook()
    ws = wb.active
    ws.title = 'Factura'
    ws.append(['empresa', 'referencia', 'subtotal', 'total', 'texto_extraido'])
    ws.append([empresa, referencia, subtotal, total, texto[:5000]])
    
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    
    return send_file(buf, as_attachment=True, download_name='factura.xlsx', 
                    mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@APP.route('/upload', methods=['POST'])
def upload():
    tmpdir = tempfile.mkdtemp(prefix='upload_')
    saved_path = None
    try:
        if 'file' in request.files and request.files['file']:
            f = request.files['file']
            filename = f.filename or 'uploaded'
            saved_path = os.path.join(tmpdir, filename)
            f.save(saved_path)
            print(f"✅ Archivo guardado: {saved_path}")
        
        elif request.form.get('drive_link'):
            link = request.form.get('drive_link').strip()
            filename = 'drive_file.pdf' if '.pdf' in link.lower() else 'drive_file'
            saved_path = os.path.join(tmpdir, filename)
            download_drive_file(link, saved_path)
            print(f"✅ Archivo de Drive descargado: {saved_path}")
        
        elif request.form.get('s3_link'):
            link = request.form.get('s3_link').strip()
            filename = os.path.basename(link)
            saved_path = os.path.join(tmpdir, filename)
            download_s3_file(link, saved_path)
            print(f"✅ Archivo de S3 descargado: {saved_path}")
        
        else:
            return jsonify({'error': 'No file uploaded and no link provided.'}), 400
        
        if not os.path.exists(saved_path):
            return jsonify({'error': 'El archivo no se pudo guardar correctamente'}), 500
        
        print(f"🔍 Procesando archivo con EasyOCR...")
        poppler_path = locate_poppler()
        
        result = procesar_factura(saved_path, poppler_path=poppler_path)
        
        if 'text' not in result or not result['text']:
            result['text'] = "No se pudo extraer texto del archivo. Verifique que el archivo contenga texto legible."
            result['ocr_ok'] = False
        
        print(f"📝 Texto extraído: {len(result.get('text', ''))} caracteres")
        print(f"🏢 Empresa: {result.get('empresa', 'N/A')}")
        print(f"🔢 Referencia: {result.get('referencia', 'N/A')}")
        print(f"💰 Total: {result.get('total', 'N/A')}")
        
        return jsonify(result)
    
    except Exception as e:
        tb = traceback.format_exc()
        print(f"❌ Error: {str(e)}")
        print(tb)
        return jsonify({'error': str(e), 'trace': tb, 'text': f"Error: {str(e)}"}), 500
    
    finally:
        try:
            if os.path.isdir(tmpdir):
                shutil.rmtree(tmpdir)
        except Exception:
            pass


if __name__ == '__main__':
    print("="*60)
    print("🚀 Servidor con EasyOCR iniciado")
    print("📌 URL: http://localhost:5011")
    print("📌 EasyOCR descargará los modelos automáticamente la primera vez")
    print("📌 No requiere instalación externa de Tesseract")
    print("="*60)
    APP.run(host='0.0.0.0', port=5011, debug=True)