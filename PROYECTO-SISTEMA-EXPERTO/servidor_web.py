# servidor web del sistema experto: muestra la interfaz y responde las consultas con el motor de inferencia

import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from motor_inferencia_mascotas import (Motor, PREGUNTAS, ENFERMEDAD_NOMBRE, INFO,
                                       HECHO_DE, HECHOS, SINTOMAS, ORDEN_URGENCIA)

DIRECCION = "0.0.0.0"  
PUERTO = 8000
CARPETA = os.path.dirname(os.path.abspath(__file__))
TAMAÑO_MAXIMO = 100_000  
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.connect(("8.8.8.8", 80))
    ip_local = s.getsockname()[0]

class FaltaRespuesta(Exception):  # detiene el motor cuando necesita una respuesta que todavia no se tiene
    def __init__(self, predicado, numero):
        super().__init__(predicado)
        self.predicado = predicado
        self.numero = numero


def leer_respuestas(datos):  # revisa que las respuestas recibidas tengan el formato correcto
    respuestas = datos.get("respuestas", [])
    if not isinstance(respuestas, list):
        raise ValueError("Las respuestas deben ser una lista")
    contestadas = {}
    for respuesta in respuestas:
        if not isinstance(respuesta, dict) or not isinstance(respuesta.get("predicado"), str) \
                or not isinstance(respuesta.get("valor"), bool):
            raise ValueError("Respuesta con formato incorrecto")
        contestadas[respuesta["predicado"]] = respuesta["valor"]
    return contestadas


def resultado_para_web(motor, resultados):  # convierte las enfermedades encontradas en datos para la pagina
    resultados.sort(key=lambda resultado: ORDEN_URGENCIA[INFO[resultado[0]][4]])
    enfermedades = []
    for enfermedad, prueba in resultados:
        urgencia = INFO[enfermedad][4]
        codigo = HECHO_DE.get(enfermedad)
        fuente = None
        if codigo:
            fuente = HECHOS[codigo][2].replace("MC2015", "Muñoz et al. (2015)").replace("ER2014", "Esquivel y Reyes (2014)")
        enfermedades.append({
            "nombre": ENFERMEDAD_NOMBRE[enfermedad],
            "urgencia": urgencia,
            "sintomas": [SINTOMAS.get(sintoma, sintoma) for sintoma in motor.perfil(enfermedad)],
            "regla": prueba.origen,
            "codigo_hecho": codigo,
            "fuente": fuente,
            "recomendar_veterinario": urgencia != "baja",
        })
    return {"tipo": "resultado", "preguntas_respondidas": len(motor.preguntadas), "enfermedades": enfermedades}


def procesar_consulta(datos):  # repite la consulta con las respuestas dadas y devuelve la siguiente pregunta o el resultado
    especie = datos.get("especie")
    if especie not in ("perro", "gato"):
        raise ValueError("La especie debe ser perro o gato")
    contestadas = leer_respuestas(datos)

    def preguntar(predicado, numero):  # usa la respuesta guardada o detiene el motor para pedirla
        if predicado in contestadas:
            return contestadas[predicado]
        raise FaltaRespuesta(predicado, numero)

    motor = Motor(preguntar=preguntar)
    motor.guardar_hecho("Perro", especie == "perro")
    motor.guardar_hecho("Gato", especie == "gato")
    try:
        resultados = motor.diagnosticar()
    except FaltaRespuesta as falta:
        return {"tipo": "pregunta", "predicado": falta.predicado, "numero": falta.numero,
                "texto": PREGUNTAS.get(falta.predicado, f"¿Presenta {falta.predicado}?")}
    return resultado_para_web(motor, resultados)


class Manejador(BaseHTTPRequestHandler):
    def responder(self, codigo, contenido, tipo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(contenido)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(contenido)

    def responder_json(self, codigo, datos):
        contenido = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.responder(codigo, contenido, "application/json; charset=utf-8")

    def do_GET(self):  # entrega la pagina
        if self.path in ("/", "/index.html", "/interfaz.html"):
            with open(os.path.join(CARPETA, "interfaz.html"), "rb") as archivo:
                self.responder(200, archivo.read(), "text/html; charset=utf-8")
        else:
            self.responder_json(404, {"error": "No encontrado"})

    def do_POST(self):  # recibe las respuestas y devuelve la siguiente pregunta o el resultado
        if self.path != "/api/consulta":
            self.responder_json(404, {"error": "No encontrado"})
            return
        try:
            largo = int(self.headers.get("Content-Length", 0))
            if largo <= 0 or largo > TAMAÑO_MAXIMO:
                raise ValueError("Tamaño de la petición no válido")
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
            if not isinstance(datos, dict):
                raise ValueError("La petición debe ser un objeto JSON")
            self.responder_json(200, procesar_consulta(datos))
        except (ValueError, UnicodeDecodeError) as error:
            self.responder_json(400, {"error": str(error)})


if __name__ == "__main__":
    servidor = ThreadingHTTPServer((DIRECCION, PUERTO), Manejador)
    print(f"Interfaz disponible en http://{DIRECCION}:{PUERTO} ")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
