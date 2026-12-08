"""Backup diário da BD de tarefas (tasks.db), integrado no sistema de tarefas.

Cópia consistente com integridade, SHA-256, teste de restauro e retenção GFS.
Executa no worker, categoria 'sistema' (não bloqueada por PIPE_TASKS_ARMADO=0).
"""
import json
import logging
import time
from datetime import timezone

from app.services import backup_service
from app.tasks import diario, models, task

logger = logging.getLogger(__name__)


@task(id='backup_tasks_db', nome='Backup da BD de tarefas',
      descricao=('Cópia consistente de tasks.db, com integridade, SHA-256, '
                 'teste de restauro e retenção GFS.'),
      categoria='sistema', agendamento=diario(3, 30), timeout_s=300,
      tentativas_max=1)
def executar_backup_tasks_db():
    """Cria e valida o backup; só depois aplica a retenção."""
    inicio = time.monotonic()
    destino = backup_service.destino_tasks_padrao()

    try:
        resultado = backup_service.executar_backup(
            origem=backup_service.origem_tasks_padrao(),
            destino_dir=destino,
            prefixo='tasks')
    except Exception as erro:
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        _registar_falha(erro, duracao_ms)
        raise

    valido = (resultado.sucesso and resultado.integridade == 'ok'
              and resultado.restauro == 'ok')
    registo_id = _registar_resultado(resultado, valido)

    if not resultado.sucesso:
        raise backup_service.ErroBackup(
            resultado.erro
            or f'Backup {resultado.nome} não passou o teste de restauro.')

    retencao, retencao_detalhe = _executar_retencao(destino)
    _actualizar_retencao(registo_id, retencao, retencao_detalhe)

    resumo = (
        f'Backup {resultado.nome} ({resultado.tamanho_bytes} bytes): '
        f'integridade={resultado.integridade}, '
        f'restauro={resultado.restauro}, retenção={retencao} '
        f'({retencao_detalhe}).')
    return resumo


def _registar_resultado(resultado, valido: bool) -> int:
    with models.obter_sessao() as sessao:
        registo = models.registar_backup(
            sessao,
            origem='agendada',
            ficheiro=resultado.nome,
            caminho=resultado.caminho,
            tamanho_bytes=resultado.tamanho_bytes,
            sha256=resultado.sha256,
            tabelas_json=json.dumps(resultado.tabelas, ensure_ascii=False),
            estado_criacao='sucesso' if resultado.sucesso else 'falha',
            integridade=resultado.integridade,
            integridade_detalhe=resultado.integridade_detalhe,
            restauro=resultado.restauro,
            restauro_detalhe=resultado.restauro_detalhe,
            erro=resultado.erro,
            duracao_ms=resultado.duracao_ms,
            valido=valido,
        )
        sessao.commit()
        return registo.id


def _registar_falha(erro: Exception, duracao_ms: int) -> None:
    try:
        with models.obter_sessao() as sessao:
            models.registar_backup(
                sessao,
                origem='agendada',
                estado_criacao='falha',
                integridade='nao_verificada',
                restauro='nao_testado',
                erro=f'{type(erro).__name__}: {erro}',
                duracao_ms=duracao_ms,
                valido=False,
            )
            sessao.commit()
    except Exception:
        logger.exception('Não foi possível registar a falha do backup')


def _registos_validos_tasks():
    """Filtra registos válidos com prefixo tasks-."""
    with models.obter_sessao() as sessao:
        linhas = sessao.query(models.BackupRegisto).filter(
            models.BackupRegisto.estado_criacao == 'sucesso',
            models.BackupRegisto.valido.is_(True),
            models.BackupRegisto.eliminado_em.is_(None),
            models.BackupRegisto.ficheiro.like('tasks-%'),
        ).all()
        registos = []
        for linha in linhas:
            if not linha.ficheiro or not linha.sha256:
                continue
            criado = linha.criado_em
            if criado.tzinfo is None:
                criado = criado.replace(tzinfo=timezone.utc)
            registos.append(backup_service.RegistoBackup(
                nome=linha.ficheiro, criado_em=criado,
                sha256=linha.sha256, valido=True))
        return registos


def _executar_retencao(destino: str) -> tuple:
    try:
        plano = backup_service.aplicar_retencao(
            destino, _registos_validos_tasks(),
            limites=backup_service.limites_tasks_padrao())
    except Exception as erro:
        logger.exception('Falha na retenção de backups tasks.db')
        return 'falha', f'{type(erro).__name__}: {erro}'

    if plano.eliminados:
        _marcar_eliminados(plano)

    detalhe = (f'{len(plano.manter)} mantidos, '
               f'{len(plano.eliminados)} eliminados')
    if plano.ignorados:
        detalhe += f', {len(plano.ignorados)} ignorados'
    if plano.erros:
        detalhe += '; erros: ' + ' | '.join(plano.erros)
        return 'falha', detalhe
    return 'executada', detalhe


def _marcar_eliminados(plano) -> None:
    motivos = {movimento.nome: movimento.motivo
               for movimento in plano.eliminar}
    with models.obter_sessao() as sessao:
        for nome in plano.eliminados:
            linha = sessao.query(models.BackupRegisto).filter(
                models.BackupRegisto.ficheiro == nome,
                models.BackupRegisto.eliminado_em.is_(None),
            ).first()
            if linha is not None:
                linha.eliminado_em = models.agora()
                linha.retencao_motivo = motivos.get(nome)
        sessao.commit()


def _actualizar_retencao(registo_id: int, estado: str, detalhe: str) -> None:
    with models.obter_sessao() as sessao:
        registo = sessao.get(models.BackupRegisto, registo_id)
        if registo is not None:
            registo.retencao = estado
            registo.retencao_detalhe = detalhe
            sessao.commit()