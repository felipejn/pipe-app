# PIPE — Revisão Bloco 4.0: partes integrais (read-only)

**Data:** 2026-12-07
**Base:** `d7404e2` (Bloco 3, local, sem push)
**Modo:** apresentação de evidências. Sem alterações ao código, sem commit/push.

## 1. Instrução SQL completa

### 1.1 Actualização (UPDATE condicional atómico) — `app/tasks/models.py:1173-1191`
```python
resultado = sessao.execute(
    text(
        'UPDATE task_config SET '
        'versao = versao + 1, '
        'agendamento = :agendamento, '
        'activa = :activa, '
        'timeout_s = :timeout_s, '
        'tentativas_max = :tentativas_max, '
        'atualizado_em = :atualizado_em '
        'WHERE task_id = :task_id AND versao = :versao_cond'),
    {
        'task_id': task_id,
        'agendamento': config.agendamento,
        'activa': config.activa,
        'timeout_s': config.timeout_s,
        'tentativas_max': config.tentativas_max,
        'atualizado_em': momento,
        'versao_cond': versao_cond,
    })
if resultado.rowcount == 0:
    sessao.rollback()
    raise ValueError(
        f'Conflito de concorrencia em task_config para '
        f'{task_id!r}: versao esperada={versao_cond} nao corresponde '
        f'a versao actual na BD (alterada por outra transacao).')
config.versao = versao_cond + 1
sessao.expire(config)
```
Onde `versao_cond = versao_lida if versao_esperada is _NAO_ENVIADO else versao_esperada` (`:1171-1172`).

### 1.2 Criação (INSERT via ORM, protegido pela PK) — `app/tasks/models.py:1099-1119`
```python
config = TaskConfig(
    task_id=task_id,
    agendamento=None,
    activa=True,
    timeout_s=None,
    tentativas_max=None,
    atualizado_em=momento,
    versao=0,
)
sessao.add(config)
try:
    sessao.flush()
except IntegrityError as erro:
    sessao.rollback()
    if _eh_colisao_chave_task_config(erro):
        raise ValueError(
            f'Conflito de concorrencia em task_config para '
            f'{task_id!r}: a configuracao foi criada por outra '
            f'transacao.') from None
    raise
criado = True
```
(Em criação não há `UPDATE`; a protecção é a chave primária `task_id` no `flush`.)

## 2. Ordem de escrita (configuração e auditoria)

**Criação:**
1. `sessao.add(config)` + `sessao.flush()` → INSERT em `task_config` (versão 0).
2. `_garante_registro_task_queue(sessao, task_id)` (`:1206`) — garante linha em `task_queue` (FK da auditoria).
3. `sessao.add(TaskQueueAudit(...))` (`:1210-1230`) — auditoria na mesma sessão.
4. `sessao.flush()` final (`:1234`).

**Actualização:**
1. `UPDATE task_config ... WHERE versao = :versao_cond` (`:1173`) — escrita atómica; `rowcount == 0` → rollback + erro.
2. `_garante_registro_task_queue(...)` (`:1206`).
3. `sessao.add(TaskQueueAudit(...))` (`:1210`).
4. `sessao.flush()` final (`:1234`).

Tudo na **mesma sessão/transação**; o `commit` é do chamador (serviço). Qualquer `raise` antes do commit deixa a transação por confirmar; o serviço faz `rollback` + `close`.

## 3. Testes de concorrência (verbatim)

### 3.1 Colisão de PK na criação — `tests/test_tasks_models.py`
```python
def test_configurar_config_criacao_concorrente_colisao_pk(sessao):
    """Colisao de PK na criacao e tratada como conflito (sem auditoria)."""
    _registar_tarefa_valida('t_ve_concorrente')
    original_flush = sessao.flush

    def flush_colisao():
        raise IntegrityError(
            'stmt', 'params',
            Exception('UNIQUE constraint failed: task_config.task_id'))

    sessao.flush = flush_colisao
    try:
        with pytest.raises(ValueError, match='criada por outra'):
            models.configurar_config(
                sessao, task_id='t_ve_concorrente', activa=True,
                versao_esperada=0, responsavel='admin', origem='web',
                motivo='x')
    finally:
        sessao.flush = original_flush
        sessao.rollback()

    assert sessao.get(models.TaskConfig, 't_ve_concorrente') is None
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_concorrente').all()
    assert len(auditorias) == 0
```

