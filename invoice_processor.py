"""Invoice processing module using EasyOCR - No external dependencies required."""

from typing import List, Tuple, Dict, Optional
import os
import re
import logging
import sys
import numpy as np

from PIL import Image
import easyocr

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

# Inicializar EasyOCR (esto descargará los modelos automáticamente la primera vez)
try:
    logger.info("🔄 Inicializando EasyOCR... (esto puede tomar unos segundos la primera vez)")
    reader = easyocr.Reader(['es', 'en'], gpu=False)
    logger.info("✅ EasyOCR inicializado correctamente")
except Exception as e:
    logger.error(f"❌ Error inicializando EasyOCR: {e}")
    reader = None

try:
    from pdf2image import convert_from_path
    logger.info("✅ pdf2image importado correctamente")
except Exception as e:
    logger.error(f"❌ Error al importar pdf2image: {e}")
    convert_from_path = None


class ProcessingError(Exception):
    pass


def verificar_poppler(poppler_path: Optional[str] = None) -> bool:
    """Verifica si poppler está disponible."""
    if poppler_path and os.path.exists(poppler_path):
        logger.info(f"✅ Poppler encontrado en: {poppler_path}")
        return True
    
    import shutil
    if shutil.which('pdftoppm'):
        logger.info("✅ pdftoppm encontrado en el PATH")
        return True
    
    logger.warning("⚠️ Poppler no encontrado. La conversión de PDF a imágenes puede fallar.")
    return False


def leer_archivo(ruta: str, poppler_path: Optional[str] = None) -> List[Image.Image]:
    """Lee un archivo; si es PDF convierte a imágenes."""
    ruta = os.path.abspath(ruta)
    logger.info(f"📁 Leyendo archivo: {ruta}")
    
    if not os.path.exists(ruta):
        raise ProcessingError(f"Archivo no encontrado: {ruta}")
    
    tamano = os.path.getsize(ruta)
    logger.info(f"📊 Tamaño del archivo: {tamano} bytes ({tamano/1024:.2f} KB)")
    
    lower = ruta.lower()
    images: List[Image.Image] = []
    
    if lower.endswith('.pdf'):
        logger.info("📄 Archivo PDF detectado")
        if convert_from_path is None:
            raise ProcessingError('pdf2image no disponible: instala pdf2image y Poppler')
        
        verificar_poppler(poppler_path)
        
        try:
            logger.info("🔄 Convirtiendo PDF a imágenes...")
            if poppler_path:
                pages = convert_from_path(ruta, poppler_path=poppler_path, dpi=300)
            else:
                pages = convert_from_path(ruta, dpi=300)
            
            logger.info(f"✅ PDF convertido a {len(pages)} páginas")
            images.extend(pages)
            
        except Exception as e:
            logger.exception('Error convirtiendo PDF a imagenes')
            raise ProcessingError(f'Error convirtiendo PDF a imagenes: {str(e)}')
            
    else:
        logger.info("🖼️ Archivo de imagen detectado")
        try:
            img = Image.open(ruta).convert('RGB')
            images.append(img)
            logger.info(f"✅ Imagen cargada: {img.size[0]}x{img.size[1]} píxeles")
        except Exception as e:
            logger.exception('Error abriendo la imagen')
            raise ProcessingError(f'Error abriendo la imagen: {str(e)}')
    
    if not images:
        raise ProcessingError('No se obtuvieron imágenes del archivo')
    
    return images


def _clean_text(t: str) -> str:
    """Limpia el texto extraído."""
    if not t:
        return ""
    t = t.replace('\r', '\n')
    t = re.sub(r'\n{3,}', '\n\n', t)
    t = re.sub(r'[ \t]+', ' ', t)
    lines = [ln.strip() for ln in t.split('\n')]
    lines = [ln for ln in lines if ln != '']
    return '\n'.join(lines)


