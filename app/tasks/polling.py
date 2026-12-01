"""Polling interrompível da fila de pedidos manuais."""
import logging
import threading

from sqlalchemy import select

from app.tasks import models

logger = logging.getLogger(__name__)


class PollerPedidos:
    def __init__(self, app, executor, intervalo_s=5.0):
        self.app = app
        self.executor = executor
        self.intervalo_s = max(0.01, float(intervalo_s))
        self._parar = threading.Event()
        self._thread = None

    @property
    def ativo(self):
        return bool(self._thread and self._thread.is_alive())

    def processar_pendentes(self):
        """Consulta a fila; não reclama qualquer pedido enquanto desarmado."""
        with self.app.app_context():
            # A leitura continua disponível para diagnóstico no modo seguro.
            with models.obter_sessao(self.app.config.get(
                    'TASKS_DATABASE_URI')) as sessao:
                ids = list(sessao.execute(
                    select(models.TaskPedido.id)
                    .where(models.TaskPedido.estado == 'pendente')
                    .order_by(models.TaskPedido.id)
                ).scalars())

            if not self.executor._armado():
                return 0

            recuperacao = self.executor.recuperar_pedidos()
            if recuperacao['reenfileirados']:
                with models.obter_sessao(self.app.config.get(
                        'TASKS_DATABASE_URI')) as sessao:
                    ids.extend(sessao.execute(
                        select(models.TaskPedido.id)
                        .where(models.TaskPedido.estado == 'pendente')
                        .order_by(models.TaskPedido.id)
                    ).scalars())

            processados = 0
            for pedido_id in dict.fromkeys(ids):
                try:
                    resultado = self.executor.executar_pedido(pedido_id)
                    if resultado is not None:
                        processados += 1
                except Exception:
                    logger.exception('Falha no polling do pedido %s', pedido_id)
            return processados

    def iniciar(self):
        if self.ativo:
            return
        self._parar.clear()

        def ciclo():
            while not self._parar.is_set():
                try:
                    self.processar_pendentes()
                except Exception:
                    logger.exception('Falha no ciclo de polling')
                self._parar.wait(self.intervalo_s)

        self._thread = threading.Thread(
            target=ciclo, name='pipe-task-polling', daemon=True)
        self._thread.start()

    def encerrar(self):
        self._parar.set()
        if self._thread and self._thread is not threading.current_thread():
            # Não fechar engines enquanto um ciclo ainda pode estar a usá-las.
            self._thread.join()
