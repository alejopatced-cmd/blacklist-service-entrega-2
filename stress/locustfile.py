"""
stress/locustfile.py
--------------------
Prueba de estres de la Entrega 4 (Monitoreo Continuo con New Relic).

Simula usuarios que usan el microservicio de lista negra con esta mezcla:
  - 30 %  POST /blacklists               agregar un email (escritura en BD, 201)
  - 40 %  GET  /blacklists/<email>       consultar un email que SI esta (lectura en BD, 200)
  - 15 %  GET  /blacklists/<email>       consultar un email que NO esta (lectura en BD, 200)
  -  8 %  GET  /blacklists/<email>       token invalido (401, sin tocar la BD)
  -  7 %  POST /blacklists               cuerpo invalido (400, sin tocar la BD)

Los 401 y 400 son respuestas ESPERADAS de la API: Locust los cuenta como exito
para que su reporte solo muestre fallas reales (5xx, timeouts). New Relic los
ve como respuestas normales; las excepciones (500) si aparecen como errores.

El token NO va en el codigo: se lee de la variable de entorno BLACKLIST_TOKEN.

Uso (PowerShell, desde la raiz del repo, con el venv activo):
  $env:BLACKLIST_TOKEN = "<token de Secrets Manager>"
  locust -f stress/locustfile.py --host http://<dns-del-alb>
  # abrir http://localhost:8089
"""
import os
import random
import uuid

from locust import HttpUser, between, task

TOKEN = os.environ.get("BLACKLIST_TOKEN", "")
if not TOKEN:
    raise SystemExit("Define la variable de entorno BLACKLIST_TOKEN antes de correr Locust.")

AUTH = {"Authorization": f"Bearer {TOKEN}"}
BAD_AUTH = {"Authorization": "Bearer token-invalido"}
APP_UUID = "11111111-1111-1111-1111-111111111111"


class BlacklistUser(HttpUser):
    # Pausa entre peticiones de un mismo usuario (segundos)
    wait_time = between(0.5, 2)

    def on_start(self):
        # Emails que este usuario ha bloqueado: se usan para los GET que deben dar true
        self.bloqueados = []

    def _nuevo_email(self):
        return f"stress-{uuid.uuid4().hex[:12]}@test.com"

    @task(30)
    def agregar_email(self):
        email = self._nuevo_email()
        with self.client.post(
            "/blacklists",
            json={"email": email, "app_uuid": APP_UUID, "blocked_reason": "prueba de estres"},
            headers=AUTH,
            name="POST /blacklists",
            catch_response=True,
        ) as r:
            if r.status_code == 201:
                self.bloqueados.append(email)
                r.success()
            else:
                r.failure(f"esperaba 201, llego {r.status_code}")

    @task(40)
    def consultar_bloqueado(self):
        if not self.bloqueados:
            return self.agregar_email()
        email = random.choice(self.bloqueados)
        with self.client.get(
            f"/blacklists/{email}",
            headers=AUTH,
            name="GET /blacklists/<email> (bloqueado)",
            catch_response=True,
        ) as r:
            if r.status_code == 200 and r.json().get("blacklisted") is True:
                r.success()
            else:
                r.failure(f"esperaba 200/true, llego {r.status_code}")

    @task(15)
    def consultar_no_bloqueado(self):
        with self.client.get(
            f"/blacklists/{self._nuevo_email()}",
            headers=AUTH,
            name="GET /blacklists/<email> (no bloqueado)",
            catch_response=True,
        ) as r:
            if r.status_code == 200 and r.json().get("blacklisted") is False:
                r.success()
            else:
                r.failure(f"esperaba 200/false, llego {r.status_code}")

    @task(8)
    def token_invalido(self):
        with self.client.get(
            "/blacklists/x@test.com",
            headers=BAD_AUTH,
            name="GET /blacklists/<email> (401 token invalido)",
            catch_response=True,
        ) as r:
            if r.status_code == 401:
                r.success()
            else:
                r.failure(f"esperaba 401, llego {r.status_code}")

    @task(7)
    def cuerpo_invalido(self):
        with self.client.post(
            "/blacklists",
            json={"app_uuid": APP_UUID},  # falta 'email'
            headers=AUTH,
            name="POST /blacklists (400 cuerpo invalido)",
            catch_response=True,
        ) as r:
            if r.status_code == 400:
                r.success()
            else:
                r.failure(f"esperaba 400, llego {r.status_code}")