def extraer_texto(imagenes: List[Image.Image]) -> str:
    """Extrae texto usando EasyOCR."""
    if not imagenes:
        raise ProcessingError('No hay imágenes para procesar')
    
    if reader is None:
        raise ProcessingError('EasyOCR no está disponible')
    
    logger.info(f"🔍 Extrayendo texto con EasyOCR en {len(imagenes)} página(s)...")
    texts = []
    
    for i, img in enumerate(imagenes):
        logger.info(f"  Procesando página {i+1}...")
        
        try:
            # Convertir PIL a numpy array para EasyOCR
            img_np = np.array(img)
            
            # Extraer texto con EasyOCR
            results = reader.readtext(img_np)
            
            # Extraer solo el texto de los resultados
            txt = '\n'.join([item[1] for item in results])
            
            if txt and txt.strip():
                logger.info(f"  ✅ Texto extraído: {len(txt)} caracteres, {len(results)} bloques")
                logger.debug(f"  Primeros 200 caracteres: {txt[:200]}")
            else:
                logger.warning(f"  ⚠️ No se extrajo texto de la página {i+1}")
            
        except Exception as e:
            logger.exception(f'EasyOCR falló en la página {i+1}')
            raise ProcessingError(f'EasyOCR falló en página {i+1}: {str(e)}')
        
        texts.append(_clean_text(txt))
    
    texto_completo = '\n\n'.join(texts)
    logger.info(f"📝 Texto total extraído: {len(texto_completo)} caracteres")
    
    return texto_completo


def clasificar_factura(texto: str) -> str:
    """Clasifica la factura por palabras clave."""
    if not texto:
        logger.warning("Texto vacío para clasificar")
        return 'desconocida'
    
    t = texto.lower()
    logger.info("🔍 Clasificando tipo de factura...")
    
    keywords = {
        'claro': ['claro', 'claro s.a', 'claro s.a.'],
        'enel': ['enel', 'enel codensa', 'enel colombia'],
        'vanti': ['vanti', 'company vanti', 'gas natural', 'vanti gas'],
        'acueducto': ['acueducto', 'empresa de acueducto', 'acueducto y alcantarillado']
    }
    
    for empresa, keys in keywords.items():
        for k in keys:
            if k in t:
                logger.info(f"✅ Empresa identificada: {empresa.upper()}")
                return empresa
    
    if 'servicio de acueducto' in t or 'acueducto' in t:
        logger.info("✅ Posible empresa: ACUEDUCTO")
        return 'acueducto'
    
    if 'servicio de gas' in t:
        logger.info("✅ Posible empresa: VANTI")
        return 'vanti'
    
    logger.warning("⚠️ No se pudo identificar la empresa")
    return 'desconocida'


def _normalize_amount(s: str) -> Optional[str]:
    """Normaliza cadenas numéricas a formato decimal con punto."""
    if not s:
        return None
    
    logger.debug(f"Normalizando monto: {s}")
    orig = s
    s = s.strip()
    # remove currency symbols and spaces
    s = re.sub(r'[\$\sA-Za-z]+', '', s)
    if not s:
        return None
    
    # heuristics for separators
    if ',' in s and '.' in s:
        if s.rfind(',') > s.rfind('.'):
            s = s.replace('.', '')
            s = s.replace(',', '.')
        else:
            s = s.replace(',', '')
    elif ',' in s:
        parts = s.split(',')
        if len(parts[-1]) == 2:
            s = ''.join(parts[:-1]).replace('.', '') + '.' + parts[-1]
        else:
            s = s.replace(',', '')
    elif '.' in s:
        parts = s.split('.')
        if len(parts[-1]) == 2:
            s = s.replace(',', '')
        else:
            s = s.replace('.', '')
    
    s = re.sub(r'[^0-9\.]', '', s)
    if not s:
        return None
    
    try:
        f = float(s)
        resultado = f"{f:.2f}"
        logger.debug(f"Monto normalizado: {resultado}")
        return resultado
    except Exception:
        logger.debug(f'No se pudo parsear monto: {s} (orig={orig})')
        return None


