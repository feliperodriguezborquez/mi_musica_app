"""
Servicio de Calendario Litúrgico Católico y Santoral (Propio de Chile - CECh + Universal):
- Cálculo exacto de la Pascua (Computus gregoriano), tiempos litúrgicos, semanas en números romanos,
  ciclos dominicales (A, B, C) y feriales (I, II), colores litúrgicos y rúbricas de Gloria / Aleluya.
- Integración del Calendario Propio de Chile (Epifanía, Ascensión y Corpus Christi trasladados a domingo,
  Virgen del Carmen, Santa Teresa de los Andes, San Alberto Hurtado, Beata Laura Vicuña, Mes de María, etc.)
  junto con las solemnidades, fiestas y memorias del Calendario Romano General.
- Motor de coincidencia automática con las obras del catálogo musical.
"""

import datetime
import re
from typing import Dict, List, Any, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from unidecode import unidecode


def get_chile_now() -> datetime.datetime:
    """Devuelve fecha y hora actual en Chile continental (America/Santiago), con fallback DST exacto si falta tzdata."""
    try:
        return datetime.datetime.now(ZoneInfo("America/Santiago"))
    except ZoneInfoNotFoundError:
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        y = now_utc.year
        # Regla oficial de horario de verano de Chile continental:
        # 1er domingo de septiembre (04:00 UTC) -> UTC-3 hasta 1er domingo de abril (03:00 UTC) -> UTC-4
        apr1 = datetime.datetime(y, 4, 1, 3, 0, tzinfo=datetime.timezone.utc)
        first_sun_apr = apr1 + datetime.timedelta(days=(6 - apr1.weekday()) % 7)
        sep1 = datetime.datetime(y, 9, 1, 4, 0, tzinfo=datetime.timezone.utc)
        first_sun_sep = sep1 + datetime.timedelta(days=(6 - sep1.weekday()) % 7)
        offset_hours = -4 if (first_sun_apr <= now_utc < first_sun_sep) else -3
        return now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=offset_hours)))


def get_chile_today() -> datetime.date:
    """Devuelve la fecha de hoy en hora local de Chile (evita que el santoral cambie a las 21:00 por UTC en Render)."""
    return get_chile_now().date()

DIAS_SEMANA_ES = [
    "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"
]
MESES_ES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]

ROMANOS = [
    "", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX",
    "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX", "XXX",
    "XXXI", "XXXII", "XXXIII", "XXXIV"
]

COLORES_LITURGICOS = {
    "Blanco": {"nombre": "Blanco / Dorado", "codigo": "blanco", "hex": "#b89020", "dot": "#e8c55a"},
    "Verde":  {"nombre": "Verde",           "codigo": "verde",  "hex": "#2e7d47", "dot": "#3a9b59"},
    "Morado": {"nombre": "Morado",          "codigo": "morado", "hex": "#6b3fa0", "dot": "#8452bf"},
    "Rosado": {"nombre": "Rosado (Gaudete / Laetare)", "codigo": "rosado", "hex": "#b55482", "dot": "#d4739f"},
    "Rojo":   {"nombre": "Rojo",            "codigo": "rojo",   "hex": "#b02a2a", "dot": "#cf3c3c"},
}


