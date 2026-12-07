"""Serviço de gestão dinâmica de agendamentos de tarefas (Fase 2, Bloco 1).

Centraliza a consulta, configuração, reposição e listagem dos agendamentos,
reutilizando `configurar_config()` da Fase 1 para todas as escritas.

Ciclo de vida da sessão SQLAlchemy:
- `configurar_agendamento`, `repor_configuracao` e `configuracao_efetiva`
  abrem a sua própria sessão via `models.obter_sessao()`.
- O serviço faz `commit` em sucesso, `rollback` em exceção, e fecha a
  sessão num `finally` independente do resultado.
- `configurar_config()` permanece inalterada: não faz `commit`.
- `listar_configuracoes()` recebe a sessão do chamador (apenas leitura) e
  não a fecha nem faz commit.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy import select

from app.tasks import models, registry
from app.tasks.models import _NAO_ENVIADO, Session
from app.tasks.registry import ErroRegisto
from app.tasks.schedules import (
    Agendamento,
    ErroAgendamento,
    agendamento_de_dict,
    agendamento_para_dict,
)


def obter_config_tarefa(sessao: Session, task_id: str) -> Optional[models.TaskConfig]:
    """Lê a configuração de `task_config` para um `task_id`.

    Devolve `None` se não existir registo.
    A sessão pertence ao chamador; esta função não a fecha nem faz commit.
    """
    return models.obter_config(sessao, task_id)


def configurar_agendamento(
    *,
    task_id: str,
    agendamento_dict: dict,
    activa: Any = _NAO_ENVIADO,
    timeout_s: Any = _NAO_ENVIADO,
    tentativas_max: Any = _NAO_ENVIADO,
    versao_esperada: Any = _NAO_ENVIADO,
    responsavel: str = None,
    origem: str = 'manual',
    motivo: str = None,
) -> tuple:
    """Configura o agendamento de uma tarefa.

    Valida `task_id` contra o registry e `agendamento_dict` através de
    `agendamento_de_dict()`, depois delega a escrita a `configurar_config()`.

    `versao_esperada` (opcional) activa o controlo de concorrencia otimista:
    quando fornecido, a escrita so vence se a versao persistida corresponder,
    evitando lost updates de formularios desatualizados.

    Abre a sua própria sessão, faz `commit` em sucesso, `rollback` em
    exceção e fecha a sessão em `finally`.

    Devolve `(config, alterado)` onde `alterado` é True apenas se houve
    alteração efetiva.
    """
    # Validar task_id antes de qualquer escrita.
    try:
        registry.obter_task(task_id)
    except ErroRegisto:
        raise

    # Validar e serializar o agendamento.
    try:
        agg = agendamento_de_dict(agendamento_dict)
    except ErroAgendamento:
        raise
    agendamento_json = json.dumps(
        agendamento_para_dict(agg), ensure_ascii=False)

    sessao = models.obter_sessao()
    try:
        config, alterado = models.configurar_config(
            sessao,
            task_id=task_id,
            agendamento=agendamento_json,
            activa=activa,
            timeout_s=timeout_s,
            tentativas_max=tentativas_max,
            versao_esperada=versao_esperada,
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
        )
        sessao.commit()
        return config, alterado
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def repor_configuracao(
    task_id: str,
    responsavel: str = None,
    origem: str = 'manual',
    motivo: str = None,
    versao_esperada: Any = _NAO_ENVIADO,
) -> tuple:
    """Remove os overrides de configuração de uma tarefa.

    Define `agendamento=NULL`, `activa` do `TaskSpec`, `timeout_s=None` e
    `tentativas_max=None`, recuperando os valores originais do registry.
    Tudo via `configurar_config()`, preservando versionamento e auditoria.

    `versao_esperada` (opcional) activa o controlo de concorrencia otimista.

    Abre a sua própria sessão, faz `commit` em sucesso, `rollback` em
    exceção e fecha a sessão em `finally`.

    Devolve `(config, alterado)`.
    """
    # Validar task_id e obter os valores originais do registry.
    try:
        spec = registry.obter_task(task_id)
    except ErroRegisto:
        raise

    sessao = models.obter_sessao()
    try:
        config, alterado = models.configurar_config(
            sessao,
            task_id=task_id,
            agendamento=None,           # limpa override (NULL)
            activa=spec.activa,         # recupera valor do registry
            timeout_s=None,             # limpa override
            tentativas_max=None,        # limpa override
            versao_esperada=versao_esperada,
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
        )
        sessao.commit()
        return config, alterado
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def configuracao_efetiva(task_id: str) -> dict:
    """Devolve a configuração efetiva de uma tarefa.

    A configuração efetiva é:
    - o agendamento personalizado de `task_config`, se existir override;
    - o `TaskSpec.agendamento` do registry, se não houver override;
    - os valores do `TaskSpec` (incluindo `activa`), se não existir registo
      em `task_config`.

    Abre a sua própria sessão (leitura) e fecha-a em `finally`.

    Devolve um dicionário com:
      task_id, nome, categoria, agendamento (dict ou None), activa,
      timeout_s, tentativas_max, versao, override_personalizado, tem_config.
    """
    try:
        spec = registry.obter_task(task_id)
    except ErroRegisto:
        raise

    sessao = models.obter_sessao()
    try:
        config = models.obter_config(sessao, task_id)

        if config is not None:
            tem_config = True
            versao = config.versao
            activa = config.activa
            timeout_s = config.timeout_s
            tentativas_max = config.tentativas_max
            agendamento_override = config.agendamento
        else:
            tem_config = False
            versao = 0
            activa = spec.activa
            timeout_s = spec.timeout_s
            tentativas_max = spec.tentativas_max
            agendamento_override = None

        # Determina o agendamento efetivo e a sua origem.
        if agendamento_override is not None:
            agendamento_dict = json.loads(agendamento_override)
            override_personalizado = True
            fonte = 'override'
        elif spec.agendamento is not None:
            agendamento_dict = agendamento_para_dict(spec.agendamento)
            override_personalizado = False
            fonte = 'registry'
        else:
            agendamento_dict = None
            override_personalizado = False
            fonte = 'nenhum'

        return {
            'task_id': task_id,
            'nome': spec.nome,
            'categoria': spec.categoria,
            'agendamento': agendamento_dict,
            'activa': activa,
            'timeout_s': timeout_s,
            'tentativas_max': tentativas_max,
            'versao': versao,
            'override_personalizado': override_personalizado,
            'fonte': fonte,
            'tem_config': tem_config,
        }
    finally:
        sessao.close()


def listar_configuracoes(sessao: Session) -> list:
    """Lista todas as configurações (registry + `task_config`) com estado efetivo.

    Recebe a sessão do chamador (apenas leitura). Não fecha a sessão nem
    faz commit; pertence ao chamador.

    Devolve uma lista de dicionários, um por tarefa registada e um por
    registo órfão de `task_config` (task_id ausente do registry), com os
    campos de `configuracao_efetiva()`.
    """
    tarefas = registry.listar_tasks()
    resultado = []
    for spec in tarefas:
        config = models.obter_config(sessao, task_id=spec.id)

        if config is not None:
            agendamento_override = config.agendamento
            activa = config.activa
            timeout_s = config.timeout_s
            tentativas_max = config.tentativas_max
            versao = config.versao
            tem_config = True
        else:
            agendamento_override = None
            activa = spec.activa
            timeout_s = spec.timeout_s
            tentativas_max = spec.tentativas_max
            versao = 0
            tem_config = False

        if agendamento_override is not None:
            agendamento_dict = json.loads(agendamento_override)
            override_personalizado = True
            fonte = 'override'
        elif spec.agendamento is not None:
            agendamento_dict = agendamento_para_dict(spec.agendamento)
            override_personalizado = False
            fonte = 'registry'
        else:
            agendamento_dict = None
            override_personalizado = False
            fonte = 'nenhum'

        resultado.append({
            'task_id': spec.id,
            'nome': spec.nome,
            'categoria': spec.categoria,
            'agendamento': agendamento_dict,
            'activa': activa,
            'timeout_s': timeout_s,
            'tentativas_max': tentativas_max,
            'versao': versao,
            'override_personalizado': override_personalizado,
            'fonte': fonte,
            'tem_config': tem_config,
        })

    # Registos órfãos: task_config cujo task_id já não existe no registry.
    task_ids_registry = {spec.id for spec in tarefas}
    if task_ids_registry:
        configs_orfas = sessao.execute(
            select(models.TaskConfig).where(
                ~models.TaskConfig.task_id.in_(task_ids_registry)
            )
        ).scalars().all()
    else:
        configs_orfas = sessao.execute(
            select(models.TaskConfig)).scalars().all()

    for config in configs_orfas:
        if config.agendamento is not None:
            agendamento_dict = json.loads(config.agendamento)
            override_personalizado = True
            fonte = 'override'
        else:
            agendamento_dict = None
            override_personalizado = False
            fonte = 'nenhum'

        resultado.append({
            'task_id': config.task_id,
            'nome': 'Não registada no código atual',
            'categoria': '',
            'agendamento': agendamento_dict,
            'activa': config.activa,
            'timeout_s': config.timeout_s,
            'tentativas_max': config.tentativas_max,
            'versao': config.versao,
            'override_personalizado': override_personalizado,
            'fonte': fonte,
            'tem_config': True,
        })

    return resultado