def extraer_datos(texto: str, empresa: str) -> Dict[str, Optional[str]]:
    """Extrae referencia, subtotal y total del texto usando reglas."""
    if not texto:
        logger.warning("Texto vacío para extraer datos")
        return {'referencia': None, 'subtotal': None, 'total': None}
    
    lines = [ln.strip() for ln in texto.split('\n') if ln.strip()]
    logger.info(f"🔎 Extrayendo datos de {len(lines)} líneas de texto")
    
    referencia = None
    subtotal = None
    total = None
    
    # Buscar referencia
    ref_patterns = [
        r'referencia[:\s]*[:#-]?\s*([0-9\-]{5,})',
        r'ref[:\s]*([0-9\-]{5,})',
        r'nro\. referencia[:\s]*([0-9\-]{5,})',
        r'número de referencia[:\s]*([0-9\-]{5,})',
        r'factura[:\s]*([0-9\-]{5,})'
    ]
    
    for ln in lines:
        ln_lower = ln.lower()
        for pat in ref_patterns:
            m = re.search(pat, ln_lower)
            if m:
                referencia = m.group(1).strip()
                logger.info(f"✅ Referencia encontrada: {referencia}")
                break
        if referencia:
            break
    
    # Fallback: buscar números largos
    if not referencia:
        for ln in lines:
            for token in re.findall(r'[0-9\-]{6,}', ln):
                if len(re.sub(r'[^0-9]', '', token)) >= 6:
                    referencia = token
                    logger.info(f"✅ Referencia (fallback): {referencia}")
                    break
            if referencia:
                break
    
    # Buscar total y subtotal
    total_keys = ['total a pagar', 'total pagar', 'valor a pagar', 'importe total', 'total $', 'total:']
    subtotal_keys = ['subtotal', 'sub total', 'valor subtotal', 'valor antes de impuestos']
    
    def find_amount_for_keys(keys):
        for i, ln in enumerate(lines):
            ln_lower = ln.lower()
            for k in keys:
                if k in ln_lower:
                    logger.debug(f"Encontrada clave '{k}' en línea {i}")
                    # Buscar en misma línea
                    amounts = re.findall(r'\d[\d\.,]{2,}\d|\d+[\.,]\d{2}', ln)
                    if amounts:
                        logger.debug(f"Montos encontrados en línea: {amounts}")
                        for amt in amounts:
                            norm = _normalize_amount(amt)
                            if norm:
                                return norm
                    
                    # Buscar en siguiente línea
                    if i+1 < len(lines):
                        amounts = re.findall(r'\d[\d\.,]{2,}\d|\d+[\.,]\d{2}', lines[i+1])
                        if amounts:
                            for amt in amounts:
                                norm = _normalize_amount(amt)
                                if norm:
                                    return norm
        return None
    
    total = find_amount_for_keys(total_keys)
    if total:
        logger.info(f"✅ Total encontrado: {total}")
    
    subtotal = find_amount_for_keys(subtotal_keys)
    if subtotal:
        logger.info(f"✅ Subtotal encontrado: {subtotal}")
    
    # Fallback: buscar el número más grande como total
    if not total:
        all_amounts = []
        for ln in lines:
            for match in re.findall(r'\d[\d\.,]{2,}\d|\d+[\.,]\d{2}', ln):
                norm = _normalize_amount(match)
                if norm:
                    all_amounts.append(float(norm))
        
        if all_amounts:
            all_amounts.sort(reverse=True)
            total = f"{all_amounts[0]:.2f}"
            logger.info(f"✅ Total (fallback): {total}")
    
    return {
        'referencia': referencia,
        'subtotal': subtotal,
        'total': total
    }