# ============================================================
# SANTORAL FIJO (CHILE - CECh + UNIVERSAL)
# Formato: (mes, dia): [lista de celebraciones ordenadas por importancia]
# ============================================================
SANTORAL_FIJO: Dict[Tuple[int, int], List[Dict[str, Any]]] = {
    (1, 1): [{
        "nombre": "Santa María, Madre de Dios",
        "grado": "Solemnidad", "rango": 1, "ambito": "Universal", "color": "Blanco",
        "descripcion": "Octava de Navidad y Jornada Mundial de la Paz.",
        "tags": ["Virgen María", "Tiempos Litúrgicos: Navidad"],
        "keywords": ["madre de dios", "virgen", "maria"],
        "citas": ["Lc 2", "Salmo 67"],
    }],
    (1, 2): [{
        "nombre": "Santos Basilio Magno y Gregorio Nacianceno, obispos y doctores",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (1, 17): [{
        "nombre": "San Antonio Abad",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (1, 22): [{
        "nombre": "Beata Laura Vicuña, virgen",
        "grado": "Memoria en Chile", "rango": 4, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Joven chilena nacida en Santiago, modelo de entrega filial y pureza evangélica.",
        "tags": ["Santos"], "keywords": ["laura vicuna"], "citas": [],
    }],
    (1, 24): [{
        "nombre": "San Francisco de Sales, obispo y doctor",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (1, 25): [{
        "nombre": "Conversión de San Pablo, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["san pablo"], "citas": ["Mc 16"],
    }],
    (1, 28): [{
        "nombre": "Santo Tomás de Aquino, presbítero y doctor",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["tomas de aquino"], "citas": [],
    }],
    (1, 31): [{
        "nombre": "San Juan Bosco, presbítero",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["juan bosco"], "citas": [],
    }],
    (2, 2): [{
        "nombre": "Presentación del Señor en el Templo (La Candelaria)",
        "grado": "Fiesta", "rango": 2, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Fiesta del Señor con profunda devoción popular en Chile (Virgen de la Candelaria en Copiapó y el sur).",
        "tags": ["Virgen María"], "keywords": ["luz", "templo"], "citas": ["Lc 2", "Salmo 24"],
    }],
    (2, 5): [{
        "nombre": "Santa Águeda, virgen y mártir",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (2, 11): [{
        "nombre": "Nuestra Señora de Lourdes",
        "grado": "Memoria libre", "rango": 5, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Jornada Mundial del Enfermo; gran santuario mariano en Quinta Normal, Santiago.",
        "tags": ["Virgen María"], "keywords": ["lourdes", "virgen", "maria"], "citas": [],
    }],
    (2, 22): [{
        "nombre": "Cátedra de San Pedro, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["pedro", "pastor"], "citas": ["Salmo 23", "Mt 16"],
    }],
    (3, 19): [{
        "nombre": "San José, Esposo de la Virgen María",
        "grado": "Solemnidad", "rango": 1, "ambito": "Universal", "color": "Blanco",
        "descripcion": "Patrono de la Iglesia Universal.",
        "tags": ["Santos"], "keywords": ["san jose"], "citas": ["Mt 1", "Salmo 89"],
    }],
    (3, 25): [{
        "nombre": "Anunciación del Señor",
        "grado": "Solemnidad", "rango": 1, "ambito": "Universal", "color": "Blanco",
        "descripcion": "Encarnación del Verbo en el seno de la Virgen María.",
        "tags": ["Virgen María"], "keywords": ["anunciacion", "virginal", "maria", "encarnacion"], "citas": ["Lc 1", "Salmo 40"],
    }],
    (4, 25): [{
        "nombre": "San Marcos, evangelista",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos", "Cantos Bíblicos: Marcos"], "keywords": [], "citas": ["Mc 16"],
    }],
    (4, 29): [{
        "nombre": "Santa Catalina de Siena, virgen y doctora",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (5, 1): [{
        "nombre": "San José Obrero",
        "grado": "Memoria libre", "rango": 5, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Día del Trabajo; oración especial por el mundo laboral en Chile.",
        "tags": ["Santos"], "keywords": ["trabajo", "san jose"], "citas": [],
    }],
    (5, 3): [{
        "nombre": "Santos Felipe y Santiago, apóstoles (Fiesta de la Cruz de Mayo en Chile)",
        "grado": "Fiesta", "rango": 3, "ambito": "Chile", "color": "Rojo",
        "descripcion": "Fiesta apostólica acompañada en Chile por la tradición popular de la Cruz de Mayo.",
        "tags": ["Santos"], "keywords": ["cruz", "crucificada"], "citas": ["Jn 14"],
    }],
    (5, 13): [{
        "nombre": "Nuestra Señora de Fátima",
        "grado": "Memoria libre", "rango": 5, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["fatima", "virgen", "maria"], "citas": [],
    }],
    (5, 14): [{
        "nombre": "San Matías, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": [], "citas": ["Jn 15"],
    }],
    (5, 31): [{
        "nombre": "Visitación de la Virgen María",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["magnificat", "maria", "virgen"], "citas": ["Lc 1"],
    }],
    (6, 11): [{
        "nombre": "San Bernabé, apóstol",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (6, 13): [{
        "nombre": "San Antonio de Padua, presbítero y doctor",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (6, 24): [{
        "nombre": "Natividad de San Juan Bautista",
        "grado": "Solemnidad", "rango": 1, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["juan bautista"], "citas": ["Lc 1", "Salmo 139"],
    }],
    (6, 29): [{
        "nombre": "Santos Pedro y Pablo, apóstoles",
        "grado": "Solemnidad", "rango": 1, "ambito": "Chile", "color": "Rojo",
        "descripcion": "Solemnidad apostólica y festividad tradicional de los pescadores artesanales en las costas de Chile.",
        "tags": ["Santos"], "keywords": ["pedro", "pablo"], "citas": ["Mt 16", "Salmo 34"],
    }],
    (7, 3): [{
        "nombre": "Santo Tomás, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": ["tomas"], "citas": ["Jn 20"],
    }],
    (7, 11): [{
        "nombre": "San Benito Abad",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": [],
    }],
    (7, 13): [{
        "nombre": "Santa Teresa de los Andes, virgen",
        "grado": "Fiesta en Chile", "rango": 3, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Juanita Fernández Solar (1900–1920), carmelita descalza y primera santa de Chile.",
        "tags": ["Santos"], "keywords": ["teresa de los andes", "juanita", "cristo en todas las almas"], "citas": [],
    }],
    (7, 16): [{
        "nombre": "Nuestra Señora del Carmen, Madre y Reina de Chile",
        "grado": "Solemnidad en Chile", "rango": 1, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Patrona jurada de Chile y Generala de las Fuerzas Armadas; solemnidad nacional.",
        "tags": ["Virgen María"],
        "keywords": ["virgen del carmen", "carmelo", "estrella de chile"],
        "citas": [],
    }],
    (7, 22): [{
        "nombre": "Santa María Magdalena",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["magdalena"], "citas": ["Jn 20", "Salmo 63"],
    }],
    (7, 25): [{
        "nombre": "Santiago Apóstol, patrono de Santiago de Chile",
        "grado": "Fiesta (Solemnidad en Santiago)", "rango": 3, "ambito": "Chile", "color": "Rojo",
        "descripcion": "Titular de la Arquidiócesis y de la Catedral Metropolitana de Santiago.",
        "tags": ["Santos"], "keywords": ["santiago"], "citas": ["Mt 20"],
    }],
    (7, 29): [{
        "nombre": "Santos Marta, María y Lázaro",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": [], "citas": ["Jn 11"],
    }],
    (7, 31): [{
        "nombre": "San Ignacio de Loyola, presbítero",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "descripcion": "Fundador de la Compañía de Jesús (A.M.D.G.).",
        "tags": ["Santos"], "keywords": ["ignacio", "francisco javier", "amdg"], "citas": [],
    }],
    (8, 6): [{
        "nombre": "La Transfiguración del Señor",
        "grado": "Fiesta", "rango": 2, "ambito": "Universal", "color": "Blanco",
        "tags": ["Cantos Bíblicos: Mateo", "Cantos Bíblicos: Marcos", "Cantos Bíblicos: Lucas"],
        "keywords": ["transfiguracion", "rostro", "luz"], "citas": ["Mt 17", "Salmo 97"],
    }],
    (8, 10): [{
        "nombre": "San Lorenzo, diácono y mártir (Patrono de los mineros en Chile)",
        "grado": "Fiesta", "rango": 3, "ambito": "Chile", "color": "Rojo",
        "descripcion": "Venerado especialmente en Tarapacá (Pueblo de San Lorenzo) y por los mineros y diáconos de Chile.",
        "tags": ["Santos"], "keywords": ["lorenzo", "semilla", "grano"], "citas": ["Jn 12"],
    }],
    (8, 15): [{
        "nombre": "Asunción de la Santísima Virgen María",
        "grado": "Solemnidad", "rango": 1, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Solemnidad mariana y feriado nacional en Chile.",
        "tags": ["Virgen María", "Solemnidades y Fiestas: Asunción de la Virgen"],
        "keywords": ["asuncion", "virgen", "maria"], "citas": ["Lc 1", "Salmo 45"],
    }],
    (8, 18): [{
        "nombre": "San Alberto Hurtado Cruchaga, presbítero",
        "grado": "Fiesta en Chile", "rango": 3, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Sacerdote jesuita chileno, fundador del Hogar de Cristo; Día Nacional de la Solidaridad en Chile («¿Qué haría Cristo en mi lugar?»).",
        "tags": ["Santos"],
        "keywords": ["alberto hurtado", "cristo en todas las almas", "contento senor contento"],
        "citas": [],
    }],
    (8, 22): [{
        "nombre": "Santa María Virgen, Reina",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["reina", "virgen", "maria"], "citas": [],
    }],
    (8, 24): [{
        "nombre": "San Bartolomé, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": [], "citas": ["Jn 1"],
    }],
    (8, 28): [{
        "nombre": "San Agustín de Hipona, obispo y doctor",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["agustin"], "citas": [],
    }],
    (8, 30): [{
        "nombre": "Santa Rosa de Lima, virgen",
        "grado": "Fiesta en América Latina", "rango": 3, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Primera santa de América, muy venerada en Pelequén y comunidades chilenas.",
        "tags": ["Santos"], "keywords": ["rosa"], "citas": [],
    }],
    (9, 8): [{
        "nombre": "Natividad de la Santísima Virgen María",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["virgen", "maria", "doncella"], "citas": ["Mt 1"],
    }],
    (9, 14): [{
        "nombre": "Exaltación de la Santa Cruz",
        "grado": "Fiesta", "rango": 2, "ambito": "Universal", "color": "Rojo",
        "tags": ["Tiempos Litúrgicos: Semana Santa"],
        "keywords": ["cruz", "crucificada", "madero"], "citas": ["Jn 3", "Flp 2"],
    }],
    (9, 15): [{
        "nombre": "Nuestra Señora de los Dolores",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["dolores", "virgen", "cruz"], "citas": ["Jn 19"],
    }],
    (9, 18): [{
        "nombre": "Te Deum Ecuménico de Fiestas Patrias en Chile",
        "grado": "Conmemoración nacional en Chile", "rango": 5, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Acción de gracias por la Patria y oración por Chile.",
        "tags": ["Virgen María"], "keywords": ["virgen del carmen", "chile", "patria"], "citas": [],
    }],
    (9, 21): [{
        "nombre": "San Mateo, apóstol y evangelista",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos", "Cantos Bíblicos: Mateo"], "keywords": ["mateo"], "citas": ["Mt 9"],
    }],
    (9, 24): [{
        "nombre": "Nuestra Señora de la Merced",
        "grado": "Memoria en Chile", "rango": 4, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Devoción mariana histórica en Chile y patrona de las personas privadas de libertad.",
        "tags": ["Virgen María"], "keywords": ["merced", "virgen", "maria"], "citas": [],
    }],
    (9, 29): [{
        "nombre": "Santos Arcángeles Miguel, Gabriel y Rafael",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["arcangeles", "angeles"], "citas": ["Jn 1"],
    }],
    (10, 1): [{
        "nombre": "Santa Teresita del Niño Jesús, virgen y doctora",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["teresita"], "citas": [],
    }],
    (10, 2): [{
        "nombre": "Santos Ángeles Custodios",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["angeles"], "citas": ["Mt 18"],
    }],
    (10, 4): [{
        "nombre": "San Francisco de Asís",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["francisco", "paz"], "citas": ["Mt 11"],
    }],
    (10, 7): [{
        "nombre": "Nuestra Señora del Rosario",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["rosario", "virgen", "maria"], "citas": ["Lc 1"],
    }],
    (10, 15): [{
        "nombre": "Santa Teresa de Jesús (de Ávila), virgen y doctora",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["nada te turbe", "teresa"], "citas": [],
    }],
    (10, 18): [{
        "nombre": "San Lucas, evangelista",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos", "Cantos Bíblicos: Lucas"], "keywords": ["lucas"], "citas": ["Lc 10"],
    }],
    (10, 28): [{
        "nombre": "Santos Simón y Judas, apóstoles",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": [], "citas": ["Lc 6"],
    }],
    (11, 1): [{
        "nombre": "Todos los Santos",
        "grado": "Solemnidad", "rango": 1, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Solemnidad de todos los bienaventurados y feriado nacional en Chile.",
        "tags": ["Santos", "Solemnidades y Fiestas: Todos los Santos", "Cantos Bíblicos: Mateo"],
        "keywords": ["santos", "bienaventurados"], "citas": ["Mt 5", "Salmo 24"],
    }],
    (11, 2): [{
        "nombre": "Conmemoración de Todos los Fieles Difuntos",
        "grado": "Conmemoración universal", "rango": 2, "ambito": "Universal", "color": "Morado",
        "descripcion": "Oración de esperanza en la resurrección por todos los difuntos.",
        "tags": ["Tiempos Litúrgicos: Pascua"],
        "keywords": ["esperanza", "pastor", "de profundis"], "citas": ["Salmo 23", "Salmo 130", "Jn 6"],
    }],
    (11, 8): [{
        "nombre": "Inicio del Mes de María en Chile",
        "grado": "Tradición litúrgica en Chile", "rango": 5, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Desde el 8 de noviembre hasta el 8 de diciembre la Iglesia en Chile celebra el Mes de María («Venid y vamos todos»).",
        "tags": ["Virgen María"],
        "keywords": ["virgen", "maria", "doncella"], "citas": [],
    }],
    (11, 9): [{
        "nombre": "Dedicación de la Basílica de Letrán",
        "grado": "Fiesta", "rango": 2, "ambito": "Universal", "color": "Blanco",
        "tags": [], "keywords": ["templo", "casa"], "citas": ["Jn 2", "Salmo 46"],
    }],
    (11, 21): [{
        "nombre": "Presentación de la Santísima Virgen María",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Virgen María"], "keywords": ["virgen", "maria"], "citas": [],
    }],
    (11, 22): [{
        "nombre": "Santa Cecilia, virgen y mártir (Patrona de los músicos)",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Rojo",
        "descripcion": "Patrona de los músicos, coros y compositores de música sacra.",
        "tags": ["Santos"], "keywords": ["cantar", "musica"], "citas": [],
    }],
    (11, 30): [{
        "nombre": "San Andrés, apóstol",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos"], "keywords": ["andres"], "citas": ["Mt 4"],
    }],
    (12, 3): [{
        "nombre": "San Francisco Javier, presbítero",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "descripcion": "Sacerdote jesuita navarro, patrono universal de las misiones («No me mueve, mi Dios, para quererte»).",
        "tags": ["Santos"],
        "keywords": ["san francisco javier", "francisco javier"],
        "citas": ["Mc 16"],
    }],
    (12, 8): [{
        "nombre": "Inmaculada Concepción de la Santísima Virgen María",
        "grado": "Solemnidad", "rango": 1, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Solemnidad mariana, feriado nacional en Chile, clausura del Mes de María y peregrinación a Lo Vásquez y al Cerro San Cristóbal.",
        "tags": ["Virgen María", "Solemnidades y Fiestas: Inmaculada Concepción"],
        "keywords": ["inmaculada", "virginal", "doncella", "maria", "virgen"],
        "citas": ["Lc 1", "Salmo 98"],
    }],
    (12, 12): [{
        "nombre": "Nuestra Señora de Guadalupe, Patrona de América Latina",
        "grado": "Fiesta en América Latina y Chile", "rango": 3, "ambito": "Chile", "color": "Blanco",
        "descripcion": "Emperatriz de América; fiesta propia en el calendario chileno y latinoamericano.",
        "tags": ["Virgen María"], "keywords": ["guadalupe", "virgen", "maria"], "citas": ["Lc 1"],
    }],
    (12, 14): [{
        "nombre": "San Juan de la Cruz, presbítero y doctor",
        "grado": "Memoria obligatoria", "rango": 4, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos"], "keywords": ["juan de la cruz"], "citas": [],
    }],
    (12, 26): [{
        "nombre": "San Esteban, primer mártir",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos", "Tiempos Litúrgicos: Navidad"], "keywords": ["esteban"], "citas": ["Mt 10"],
    }],
    (12, 27): [{
        "nombre": "San Juan, apóstol y evangelista",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Blanco",
        "tags": ["Santos", "Cantos Bíblicos: Juan", "Tiempos Litúrgicos: Navidad"], "keywords": ["juan"], "citas": ["Jn 20"],
    }],
    (12, 28): [{
        "nombre": "Santos Inocentes, mártires",
        "grado": "Fiesta", "rango": 3, "ambito": "Universal", "color": "Rojo",
        "tags": ["Santos", "Tiempos Litúrgicos: Navidad"], "keywords": [], "citas": ["Mt 2"],
    }],
}


def compute_easter(year: int) -> datetime.date:
    """Algoritmo gregoriano anónimo (Meeus/Jones/Butcher) para el Domingo de Resurrección."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def first_sunday_of_advent(year: int) -> datetime.date:
    """Primer Domingo de Adviento del año civil `year` (domingo entre el 27 nov y el 3 dic)."""
    nov27 = datetime.date(year, 11, 27)
    days_to_sun = (6 - nov27.weekday()) % 7
    return nov27 + datetime.timedelta(days=days_to_sun)


def epiphany_date_chile(year: int) -> datetime.date:
    """En Chile (CECh), la Epifanía del Señor se celebra el domingo entre el 2 y el 8 de enero."""
    jan2 = datetime.date(year, 1, 2)
    days_to_sun = (6 - jan2.weekday()) % 7
    return jan2 + datetime.timedelta(days=days_to_sun)


def baptism_of_the_lord_date(year: int) -> datetime.date:
    """
    Bautismo del Señor: domingo después de Epifanía; si Epifanía cae el 7 u 8 de enero,
    se celebra el lunes inmediatamente siguiente (8 o 9 de enero).
    """
    epi = epiphany_date_chile(year)
    if epi.day >= 7:
        return epi + datetime.timedelta(days=1)
    return epi + datetime.timedelta(days=7)


def holy_family_date(year: int) -> datetime.date:
    """Sagrada Familia: domingo dentro de la Octava de Navidad (26-31 dic), o 30 dic si Navidad es domingo."""
    xmas = datetime.date(year, 12, 25)
    if xmas.weekday() == 6:
        return datetime.date(year, 12, 30)
    days_to_sun = (6 - xmas.weekday()) % 7
    return xmas + datetime.timedelta(days=days_to_sun)


def is_mes_de_maria_chile(d: datetime.date) -> bool:
    """En Chile el Mes de María transcurre del 8 de noviembre al 8 de diciembre inclusive."""
    return (d.month == 11 and d.day >= 8) or (d.month == 12 and d.day <= 8)


def _transfer_target(md: Tuple[int, int], year: int, easter: datetime.date,
                     palm_sunday: datetime.date, ash_wed: datetime.date) -> datetime.date:
    """
    Fecha efectiva de San José (19 mar) y la Anunciación (25 mar) según las normas de traslado:
    - Domingo de Cuaresma -> lunes siguiente.
    - San José en Semana Santa -> sábado anterior al Domingo de Ramos.
    - Anunciación en Semana Santa u Octava de Pascua -> lunes después del II Domingo de Pascua.
    """
    original = datetime.date(year, md[0], md[1])
    in_holy_week = palm_sunday <= original <= easter
    in_easter_octave = easter < original <= easter + datetime.timedelta(days=7)
    if md == (3, 19):
        if in_holy_week:
            return palm_sunday - datetime.timedelta(days=1)
        if original.weekday() == 6 and ash_wed < original < palm_sunday:
            return original + datetime.timedelta(days=1)
    elif md == (3, 25):
        if in_holy_week or in_easter_octave:
            return easter + datetime.timedelta(days=8)
        if original.weekday() == 6 and ash_wed < original < palm_sunday:
            return original + datetime.timedelta(days=1)
    return original


def _fixed_entries_with_transfers(d: datetime.date, easter: datetime.date,
                                  palm_sunday: datetime.date, ash_wed: datetime.date) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for md in ((3, 19), (3, 25)):
        target = _transfer_target(md, d.year, easter, palm_sunday, ash_wed)
        original = datetime.date(d.year, md[0], md[1])
        if target == d and target != original:
            for e in SANTORAL_FIJO.get(md, []):
                moved = dict(e)
                moved["grado"] = f"{e['grado']} (trasladada desde el {original.day} de {MESES_ES[original.month]})"
                entries.append(moved)
    if (d.month, d.day) in ((3, 19), (3, 25)):
        if _transfer_target((d.month, d.day), d.year, easter, palm_sunday, ash_wed) != d:
            return entries
    entries.extend(SANTORAL_FIJO.get((d.month, d.day), []))
    return entries


def format_human_date(d: datetime.date) -> str:
    return f"{DIAS_SEMANA_ES[d.weekday()]} {d.day} de {MESES_ES[d.month]} de {d.year}"


def _sunday_cycle(liturgical_year: int) -> str:
    # 2025 -> C, 2026 -> A, 2027 -> B
    return {1: "A", 2: "B", 0: "C"}[liturgical_year % 3]


def _weekday_cycle(liturgical_year: int) -> str:
    return "I" if (liturgical_year % 2 == 1) else "II"


def get_liturgical_day(target_date: Optional[datetime.date] = None) -> Dict[str, Any]:
    """
    Calcula toda la ficha litúrgica de `target_date` para Chile + Iglesia Universal.
    """
    d = target_date or get_chile_today()
    y = d.year
    is_sunday = (d.weekday() == 6)

    adv1_this_year = first_sunday_of_advent(y)
    lit_year = (y + 1) if d >= adv1_this_year else y
    ciclo_dom = _sunday_cycle(lit_year)
    ciclo_fer = _weekday_cycle(lit_year)

    easter = compute_easter(y)
    ash_wed = easter - datetime.timedelta(days=46)
    palm_sunday = easter - datetime.timedelta(days=7)
    holy_thursday = easter - datetime.timedelta(days=3)
    good_friday = easter - datetime.timedelta(days=2)
    holy_saturday = easter - datetime.timedelta(days=1)
    ascension_cl = easter + datetime.timedelta(days=42)       # VII Domingo de Pascua en Chile
    pentecost = easter + datetime.timedelta(days=49)
    mary_mother_church = easter + datetime.timedelta(days=50)
    eternal_high_priest = easter + datetime.timedelta(days=53) # Jueves después de Pentecostés (Fiesta en Chile)
    trinity = easter + datetime.timedelta(days=56)
    corpus_cl = easter + datetime.timedelta(days=63)          # Domingo después de Santísima Trinidad en Chile
    sacred_heart = easter + datetime.timedelta(days=68)       # Viernes posterior al 2.º dom. desp. Pentecostés
    immaculate_heart = easter + datetime.timedelta(days=69)
    christ_the_king = adv1_this_year - datetime.timedelta(days=7)

    epiphany_cl = epiphany_date_chile(y)
    baptism = baptism_of_the_lord_date(y)
    holy_family = holy_family_date(y)

    # 1. Determinar Tiempo Litúrgico base, semana y celebración temporal
    tiempo = "Tiempo Ordinario"
    tiempo_tag = "Tiempos Litúrgicos: Tiempo Ordinario"
    semana_num: Optional[int] = None
    color_key = "Verde"
    temporal_title = ""
    temporal_grado = "Domingo" if is_sunday else "Feria"
    temporal_rango = 3 if is_sunday else 6  # 1=Solemnidad/Triduo, 2=Dom. fuerte/Fiesta Señor, 3=Dom. Ord/Fiesta, 4=Memoria, 6=Feria
    ambito = "Universal"
    extra_tags: List[str] = []
    extra_keywords: List[str] = []
    citas_dia: List[str] = []

    if d >= adv1_this_year and d <= datetime.date(y, 12, 24):
        tiempo = "Adviento"
        tiempo_tag = "Tiempos Litúrgicos: Adviento"
        semana_num = ((d - adv1_this_year).days // 7) + 1
        rom = ROMANOS[semana_num]
        if is_sunday:
            temporal_title = f"{rom} Domingo de Adviento"
            temporal_grado = "Domingo de Adviento"
            temporal_rango = 1  # Los domingos de Adviento prevalecen incluso sobre solemnidades (se trasladan al lunes)
            color_key = "Rosado" if semana_num == 3 else "Morado"
            if semana_num == 1:
                citas_dia = ["Salmo 122", "Mt 24" if ciclo_dom == "A" else ("Mc 13" if ciclo_dom == "B" else "Lc 21")]
            elif semana_num == 2:
                citas_dia = ["Salmo 72", "Mt 3" if ciclo_dom == "A" else ("Mc 1" if ciclo_dom == "B" else "Lc 3")]
            elif semana_num == 3:
                citas_dia = ["Salmo 146", "Mt 11" if ciclo_dom == "A" else ("Jn 1" if ciclo_dom == "B" else "Lc 3")]
            elif semana_num == 4:
                citas_dia = ["Salmo 24", "Mt 1" if ciclo_dom == "A" else ("Lc 1")]
                extra_tags.append("Virgen María")
        else:
            color_key = "Morado"
            if d.day >= 17:
                temporal_title = f"Feria privilegiada de Adviento ({d.day} de diciembre)"
                temporal_grado = "Feria privilegiada"
                temporal_rango = 3
            else:
                temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de la {rom} semana de Adviento"

    elif d >= datetime.date(y, 12, 25) or d <= baptism:
        tiempo = "Navidad"
        tiempo_tag = "Tiempos Litúrgicos: Navidad"
        color_key = "Blanco"
        if d.month == 12 and d.day == 25:
            temporal_title = "Solemnidad de la Natividad del Señor (Navidad)"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            extra_tags.append("Solemnidades y Fiestas: Natividad del Señor")
            extra_keywords.extend(["nacido un salvador", "navidad", "belen"])
            citas_dia = ["Salmo 96", "Salmo 98", "Lc 2", "Jn 1"]
        elif d == holy_family:
            temporal_title = "Fiesta de la Sagrada Familia de Jesús, María y José"
            temporal_grado = "Fiesta del Señor"
            temporal_rango = 2
            extra_tags.append("Virgen María")
            citas_dia = ["Salmo 128", "Mt 2", "Lc 2"]
        elif d == epiphany_cl:
            temporal_title = "Solemnidad de la Epifanía del Señor"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            ambito = "Chile"
            extra_tags.append("Solemnidades y Fiestas: Epifanía del Señor")
            citas_dia = ["Salmo 72", "Mt 2"]
        elif d == baptism:
            temporal_title = "Fiesta del Bautismo del Señor"
            temporal_grado = "Fiesta del Señor"
            temporal_rango = 2
            citas_dia = ["Salmo 29", "Mt 3", "Mc 1", "Lc 3"]
        elif d.month == 12 and 26 <= d.day <= 31:
            temporal_title = f"Día {d.day - 24} dentro de la Octava de Navidad"
            temporal_grado = "Octava de Navidad"
            temporal_rango = 3
        else:
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de Navidad"
            temporal_rango = 5

    elif ash_wed <= d < palm_sunday:
        tiempo = "Cuaresma"
        tiempo_tag = "Tiempos Litúrgicos: Cuaresma"
        color_key = "Morado"
        if d == ash_wed:
            temporal_title = "Miércoles de Ceniza"
            temporal_grado = "Día penitencial universal"
            temporal_rango = 1
            extra_tags.append("Cantos Bíblicos: Salmos: Salmos Penitenciales")
            extra_keywords.extend(["miserere", "ceniza", "penitencial"])
            citas_dia = ["Salmo 51", "Mt 6"]
        elif d < ash_wed + datetime.timedelta(days=4):
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} después de Ceniza"
            temporal_grado = "Feria de Cuaresma"
            temporal_rango = 3
        else:
            lent_sun1 = ash_wed + datetime.timedelta(days=4)
            semana_num = ((d - lent_sun1).days // 7) + 1
            rom = ROMANOS[semana_num]
            if is_sunday:
                temporal_title = f"{rom} Domingo de Cuaresma"
                temporal_grado = "Domingo de Cuaresma"
                temporal_rango = 1
                color_key = "Rosado" if semana_num == 4 else "Morado"
                extra_tags.append("Cantos Bíblicos: Salmos: Salmos Penitenciales")
                if semana_num == 1:
                    citas_dia = ["Salmo 51", "Mt 4"]
                elif semana_num == 4 and ciclo_dom == "A":
                    citas_dia = ["Salmo 23", "Jn 9"]
                elif semana_num == 5 and ciclo_dom == "A":
                    citas_dia = ["Salmo 130", "Jn 11"]
            else:
                temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de la {rom} semana de Cuaresma"
                temporal_grado = "Feria de Cuaresma"
                temporal_rango = 3

    elif palm_sunday <= d < easter:
        tiempo = "Semana Santa"
        tiempo_tag = "Tiempos Litúrgicos: Semana Santa"
        temporal_rango = 1
        if d == palm_sunday:
            temporal_title = "Domingo de Ramos en la Pasión del Señor"
            temporal_grado = "Domingo de Semana Santa"
            color_key = "Rojo"
            extra_keywords.extend(["cruz", "crucificada", "ramos", "pasion"])
            citas_dia = ["Salmo 22", "Mt 21", "Flp 2"]
        elif d == holy_thursday:
            temporal_title = "Jueves Santo — Misa Vespertina de la Cena del Señor"
            temporal_grado = "Sagrado Triduo Pascual"
            color_key = "Blanco"
            extra_keywords.extend(["quedate", "amor", "pan", "cena", "mandamiento"])
            citas_dia = ["Salmo 116", "Jn 13", "1 Cor 11"]
        elif d == good_friday:
            temporal_title = "Viernes Santo — Celebración de la Pasión del Señor"
            temporal_grado = "Sagrado Triduo Pascual"
            color_key = "Rojo"
            extra_keywords.extend(["crucificada", "cruz", "miserere", "pasion"])
            citas_dia = ["Salmo 31", "Jn 18", "Jn 19"]
        elif d == holy_saturday:
            temporal_title = "Sábado Santo y Solemne Vigilia Pascual"
            temporal_grado = "Sagrado Triduo Pascual"
            color_key = "Blanco"
            extra_tags.append("Tiempos Litúrgicos: Pascua")
            extra_keywords.extend(["esperanza", "resurreccion", "aleluya"])
            citas_dia = ["Salmo 104", "Salmo 118", "Mt 28", "Mc 16", "Lc 24"]
        else:
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} Santo"
            temporal_grado = "Semana Santa"
            color_key = "Morado"

    elif easter <= d <= pentecost:
        tiempo = "Pascua"
        tiempo_tag = "Tiempos Litúrgicos: Pascua"
        semana_num = ((d - easter).days // 7) + 1
        rom = ROMANOS[min(semana_num, 7)]
        color_key = "Blanco"
        if d == easter:
            temporal_title = "Domingo de Resurrección del Señor (Pascua)"
            temporal_grado = "Solemnidad de Solemnidades"
            temporal_rango = 1
            extra_tags.append("Solemnidades y Fiestas: Domingo de Resurrección")
            extra_keywords.extend(["esperanza raudo vuelo", "resucito", "pascua"])
            citas_dia = ["Salmo 118", "Jn 20", "Col 3"]
        elif easter < d < easter + datetime.timedelta(days=7):
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de la Octava de Pascua"
            temporal_grado = "Solemnidad (Octava de Pascua)"
            temporal_rango = 1
            citas_dia = ["Salmo 118", "Lc 24"]
        elif d == easter + datetime.timedelta(days=7):
            temporal_title = "II Domingo de Pascua (de la Divina Misericordia · Fiesta de Cuasimodo en Chile)"
            temporal_grado = "Domingo de Pascua"
            temporal_rango = 1
            ambito = "Chile"
            extra_keywords.extend(["misericordia", "esperanza", "quedate"])
            citas_dia = ["Salmo 118", "Jn 20"]
        elif d == ascension_cl:
            temporal_title = "Solemnidad de la Ascensión del Señor"
            temporal_grado = "Solemnidad (VII Domingo de Pascua en Chile)"
            temporal_rango = 1
            ambito = "Chile"
            extra_tags.append("Solemnidades y Fiestas: Ascensión del Señor")
            citas_dia = ["Salmo 47", "Mt 28"]
        elif d == pentecost:
            tiempo = "Pentecostés"
            tiempo_tag = "Tiempos Litúrgicos: Pentecostés"
            temporal_title = "Solemnidad de Pentecostés"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            color_key = "Rojo"
            extra_tags.extend(["Espíritu Santo", "Solemnidades y Fiestas: Pentecostés"])
            extra_keywords.extend(["bienvenido seas", "espiritu santo", "paraclito"])
            citas_dia = ["Salmo 104", "Jn 20", "Hch 2"]
        elif is_sunday:
            temporal_title = f"{rom} Domingo de Pascua"
            temporal_grado = "Domingo de Pascua"
            temporal_rango = 1
            if semana_num == 3:
                extra_keywords.append("quedate con nosotros")
                citas_dia = ["Lc 24", "Salmo 16"]
            elif semana_num == 4:
                temporal_title = "IV Domingo de Pascua (Domingo del Buen Pastor)"
                extra_keywords.append("el senor es mi pastor")
                citas_dia = ["Salmo 23", "Jn 10"]
        else:
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de la {rom} semana de Pascua"
            temporal_grado = "Feria de Pascua"
            temporal_rango = 5

    else:
        # Tiempo Ordinario (1.ª etapa tras Bautismo o 2.ª etapa tras Pentecostés)
        tiempo = "Tiempo Ordinario"
        tiempo_tag = "Tiempos Litúrgicos: Tiempo Ordinario"
        color_key = "Verde"

        if d < ash_wed:
            # 1.ª parte del Tiempo Ordinario: semana I comienza el día siguiente al Bautismo del Señor
            start_ord1 = baptism + datetime.timedelta(days=1)
            # Primer domingo del Tiempo Ordinario es el II Domingo del T.O.
            first_sun_ord1 = start_ord1 + datetime.timedelta(days=(6 - start_ord1.weekday()) % 7)
            if d < first_sun_ord1:
                semana_num = 1
            else:
                semana_num = ((d - first_sun_ord1).days // 7) + 2
        else:
            # 2.ª parte del Tiempo Ordinario: contando hacia atrás desde el I Domingo de Adviento
            days_since_sunday = (d.weekday() + 1) % 7
            sunday_of_week = d - datetime.timedelta(days=days_since_sunday)
            weeks_before_advent = (adv1_this_year - sunday_of_week).days // 7
            semana_num = max(1, min(34, 35 - weeks_before_advent))

        rom = ROMANOS[semana_num]

        # Solemnidades y fiestas móviles del Señor tras Pentecostés
        if d == trinity:
            temporal_title = "Solemnidad de la Santísima Trinidad"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            color_key = "Blanco"
            extra_tags.append("Solemnidades y Fiestas: Santísima Trinidad")
            citas_dia = ["Jn 3", "Mt 28"]
        elif d == corpus_cl:
            temporal_title = "Solemnidad del Santísimo Cuerpo y Sangre de Cristo (Corpus Christi)"
            temporal_grado = "Solemnidad (Domingo en Chile)"
            temporal_rango = 1
            color_key = "Blanco"
            ambito = "Chile"
            extra_tags.append("Solemnidades y Fiestas: Corpus Christi")
            extra_keywords.extend(["quedate con nosotros", "cuerpo", "pan", "eucaristia"])
            citas_dia = ["Jn 6", "Salmo 116", "Lc 9"]
        elif d == sacred_heart:
            temporal_title = "Solemnidad del Sagrado Corazón de Jesús"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            color_key = "Blanco"
            extra_tags.append("Solemnidades y Fiestas: Sagrado Corazón de Jesús")
            extra_keywords.extend(["corazon", "pastor", "amor"])
            citas_dia = ["Salmo 23", "Mt 11", "Jn 19"]
        elif d == christ_the_king:
            temporal_title = "Solemnidad de Jesucristo, Rey del Universo (Cristo Rey)"
            temporal_grado = "Solemnidad"
            temporal_rango = 1
            color_key = "Blanco"
            extra_tags.append("Solemnidades y Fiestas: Cristo Rey")
            citas_dia = ["Salmo 23", "Mt 25", "Jn 18"]
        elif d == eternal_high_priest:
            temporal_title = "Fiesta de Jesucristo, Sumo y Eterno Sacerdote"
            temporal_grado = "Fiesta del Señor en Chile"
            temporal_rango = 2
            color_key = "Blanco"
            ambito = "Chile"
            citas_dia = ["Salmo 110", "Lc 22", "Jn 17"]
        elif d == mary_mother_church:
            temporal_title = "Bienaventurada Virgen María, Madre de la Iglesia"
            temporal_grado = "Memoria obligatoria"
            temporal_rango = 4
            color_key = "Blanco"
            extra_tags.append("Virgen María")
        elif d == immaculate_heart:
            temporal_title = "Inmaculado Corazón de la Bienaventurada Virgen María"
            temporal_grado = "Memoria obligatoria"
            temporal_rango = 4
            color_key = "Blanco"
            extra_tags.append("Virgen María")
        elif is_sunday:
            temporal_title = f"{rom} Domingo del Tiempo Ordinario"
            temporal_grado = "Domingo del Tiempo Ordinario"
            temporal_rango = 3
            # Citas evangélicas emblemáticas conectadas con obras del catálogo
            if ciclo_dom == "A":
                if semana_num == 4:
                    citas_dia = ["Mt 5"]
                    extra_keywords.append("bienaventurados")
                elif semana_num == 15:
                    citas_dia = ["Mt 13"]
                    extra_keywords.append("semilla")
                elif semana_num == 17:
                    citas_dia = ["Mt 13, 44"]
                    extra_keywords.append("el tesoro")
        else:
            temporal_title = f"{DIAS_SEMANA_ES[d.weekday()]} de la {rom} semana del Tiempo Ordinario"
            temporal_grado = "Feria"
            temporal_rango = 6

    # 2. Cruzar con el Santoral Fijo (Chile + Universal) según tabla de precedencia litúrgica
    fixed_entries = _fixed_entries_with_transfers(d, easter, palm_sunday, ash_wed)
    santoral_hoy = []
    winning_fixed = None

    for entry in fixed_entries:
        santoral_hoy.append(entry)
        if winning_fixed is None or entry["rango"] < winning_fixed["rango"]:
            winning_fixed = entry

    titulo_final = temporal_title
    grado_final = temporal_grado
    color_final = color_key
    ambito_final = ambito
    conmemoracion_secundaria = None

    if winning_fixed is not None:
        # Precedencia:
        # - En Triduo Pascual, Navidad, Pascua, Pentecostés, Miércoles de Ceniza o Domingos de Adviento/Cuaresma/Pascua (rango 1):
        #   prevalece siempre el día temporal (en Chile el 8 dic si cae en domingo de Adviento suele conservarse con indulto o trasladarse, mostramos ambos claramente).
        if d.month == 12 and d.day == 8:
            # En Chile la Inmaculada Concepción es feriado y fiesta nacional mariana de primer orden
            titulo_final = winning_fixed["nombre"]
            grado_final = winning_fixed["grado"]
            color_final = winning_fixed["color"]
            ambito_final = winning_fixed["ambito"]
            if is_sunday:
                conmemoracion_secundaria = temporal_title
        elif temporal_rango == 1:
            # Triduo, Octava de Pascua, Ceniza, Semana Santa y domingos de Adviento/Cuaresma/Pascua prevalecen siempre
            conmemoracion_secundaria = winning_fixed["nombre"]
        elif winning_fixed["rango"] < temporal_rango:
            titulo_final = winning_fixed["nombre"]
            grado_final = winning_fixed["grado"]
            color_final = winning_fixed["color"]
            ambito_final = winning_fixed["ambito"]
            if is_sunday:
                conmemoracion_secundaria = temporal_title
        elif winning_fixed["rango"] == temporal_rango and not is_sunday:
            titulo_final = winning_fixed["nombre"]
            grado_final = winning_fixed["grado"]
            color_final = winning_fixed["color"]
            ambito_final = winning_fixed["ambito"]
        else:
            conmemoracion_secundaria = winning_fixed["nombre"]

        # Aun cuando un santo coincida con domingo, conservamos sus pistas para sugerir su himno como santoral del día
        extra_tags.extend(winning_fixed.get("tags", []))
        extra_keywords.extend(winning_fixed.get("keywords", []))
        for c in winning_fixed.get("citas", []):
            if c not in citas_dia:
                citas_dia.append(c)

    mes_maria = is_mes_de_maria_chile(d)

    # 3. Rúbricas musicales de la Misa (Gloria y Aleluya)
    es_solemnidad_o_fiesta = any(
        w in grado_final.lower() for w in ("solemnidad", "fiesta", "octava")
    )
    en_cuaresma_o_semana_santa = tiempo in ("Cuaresma", "Semana Santa")
    tiene_aleluya = not en_cuaresma_o_semana_santa or d == holy_saturday
    if d == good_friday:
        tiene_gloria = False
        tiene_aleluya = False
    elif d in (holy_thursday, holy_saturday):
        tiene_gloria = True
    elif en_cuaresma_o_semana_santa:
        tiene_gloria = es_solemnidad_o_fiesta
    elif tiempo == "Adviento":
        tiene_gloria = es_solemnidad_o_fiesta
    else:
        tiene_gloria = is_sunday or es_solemnidad_o_fiesta

    if not tiene_aleluya:
        nota_rubrica = "En Cuaresma se omite el Aleluya (se canta aclamación antes del Evangelio) y no se canta el Gloria salvo en solemnidades o fiestas."
    elif not tiene_gloria and tiempo == "Adviento":
        nota_rubrica = "En los domingos y ferias de Adviento se omite el Gloria (reservándolo para Navidad e Inmaculada); sí se canta el Aleluya."
    elif tiene_gloria:
        nota_rubrica = "Hoy corresponde cantar el Gloria y el Aleluya en la celebración de la Eucaristía."
    else:
        nota_rubrica = "En ferias ordinarias y memorias no se canta el Gloria; sí se canta el Aleluya antes del Evangelio."

    return {
        "fecha": d.isoformat(),
        "fecha_obj": d,
        "fecha_humana": format_human_date(d),
        "dia_semana": DIAS_SEMANA_ES[d.weekday()],
        "es_domingo": is_sunday,
        "anio_liturgico": lit_year,
        "ciclo_dominical": ciclo_dom,
        "ciclo_ferial": ciclo_fer,
        "tiempo": tiempo,
        "tiempo_tag": tiempo_tag,
        "semana_num": semana_num,
        "semana_romana": ROMANOS[semana_num] if (semana_num and 0 < semana_num < len(ROMANOS)) else None,
        "titulo": titulo_final,
        "subtitulo_conmemoracion": conmemoracion_secundaria,
        "temporal_titulo": temporal_title,
        "grado": grado_final,
        "ambito": ambito_final,
        "color": COLORES_LITURGICOS.get(color_final, COLORES_LITURGICOS["Verde"]),
        "santoral": santoral_hoy,
        "mes_de_maria_chile": mes_maria,
        "citas_dia": citas_dia,
        "match_tags": list(dict.fromkeys(extra_tags)),
        "match_keywords": list(dict.fromkeys(extra_keywords)),
        "rubricas": {
            "gloria": tiene_gloria,
            "aleluya": tiene_aleluya,
            "nota": nota_rubrica,
        },
    }


def _norm(txt: str) -> str:
    return unidecode((txt or "").lower()).strip()


def match_songs_for_day(day_info: Dict[str, Any], all_songs: List[Any]) -> Dict[str, Any]:
    """
    Cruza la ficha litúrgica de `day_info` con las obras del catálogo (`Cancion`),
    clasificándolas en:
      1. `propios`: coincidencia directa con el santo/solemnidad, cita bíblica o temática propia del día.
      2. `tiempo`: cantos propios del tiempo litúrgico actual.
      3. `ordinario`: cantos del Ordinario de la Misa compatibles con las rúbricas del día.
    """
    propios: List[Dict[str, Any]] = []
    tiempo_list: List[Dict[str, Any]] = []
    ordinario: List[Dict[str, Any]] = []
    devocion_maria: List[Dict[str, Any]] = []
    seen_ids = set()

    keywords_norm = [_norm(k) for k in day_info.get("match_keywords", []) if k]
    citas_norm = [_norm(c) for c in day_info.get("citas_dia", []) if c]
    match_tags = set(day_info.get("match_tags", []))
    tiempo_tag = day_info.get("tiempo_tag", "")
    rubricas = day_info.get("rubricas", {})

    # Paso 1: Propios del día (Santoral, Solemnidad, Salmo / Evangelio del día)
    for s in all_songs:
        s_tags = set(s.tags or [])
        s_title_norm = _norm(s.titulo)
        s_desc_norm = _norm(s.descripcion or "")
        s_letra_norm = _norm(s.letra or "")
        motivo = None

        # A. Coincidencia por palabra clave específica del santo/fiesta (ej. "virgen del carmen", "san francisco javier", "el tesoro")
        for kw in keywords_norm:
            if len(kw) >= 4 and (kw in s_title_norm or kw in s_desc_norm):
                if day_info.get("santoral"):
                    motivo = f"Propio / Santoral: {day_info['santoral'][0]['nombre']}"
                else:
                    motivo = f"Propio de hoy: {day_info['titulo']}"
                break

        # B. Coincidencia por Solemnidad o Fiesta etiquetada
        if not motivo:
            common_sol = [t for t in match_tags if t.startswith("Solemnidades y Fiestas:") and t in s_tags]
            if common_sol:
                motivo = common_sol[0].split(":", 1)[1].strip()

        # C. Coincidencia por Cita Bíblica o Salmo del día (con límite de palabra: "mt 2" no debe calzar con "mt 25")
        if not motivo and citas_norm:
            for cita in citas_norm:
                if not cita:
                    continue
                pat = re.compile(r'(?<![a-z0-9])' + re.escape(cita) + r'(?![0-9])')
                if pat.search(s_letra_norm) or pat.search(s_desc_norm) or pat.search(s_title_norm):
                    motivo = f"Lectura / Salmo del día ({cita.title()})"
                    break

        # D. Coincidencia temática fuerte (Virgen María en fiestas marianas / Mes de María; Santos en fiestas de santos; Espíritu Santo)
        if not motivo:
            if "Espíritu Santo" in match_tags and "Espíritu Santo" in s_tags:
                motivo = "Secuencia / Himno al Espíritu Santo"
            elif "Virgen María" in match_tags and "Virgen María" in s_tags:
                motivo = "Canto mariano para la celebración de hoy"
            elif "Santos" in match_tags and "Santos" in s_tags:
                # Si es memoria de un santo específico distinto de San Francisco Javier, evitar sugerir el himno propio de SFJ salvo el 3 dic o 31 jul
                if "francisco javier" in s_title_norm and not any("francisco javier" in kw for kw in keywords_norm):
                    motivo = None
                else:
                    motivo = "Repertorio de Santos"
            elif "Cantos Bíblicos: Salmos: Salmos Penitenciales" in match_tags and "Cantos Bíblicos: Salmos: Salmos Penitenciales" in s_tags:
                motivo = "Salmo penitencial de Cuaresma"

        if motivo:
            propios.append({"obra": s, "motivo": motivo})
            seen_ids.add(s.id)

    # Paso 2: Cantos del Tiempo Litúrgico actual
    for s in all_songs:
        if s.id in seen_ids:
            continue
        s_tags = s.tags or []
        if any(t == tiempo_tag or t.startswith(tiempo_tag + ":") for t in s_tags):
            # Si es Ordinario puro (Kyrie/Santo/Cordero), dejarlo para la sección Ordinario salvo que sea canto de entrada/comunión
            es_ordinario_fijo = any(
                t in ("Santa Misa: Señor ten Piedad", "Santa Misa: Gloria", "Santa Misa: Santo", "Santa Misa: Cordero de Dios")
                for t in s_tags
            )
            if not es_ordinario_fijo:
                tiempo_list.append({"obra": s, "motivo": f"Tiempo de {day_info['tiempo']}"})
                seen_ids.add(s.id)

    # Priorizar coincidencias exactas (himno propio del santo/fiesta) sobre las temáticas
    def _strength(item: Dict[str, Any]) -> int:
        mot = item["motivo"]
        if mot.startswith("Propio"):
            return 0
        if mot.startswith("Lectura"):
            return 2
        if mot.startswith(("Canto mariano", "Repertorio", "Salmo penitencial", "Secuencia")):
            return 3
        return 1
    propios.sort(key=_strength)

    # Devoción paralela del Mes de María en Chile (separada de la liturgia de Adviento / Tiempo Ordinario)
    if day_info.get("mes_de_maria_chile"):
        for s in all_songs:
            if s.id not in seen_ids and "Virgen María" in (s.tags or []):
                devocion_maria.append({"obra": s, "motivo": "Devoción del Mes de María (8 nov – 8 dic)"})

    # Paso 3: Ordinario de la Santa Misa (filtrando Gloria y Aleluya según rúbricas del día)
    orden_misa_Partes = [
        ("Santa Misa: Señor ten Piedad", "Señor, ten Piedad", True),
        ("Santa Misa: Gloria", "Gloria", bool(rubricas.get("gloria", True))),
        ("Santa Misa: Aleluya", "Aleluya", bool(rubricas.get("aleluya", True))),
        ("Santa Misa: Santo", "Santo", True),
        ("Santa Misa: Cordero de Dios", "Cordero de Dios", True),
    ]
    for tag_misa, label_misa, allowed in orden_misa_Partes:
        if not allowed:
            continue
        for s in all_songs:
            if s.id in seen_ids:
                continue
            if tag_misa in (s.tags or []):
                ordinario.append({"obra": s, "motivo": f"Ordinario de la Misa · {label_misa}"})
                seen_ids.add(s.id)

    return {
        "propios": propios,
        "tiempo": tiempo_list,
        "ordinario": ordinario,
        "devocion_maria": devocion_maria,
        "total_sugeridas": len(propios) + len(tiempo_list) + len(ordinario),
    }


def get_upcoming_highlights(from_date: Optional[datetime.date] = None, days_ahead: int = 365, limit: int = 12) -> List[Dict[str, Any]]:
    """
    Devuelve los próximos hitos litúrgicos relevantes (Solemnidades, Fiestas chilenas,
    inicio de tiempos fuertes y santos destacados) a partir de `from_date`.
    """
    start = from_date or get_chile_today()
    highlights = []
    for offset in range(0, days_ahead + 1):
        d = start + datetime.timedelta(days=offset)
        info = get_liturgical_day(d)
        grado_low = info["grado"].lower()
        is_key_chilean = info["ambito"] == "Chile" and (
            "solemnidad" in grado_low or "fiesta" in grado_low or "memoria obligatoria en chile" in grado_low or (d.month == 11 and d.day == 8)
        )
        is_major = (
            "solemnidad" in grado_low
            or "triduo" in grado_low
            or "ceniza" in info["titulo"].lower()
            or "ramos" in info["titulo"].lower()
            or info["titulo"].startswith("I Domingo de ")
            or (d.month == 12 and d.day == 3)   # San Francisco Javier
            or (d.month == 7 and d.day == 13)   # Santa Teresa de los Andes
            or (d.month == 8 and d.day == 18)   # San Alberto Hurtado
            or is_key_chilean
        )
        if is_major:
            highlights.append({
                "fecha": info["fecha"],
                "fecha_corta": f"{d.day} {MESES_ES[d.month][:3]}.",
                "anio": d.year,
                "titulo": info["titulo"],
                "grado": info["grado"],
                "ambito": info["ambito"],
                "color": info["color"],
                "es_hoy": (offset == 0),
            })
            if len(highlights) >= limit:
                break
    return highlights


def get_seasonal_theme(target_date: Optional[datetime.date] = None) -> Optional[str]:
    """
    Devuelve el identificador de motivo visual estacional activo para la fecha en Chile.
    Actualmente activa 'navidad' de forma automática durante Nochebuena y toda la Octava de Navidad (24 dic – 1 ene).
    """
    d = target_date or get_chile_today()
    if (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day == 1):
        return "navidad"
    return None


def get_featured_playlist_for_day(
    day_info: Dict[str, Any],
    all_songs: List[Any],
    target_date: Optional[datetime.date] = None,
) -> Optional[Dict[str, Any]]:
    """
    Elige automáticamente la playlist recomendada del catálogo para el tiempo litúrgico,
    octava o fiesta del día (Nochebuena/Navidad, Semana Santa, Pascua, Pentecostés,
    Corpus Christi, Fiestas Marianas / Mes de María, Cuaresma, Adviento, Santos, etc.).
    """
    if not day_info or not all_songs:
        return None

    d = target_date or datetime.date.fromisoformat(day_info["fecha"])
    tiempo = day_info.get("tiempo") or ""
    grado_low = (day_info.get("grado") or "").lower()
    titulo_dia = day_info.get("titulo") or ""
    titulo_low = unidecode(titulo_dia.lower())
    match_tags = set(day_info.get("match_tags") or [])
    tema_estacional = get_seasonal_theme(d)

    def songs_with_tag(tag_name: str) -> List[Any]:
        return [
            s for s in all_songs
            if any(t == tag_name or t.startswith(tag_name + ":") for t in (s.tags or []))
        ]

    # 1. Nochebuena (24 dic), Octava de Navidad (25 dic – 1 ene) y Tiempo de Navidad
    if (d.month == 12 and d.day == 24) or tiempo == "Navidad":
        nav_songs = songs_with_tag("Tiempos Litúrgicos: Navidad")
        if nav_songs:
            if d.month == 12 and d.day == 24:
                kicker = "Nochebuena · Vigilia de Navidad"
                sub = "Cantos para preparar y celebrar el nacimiento del Señor en esta Nochebuena."
            elif (d.month == 12 and d.day >= 25) or (d.month == 1 and d.day == 1):
                kicker = "Octava de Navidad"
                sub = "Repertorio navideño para celebrar al Señor durante toda la Octava de Navidad."
            else:
                kicker = "Tiempo de Navidad"
                sub = "Cantos del Tiempo de Navidad para la liturgia y la oración."
            return {
                "kicker": kicker,
                "titulo": "Playlist recomendada · Navidad",
                "subtitulo": sub,
                "tag": "Tiempos Litúrgicos: Navidad",
                "cta": "Abrir playlist de Navidad",
                "canciones": nav_songs[:4],
                "total_canciones": len(nav_songs),
                "es_destacado": True,
                "tema_estacional": tema_estacional,
                "color_hex": "#b89020",
            }

    # 2. Semana Santa (Domingo de Ramos a Sábado Santo)
    if tiempo == "Semana Santa":
        ss_songs = songs_with_tag("Tiempos Litúrgicos: Semana Santa")
        if ss_songs:
            return {
                "kicker": "Semana Santa",
                "titulo": "Playlist recomendada · Semana Santa",
                "subtitulo": "Himnos para acompañar la Pasión y el Triduo Pascual del Señor.",
                "tag": "Tiempos Litúrgicos: Semana Santa",
                "cta": "Abrir playlist de Semana Santa",
                "canciones": ss_songs[:4],
                "total_canciones": len(ss_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": day_info["color"]["hex"],
            }

    # 3. Pentecostés (domingo y solemnidad)
    if "pentecostes" in titulo_low or "Solemnidades y Fiestas: Pentecostés" in match_tags:
        es_songs = songs_with_tag("Espíritu Santo")
        if es_songs:
            return {
                "kicker": "Solemnidad de Pentecostés",
                "titulo": "Playlist recomendada · Espíritu Santo",
                "subtitulo": "Himnos de invocación y alabanza al Espíritu Santo para Pentecostés.",
                "tag": "Espíritu Santo",
                "cta": "Abrir playlist del Espíritu Santo",
                "canciones": es_songs[:4],
                "total_canciones": len(es_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#b02a2a",
            }

    # 4. Corpus Christi / Fiestas Eucarísticas
    if "cuerpo y la sangre" in titulo_low or "corpus christi" in titulo_low or "sagrado corazon" in titulo_low:
        euc_songs = songs_with_tag("Adoración Eucarística")
        if euc_songs:
            return {
                "kicker": titulo_dia,
                "titulo": "Playlist recomendada · Adoración Eucarística",
                "subtitulo": "Cantos de adoración y visita al Santísimo Sacramento.",
                "tag": "Adoración Eucarística",
                "cta": "Abrir playlist Eucarística",
                "canciones": euc_songs[:4],
                "total_canciones": len(euc_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#b89020",
            }

    # 5. Pascua y Octava de Pascua
    if tiempo == "Pascua":
        pas_songs = songs_with_tag("Tiempos Litúrgicos: Pascua")
        if pas_songs:
            es_octava = "octava" in grado_low or "resurreccion" in titulo_low
            return {
                "kicker": "Octava de Pascua" if es_octava else "Tiempo Pascual",
                "titulo": "Playlist recomendada · Pascua",
                "subtitulo": "Cantos pascuales para celebrar la Resurrección del Señor.",
                "tag": "Tiempos Litúrgicos: Pascua",
                "cta": "Abrir playlist de Pascua",
                "canciones": pas_songs[:4],
                "total_canciones": len(pas_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#b89020",
            }

    # 6. Solemnidades y Fiestas Marianas (Virgen del Carmen, Asunción, Inmaculada, Anunciación...) o Mes de María
    es_fiesta_mariana = ("Virgen María" in match_tags) and any(
        w in grado_low for w in ("solemnidad", "fiesta")
    )
    if es_fiesta_mariana or day_info.get("mes_de_maria_chile"):
        mar_songs = songs_with_tag("Virgen María")
        if mar_songs:
            kicker = titulo_dia if es_fiesta_mariana else "Mes de María en Chile"
            sub = (
                "Cantos e himnos a la Virgen María para celebrar su fiesta."
                if es_fiesta_mariana
                else "Repertorio mariano recomendado durante el Mes de María (8 nov – 8 dic)."
            )
            return {
                "kicker": kicker,
                "titulo": "Playlist recomendada · Virgen María",
                "subtitulo": sub,
                "tag": "Virgen María",
                "cta": "Abrir playlist Mariana",
                "canciones": mar_songs[:4],
                "total_canciones": len(mar_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#b89020",
            }

    # 7. Cuaresma
    if tiempo == "Cuaresma":
        cua_songs = songs_with_tag("Tiempos Litúrgicos: Cuaresma")
        if cua_songs:
            return {
                "kicker": "Tiempo de Cuaresma",
                "titulo": "Playlist recomendada · Cuaresma",
                "subtitulo": "Salmos penitenciales e himnos para el camino cuaresmal.",
                "tag": "Tiempos Litúrgicos: Cuaresma",
                "cta": "Abrir playlist de Cuaresma",
                "canciones": cua_songs[:4],
                "total_canciones": len(cua_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#6b3fa0",
            }

    # 8. Adviento (cuando no aplica Mes de María o ya pasado el 8 dic)
    if tiempo == "Adviento":
        adv_songs = songs_with_tag("Tiempos Litúrgicos: Adviento")
        if adv_songs:
            return {
                "kicker": "Tiempo de Adviento",
                "titulo": "Playlist recomendada · Adviento",
                "subtitulo": "Cantos de esperanza y espera vigilante para el Adviento.",
                "tag": "Tiempos Litúrgicos: Adviento",
                "cta": "Abrir playlist de Adviento",
                "canciones": adv_songs[:4],
                "total_canciones": len(adv_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": "#6b3fa0",
            }

    # 9. San Francisco Javier (3 dic) o Solemnidad de Todos los Santos (1 nov)
    if (d.month == 12 and d.day == 3) or (d.month == 11 and d.day == 1):
        san_songs = songs_with_tag("Santos")
        if san_songs:
            return {
                "kicker": titulo_dia,
                "titulo": "Playlist recomendada · Santos",
                "subtitulo": "Cantos dedicados a los santos en esta celebración.",
                "tag": "Santos",
                "cta": "Abrir playlist de Santos",
                "canciones": san_songs[:4],
                "total_canciones": len(san_songs),
                "es_destacado": True,
                "tema_estacional": None,
                "color_hex": day_info["color"]["hex"],
            }

    # 10. Tiempo Ordinario: acceso discreto a la playlist del Tiempo Ordinario / Liturgia de las Horas
    ord_songs = songs_with_tag("Tiempos Litúrgicos: Tiempo Ordinario")
    if ord_songs:
        return {
            "kicker": f"Tiempo Ordinario · {titulo_dia}",
            "titulo": "Playlist sugerida · Tiempo Ordinario",
            "subtitulo": "Cantos para las celebraciones del Tiempo Ordinario.",
            "tag": "Tiempos Litúrgicos: Tiempo Ordinario",
            "cta": "Abrir playlist",
            "canciones": ord_songs[:4],
            "total_canciones": len(ord_songs),
            "es_destacado": False,
            "tema_estacional": None,
            "color_hex": "#2e7d47",
        }

    return None
