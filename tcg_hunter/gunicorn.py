"""Run the monitor inside the existing web service, using PostgreSQL election."""
import threading

# Reserve HTTP capacity while an editor waits for the voice provider.
# The start command or GUNICORN_CMD_ARGS can still override this setting.
threads = 2


def post_worker_init(worker):
    import logging

    from django.conf import settings
    from django.db import close_old_connections, connections

    if not (settings.TCG_HUNTER_ENABLED and settings.TCG_HUNTER_SCHEDULER):
        return
    if connections["default"].vendor != "postgresql":
        worker.log.warning("O agendador do TCG Hunter exige PostgreSQL.")
        return
    from .sync import sync

    logger = logging.getLogger("gunicorn.error")
    logging.getLogger("tcg_hunter.sync").setLevel(logging.INFO)
    for handler in logger.handlers:
        logging.getLogger("tcg_hunter.sync").addHandler(handler)
    stop = threading.Event()

    def monitor():
        while not stop.wait(30):
            try:
                close_old_connections()
                sync(scheduled=True)
            except Exception:
                worker.log.exception("Falha no ciclo do TCG Hunter.")
            finally:
                connections.close_all()
            if stop.wait(270):
                break

    worker.tcg_hunter_stop = stop
    threading.Thread(target=monitor, name="tcg-hunter", daemon=True).start()


def worker_exit(server, worker):
    stop = getattr(worker, "tcg_hunter_stop", None)
    if stop:
        stop.set()