def evaluar_calidad_texto(texto: str) -> Tuple[bool, str]:
    """Evalua si el texto OCR parece legible."""
    if not texto or not texto.strip():
        return False, 'Texto vacío tras OCR'
    
    tokens = re.findall(r"\w+", texto)
    if not tokens:
        return False, 'No se encontraron tokens alfanuméricos'
    
    alpha_with_vowel = 0
    for t in tokens:
        if re.search(r'[aeiouáéíóú]', t.lower()):
            alpha_with_vowel += 1
    
    ratio = alpha_with_vowel / len(tokens)
    t_low = texto.lower()
    keywords = ['total', 'referencia', 'subtotal', 'valor', 'claro', 'enel', 'vanti', 'acueducto']
    found_keys = sum(1 for k in keywords if k in t_low)
    
    mensaje = f"Tokens={len(tokens)}, Ratio vocales={ratio:.2f}, Claves={found_keys}"
    
    if ratio < 0.30 and found_keys == 0:
        return False, f'OCR de baja calidad ({mensaje})'
    
    return True, f'OCR aceptable ({mensaje})'


def procesar_factura(ruta_archivo: str, poppler_path: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Orquesta el proceso completo y retorna JSON-like dict."""
    logger.info("="*60)
    logger.info(f"🚀 Iniciando procesamiento de factura: {ruta_archivo}")
    logger.info("="*60)
    
    try:
        if not os.path.exists(ruta_archivo):
            raise ProcessingError(f"Archivo no existe: {ruta_archivo}")
        
        images = leer_archivo(ruta_archivo, poppler_path=poppler_path)
        
        texto = extraer_texto(images)
        
        if not texto or len(texto.strip()) < 10:
            logger.warning("⚠️ Texto extraído muy corto o vacío")
            return {
                'empresa': 'desconocida',
                'referencia': None,
                'subtotal': None,
                'total': None,
                'text': texto if texto else "No se pudo extraer texto del archivo. Verifica que la imagen tenga buena calidad y contenga texto legible.",
                'ocr_ok': False,
                'ocr_message': f"Texto extraído: {len(texto)} caracteres"
            }
        
        empresa = clasificar_factura(texto)
        datos = extraer_datos(texto, empresa)
        ocr_ok, ocr_msg = evaluar_calidad_texto(texto)
        
        result = {
            'empresa': empresa,
            'referencia': datos.get('referencia'),
            'subtotal': datos.get('subtotal'),
            'total': datos.get('total'),
            'text': texto,
            'ocr_ok': ocr_ok,
            'ocr_message': ocr_msg
        }
        
        logger.info("="*60)
        logger.info("✅ Procesamiento completado exitosamente")
        logger.info(f"📊 Resultados: Empresa={empresa}, Total={datos.get('total')}")
        logger.info(f"📝 Texto extraído: {len(texto)} caracteres")
        logger.info("="*60)
        
        return result
        
    except ProcessingError as e:
        logger.error(f'❌ Error procesando factura: {e}')
        return {
            'empresa': None,
            'referencia': None,
            'subtotal': None,
            'total': None,
            'text': f"Error al procesar: {str(e)}",
            'ocr_ok': False,
            'ocr_message': str(e),
            'error': str(e)
        }
    except Exception as e:
        logger.exception('❌ Error inesperado')
        return {
            'empresa': None,
            'referencia': None,
            'subtotal': None,
            'total': None,
            'text': f"Error inesperado: {str(e)}",
            'ocr_ok': False,
            'ocr_message': str(e),
            'error': str(e)
        }


if __name__ == '__main__':
    import json
    import sys
    
    if len(sys.argv) < 2:
        print('Uso: python invoice_processor_easyocr.py <ruta_archivo> [POPPLER_PATH]')
        sys.exit(1)
    
    ruta = sys.argv[1]
    poppler = sys.argv[2] if len(sys.argv) > 2 else None
    out = procesar_factura(ruta, poppler_path=poppler)
    print("\n" + "="*60)
    print("RESULTADO FINAL:")
    print(json.dumps(out, ensure_ascii=False, indent=2))