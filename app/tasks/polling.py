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


class PollerConfig:
    """Polling de `task_config` para reconfigurar o scheduler em runtime.

    Lê um snapshot (fingerprint por `task_id`), compara com o último snapshot
    aplicado e, quando difere, pede a `recarregar_tudo()`. Não executa tarefas,
    não altera autorizações nem `PIPE_TASKS_ARMADO`; só reaplica agendamentos.

    A sincronização inicial lê o snapshot **antes** do reload e só marca
    `_sincronizado` após o reload terminar com sucesso, garantindo convergência
    sem janela de perda de alterações.
    """

    def __init__(self, app, scheduler, intervalo_s=15.0, join_timeout_s=10.0):
        self.app = app
        self.scheduler = scheduler
        self.intervalo_s = max(0.01, float(intervalo_s))
        self._join_timeout_s = float(join_timeout_s)
        self._parar = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._snapshot = None
        self._sincronizado = False

    @property
    def ativo(self):
        return bool(self._thread and self._thread.is_alive())

    @staticmethod
    def _fingerprint(config):
        """Impressão digital do conteúdo de uma configuração.

        Não inclui `atualizado_em`; a deteção não depende de timestamps.
        """
        return (
            config.versao,
            config.agendamento,
            config.activa,
            config.timeout_s,
            config.tentativas_max,
        )

    def _ler_snapshot(self) -> dict:
        """Lê `{task_id: fingerprint}` numa sessão curta (sem transação aberta)."""
        with self.app.app_context():
            with models.obter_sessao(self.app.config.get(
                    'TASKS_DATABASE_URI')) as sessao:
                return {
                    config.task_id: self._fingerprint(config)
                    for config in sessao.query(models.TaskConfig).all()
                }

    def _aplicar(self) -> None:
        """Único mecanismo de atualização de jobs."""
        self.scheduler.recarregar_tudo()

    def sincronizar_inicial(self) -> None:
        """Lê o snapshot, executa o reload inicial e só depois marca sincronizado.

        Guarda o snapshot lido **antes** do reload: se o reload aplicar um estado
        mais recente que o snapshot, a diferença é detectada no ciclo seguinte.
        """
        snapshot = self._ler_snapshot()
        self._aplicar()
        self._snapshot = snapshot
        self._sincronizado = True

    def verificar(self) -> None:
        """Compara o snapshot atual com o aplicado; recarrega só se diferir."""
        snapshot = self._ler_snapshot()
        if snapshot == self._snapshot:
            return
        self._aplicar()
        self._snapshot = snapshot

    def _ciclo(self):
        while not self._parar.is_set():
            try:
                with self._lock:
                    if not self._sincronizado:
                        self.sincronizar_inicial()
                    else:
                        self.verificar()
            except Exception:
                # Erro temporário (ex.: BD indisponível): o worker continua.
                logger.exception('Falha no ciclo de polling de configurações')
            self._parar.wait(self.intervalo_s)

    def iniciar(self):
        if self.ativo:
            return
        self._parar.clear()

        self._thread = threading.Thread(
            target=self._ciclo, name='pipe-task-config-polling', daemon=True)
        self._thread.start()

    def encerrar(self):
        """Para a thread e aguarda o fim efectivo antes de regressar.

        A segurança tem prioridade sobre a rapidez: um primeiro `join` com
        timeout e, se a thread ainda estiver viva (ex.: a meio de um reload),
        um `join` final sem timeout. Nunca regressa com a thread viva, evitando
        corridas com o encerramento do scheduler.
        """
        self._parar.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=self._join_timeout_s)
            if self._thread.is_alive():
                logger.warning(
                    'Thread do poller de configurações não terminou no prazo '
                    'de %.1fs; a aguardar o fim efectivo', self._join_timeout_s)
                self._thread.join()
