"""Pipeline serial: Resumo Diário, Tarefas e Calendário."""
import logging

from app.tasks import diario, task

logger = logging.getLogger(__name__)


@task(id='pipeline_manha', nome='Pipeline da manhã',
      descricao='Executa Resumo Diário, avisos de Tarefas e Calendário por esta ordem.',
      categoria='notificacoes', agendamento=diario(7), timeout_s=900,
      tentativas_max=1)
def executar_pipeline_manha():
    from app.resumo_diario.services import obter_data_local, enviar_resumos_diarios
    from app.tasks.jobs.notificacoes import tarefa_tarefas, tarefa_calendario

    hoje = obter_data_local()
    erros = []
    try:
        recebidos = enviar_resumos_diarios(hoje)
    except Exception as erro:
        logger.exception('Falha no Resumo Diário da pipeline da manhã')
        recebidos = set()
        erros.append(f'Resumo Diário: {type(erro).__name__}: {erro}')
    for nome, operacao in (('Tarefas', tarefa_tarefas),
                           ('Calendário', tarefa_calendario)):
        try:
            operacao(hoje, recebidos)
        except Exception as erro:
            logger.exception('Falha em %s na pipeline da manhã', nome)
            erros.append(f'{nome}: {type(erro).__name__}: {erro}')
    if erros:
        # A excepção é capturada pelo executor como falha da execução, mas só
        # depois de todas as etapas terem sido tentadas; o texto preserva o
        # detalhe das falhas parciais no histórico de tasks.db.
        raise RuntimeError('Falhas parciais — ' + ' | '.join(erros))
    return f'Pipeline concluída para {hoje.isoformat()} ({len(recebidos)} resumos recebidos).'
