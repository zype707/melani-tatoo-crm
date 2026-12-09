"""Configuración de Gunicorn (Render: startCommand `gunicorn estudio.wsgi:application -c gunicorn.conf.py`).

Además de servir la web, cada worker arranca el planificador interno (apps/nucleo/planificador.py), que
hace lo que antes hacían los cron jobs de Render. Aunque haya varios workers, cada tarea corre una sola
vez. PLANIFICADOR=0 lo apaga.
"""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = 2
threads = 4
timeout = 120
accesslog = "-"


def post_worker_init(worker):
    from apps.nucleo import planificador

    planificador.iniciar()


def worker_exit(server, worker):
    from apps.nucleo import planificador

    planificador.detener()
