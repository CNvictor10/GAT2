"""Request-language selection and translated text helpers."""

from flask import request

from backend.lenguajes import obtener_texto


IDIOMAS_DISPONIBLES = ('es', 'en', 'zh')


def idioma_de_solicitud():
    preferencias = request.accept_languages
    idioma = preferencias.best_match(IDIOMAS_DISPONIBLES)
    if idioma:
        return idioma
    for etiqueta, calidad in preferencias:
        idioma_base = etiqueta.lower().replace('_', '-').split('-', 1)[0]
        if calidad > 0 and idioma_base in IDIOMAS_DISPONIBLES:
            return idioma_base
    return 'es'


def locale_de_solicitud():
    return {'es': 'es-PE', 'en': 'en-US', 'zh': 'zh-TW'}.get(idioma_de_solicitud(), 'es-PE')


def t(clave):
    return obtener_texto(clave, idioma_de_solicitud())
