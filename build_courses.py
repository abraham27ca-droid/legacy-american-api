#!/usr/bin/env python3
"""
LEGACY AMERICAN — Capa de CURSOS como CONECTOR (órdenes del propietario
2026-12-10 23:52–23:53 PST).

MODELO (no vendedor): la API y la web solo dan la INFORMACIÓN de cursos
verificados con su fuente; el estudiante paga su curso AL PROVEEDOR,
fuera de la plataforma; LEGACY AMERICAN puede ganar legalmente una
comisión/referido pagada por el proveedor (documentado en las normas);
no se venden cursos propios ni se cobra por la información.

ESTÁNDAR DE COMPLETITUD (obligatorio, Ley Fundacional): un registro de
curso solo se SIRVE si tiene COMPLETOS y verificados contra su fuente
los seis campos: proveedor, costo o gratuidad, duración, modalidad
(en línea/presencial), requisitos y enlace al proveedor. El que tenga
datos incompletos NO se sirve: va a cursos-cuarentena.json hasta
completarse contra su fuente.

Este script evalúa los candidatos verificados (su sitio oficial
respondió 200 al momento de la verificación), campo por campo, y
escribe la cuarentena con los campos faltantes de cada uno. Cuando un
curso individual cumpla los seis campos, se escribe como registro
(category "education") en una parte nueva de data/.
"""
import json
import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REQUIRED = ["proveedor", "costo", "duracion", "modalidad",
            "requisitos", "enlace"]

# Candidatos verificados el 2026-12-10 (HTTP 200 de su sitio oficial).
# Son PLATAFORMAS/programas: su duración y requisitos varían por curso,
# así que como registros de curso individual quedan INCOMPLETOS y van a
# cuarentena hasta verificarse curso por curso contra el proveedor.
CANDIDATES = [
    {"nombre": "Capacítate para el Empleo (Fundación Carlos Slim)",
     "pais": "MX", "enlace": "https://capacitateparaelempleo.org",
     "proveedor": "Fundación Carlos Slim", "costo": "Gratuito",
     "modalidad": "En línea"},
    {"nombre": "Aprende.org (Fundación Carlos Slim)", "pais": "MX",
     "enlace": "https://aprende.org",
     "proveedor": "Fundación Carlos Slim", "costo": "Gratuito",
     "modalidad": "En línea"},
    {"nombre": "SENA — Servicio Nacional de Aprendizaje", "pais": "CO",
     "enlace": "https://www.sena.edu.co", "proveedor": "SENA (Gobierno de Colombia)",
     "costo": "Gratuito", "modalidad": "En línea y presencial"},
    {"nombre": "SEPE — formación (con FUNDAE)", "pais": "ES",
     "enlace": "https://www.sepe.es",
     "proveedor": "SEPE / FUNDAE (Gobierno de España)",
     "costo": "Gratuito (formación subvencionada)",
     "modalidad": "En línea y presencial"},
    {"nombre": "SENCE — Servicio Nacional de Capacitación y Empleo",
     "pais": "CL", "enlace": "https://sence.gob.cl",
     "proveedor": "SENCE (Gobierno de Chile)",
     "costo": "Gratuito (programas estatales)",
     "modalidad": "En línea y presencial"},
    {"nombre": "SWAYAM (Gobierno de la India)", "pais": "IN",
     "enlace": "https://swayam.gov.in",
     "proveedor": "Ministerio de Educación de la India",
     "costo": "Gratuito", "modalidad": "En línea"},
    {"nombre": "FUN-MOOC (France Université Numérique)", "pais": "FR",
     "enlace": "https://www.fun-mooc.fr",
     "proveedor": "France Université Numérique",
     "costo": "Gratuito", "modalidad": "En línea"},
    {"nombre": "Khan Academy", "pais": "US",
     "enlace": "https://www.khanacademy.org",
     "proveedor": "Khan Academy", "costo": "Gratuito",
     "modalidad": "En línea"},
    {"nombre": "Saylor Academy", "pais": "US",
     "enlace": "https://www.saylor.org", "proveedor": "Saylor Academy",
     "costo": "Gratuito", "modalidad": "En línea"},
    {"nombre": "GCFGlobal (GCF Learn Free)", "pais": "US",
     "enlace": "https://edu.gcfglobal.org",
     "proveedor": "Goodwill Community Foundation Global",
     "costo": "Gratuito", "modalidad": "En línea"},
    {"nombre": "Coursera (cursos en auditoría gratuita)", "pais": "US",
     "enlace": "https://www.coursera.org", "proveedor": "Coursera",
     "costo": "Mixto: auditoría gratuita y cursos pagados",
     "modalidad": "En línea"},
    {"nombre": "edX (cursos en auditoría gratuita)", "pais": "US",
     "enlace": "https://www.edx.org", "proveedor": "edX (2U)",
     "costo": "Mixto: auditoría gratuita y cursos pagados",
     "modalidad": "En línea"},
    {"nombre": "Alison", "pais": "IE", "enlace": "https://alison.com",
     "proveedor": "Alison", "costo": "Gratuito",
     "modalidad": "En línea"},
    {"nombre": "National Careers Service — cursos (Reino Unido)",
     "pais": "GB", "enlace": "https://nationalcareers.service.gov.uk",
     "proveedor": "Gobierno del Reino Unido",
     "costo": "Gratuito (programas estatales)",
     "modalidad": "En línea y presencial"},
]


def url_ok(url):
    try:
        out = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-L",
             "--max-time", "25", "-A",
             "LegacyAmericanAPI-CoursesCheck/1.0", url],
            capture_output=True, text=True, timeout=30)
        return out.stdout.strip() == "200"
    except Exception:
        return False


def main():
    served, quarantine = [], []
    for cand in CANDIDATES:
        fields = {
            "proveedor": cand.get("proveedor"),
            "costo": cand.get("costo"),
            "duracion": cand.get("duracion"),
            "modalidad": cand.get("modalidad"),
            "requisitos": cand.get("requisitos"),
            "enlace": cand["enlace"] if url_ok(cand["enlace"]) else None,
        }
        missing = [k for k in REQUIRED if not fields.get(k)]
        entry = {"nombre": cand["nombre"], "pais": cand["pais"],
                 "campos": fields, "faltantes": missing,
                 "motivo": ("Es una plataforma/programa: la duración y "
                            "los requisitos varían por curso; se sirve "
                            "cuando cada curso individual se verifique "
                            "completo contra el proveedor."
                            if missing else "")}
        if missing:
            quarantine.append(entry)
        else:
            served.append(entry)
        print(f"[{cand['pais']}] {cand['nombre']}: "
              f"{'SERVIDO' if not missing else 'CUARENTENA ' + str(missing)}",
              flush=True)
    with open(os.path.join(BASE_DIR, "cursos-cuarentena.json"), "w",
              encoding="utf-8") as f:
        json.dump(quarantine, f, ensure_ascii=False, indent=1)
    print(f"Cursos servidos: {len(served)} | en cuarentena: "
          f"{len(quarantine)} (cursos-cuarentena.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