### 3.2 Versão desatualizada (actualização) — `tests/test_tasks_models.py`
```python
def test_configurar_config_versao_esperada_desatualizada(sessao):
    """Versao desatualizada: ValueError, sem alterar config nem auditoria."""
    _registar_tarefa_valida('t_ve_stale')
    models.configurar_config(
        sessao, task_id='t_ve_stale', activa=True, responsavel='admin',
        origem='web', motivo='criar')
    sessao.commit()
    v = sessao.get(models.TaskConfig, 't_ve_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        models.configurar_config(
            sessao, task_id='t_ve_stale', activa=False,
            versao_esperada=v + 5, responsavel='admin', origem='web',
            motivo='x')
    sessao.rollback()

    assert sessao.get(models.TaskConfig, 't_ve_stale').activa is True
    assert sessao.get(models.TaskConfig, 't_ve_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1  # apenas a criacao
```

### 3.3 Outros `IntegrityError` não convertidos — `tests/test_tasks_models.py`
```python
def test_configurar_config_integridade_outra_repropaga(sessao):
    """Erros de integridade nao-PK nao sao convertidos em conflito."""
    _registar_tarefa_valida('t_ve_integridade')
    original_flush = sessao.flush

    def flush_erro():
        raise IntegrityError(
            'stmt', 'params', Exception('CHECK constraint failed: outra'))

    sessao.flush = flush_erro
    try:
        with pytest.raises(IntegrityError):
            models.configurar_config(
                sessao, task_id='t_ve_integridade', activa=True,
                versao_esperada=0, responsavel='admin', origem='web',
                motivo='x')
    finally:
        sessao.flush = original_flush
        sessao.rollback()
```

### 3.4 Concorrência ao nível do serviço — `tests/test_tasks_agendamento.py`
```python
def test_configurar_agendamento_versao_esperada_desatualizada(sessao):
    _registar_tarefa('t_ve_ag_stale')
    servico.configurar_agendamento(
        task_id='t_ve_ag_stale',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 7, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='criar')
    v = models.obter_config(sessao, 't_ve_ag_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        servico.configurar_agendamento(
            task_id='t_ve_ag_stale',
            agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
            versao_esperada=v + 5, responsavel='admin', origem='web', motivo='x')

    assert models.obter_config(sessao, 't_ve_ag_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_ag_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1  # apenas a criacao


def test_repor_configuracao_versao_esperada_desatualizada(sessao):
    _registar_tarefa('t_ve_rep_stale', ag=diario(7, 0))
    servico.configurar_agendamento(
        task_id='t_ve_rep_stale',
        agendamento_dict={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 0}},
        responsavel='admin', origem='web', motivo='override')
    v = models.obter_config(sessao, 't_ve_rep_stale').versao

    with pytest.raises(ValueError, match='Conflito de concorrencia'):
        servico.repor_configuracao(
            't_ve_rep_stale', responsavel='admin', origem='web', motivo='x',
            versao_esperada=v + 5)

    assert models.obter_config(sessao, 't_ve_rep_stale').versao == v
    auditorias = sessao.query(models.TaskQueueAudit).filter_by(
        task_id='t_ve_rep_stale', acao='reconfigurar').all()
    assert len(auditorias) == 1
```

## 4. Resultados reais (executados na implementação)
- `pytest tests/test_tasks_models.py tests/test_tasks_agendamento.py -q` → **73 passed**
- Regressão (`runtime`, `scheduler_reconfigurar`, `queue`, `authorization`) → **85 passed**
- `git diff --check` → limpo