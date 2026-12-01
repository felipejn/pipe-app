"""Processo independente do Gunicorn para scheduler e polling."""
import logging
import os
import signal
import threading
import uuid

from app import create_app
from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.polling import PollerPedidos
from app.tasks.scheduler import SchedulerTarefas

logger = logging.getLogger(__name__)


class WorkerTarefas:
    def __init__(self, app=None, *, intervalo_polling_s=5.0,
                 intervalo_heartbeat_s=15.0):
        self.app = app
        self.intervalo_polling_s = intervalo_polling_s
        self.intervalo_heartbeat_s = intervalo_heartbeat_s
        self.worker_id = f'worker-{uuid.uuid4().hex[:16]}'
        self.executor = None
        self.poller = None
        self.scheduler = None
        self._parar = threading.Event()
        self._heartbeat_thread = None

    def inicializar(self, uri=None):
        if self.app is None:
            os.environ['PIPE_TASKS_WORKER_PROCESS'] = '1'
            os.environ['PIPE_TASKS_ARMADO'] = '0'
            self.app = create_app()
        # Esta versão só permite arrancar o worker desarmado, mesmo que o
        # ficheiro de ambiente contenha acidentalmente outro valor.
        self.app.config['PIPE_TASKS_ARMADO'] = '0'
        self.app.config['TASKS_WORKER_PROCESS'] = True
        self._uri = uri or self.app.config.get('TASKS_DATABASE_URI')
        with self.app.app_context():
            models.criar_esquema(self._uri)
            self.executor = Executor(self._uri, worker_id=self.worker_id)
            registry.descobrir()
            self.executor.reconciliar_orfaos()
            self.scheduler = SchedulerTarefas(self.app, self.executor)
            self.scheduler.carregar()
            self.poller = PollerPedidos(
                self.app, self.executor, self.intervalo_polling_s)
        self._actualizar_heartbeat()

    def _actualizar_heartbeat(self):
        with self.app.app_context():
            with models.obter_sessao(self._uri) as sessao:
                models.registar_heartbeat(
                    sessao, self.worker_id, agora=models.agora())
                sessao.commit()

    def iniciar_servicos(self):
        if self.executor is None:
            self.inicializar()
        self.poller.iniciar()
        try:
            self.scheduler.iniciar()
        except Exception:
            self.poller.encerrar()
            raise

        def heartbeat():
            while not self._parar.wait(self.intervalo_heartbeat_s):
                try:
                    self._actualizar_heartbeat()
                except Exception:
                    logger.exception('Não foi possível actualizar heartbeat')

        self._heartbeat_thread = threading.Thread(
            target=heartbeat, name='pipe-task-heartbeat', daemon=True)
        self._heartbeat_thread.start()

    def encerrar(self):
        self._parar.set()
        if self.scheduler:
            self.scheduler.encerrar()
        if self.poller:
            self.poller.encerrar()
        if (self._heartbeat_thread
                and self._heartbeat_thread is not threading.current_thread()):
            self._heartbeat_thread.join()
        # Fecha apenas engines próprias de tasks.db neste processo worker.
        models.limpar_cache()

    def executar(self):
        try:
            self.inicializar()
            self.iniciar_servicos()
            self._parar.wait()
        finally:
            self.encerrar()


def main():
    logging.basicConfig(
        level=os.environ.get('LOG_LEVEL', 'INFO'),
        format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    worker = WorkerTarefas()

    def parar(_sinal, _frame):
        worker._parar.set()

    signal.signal(signal.SIGTERM, parar)
    signal.signal(signal.SIGINT, parar)
    worker.executar()


if __name__ == '__main__':
    main()
