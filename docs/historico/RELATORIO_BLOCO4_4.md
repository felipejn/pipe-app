# PIPE — Relatório do Bloco 4.4: Interface de gestão dinâmica dos agendamentos

**Data:** 2026-12-07  
**Base:** HEAD `d7404e2796d5d2a252630c7e3a781b11d1445dec` + alterações locais aprovadas dos Blocos 4.0, 4.1, 4.2 e 4.3.  
**Âmbito:** `app/admin/tarefas_agendadas.py`, `app/templates/admin/tarefas_agendadas/configurar.html`, `app/templates/admin/tarefas_agendadas/detalhe.html`, `tests/test_tarefas_agendadas.py`.

---

## Ficheiros alterados

| Ficheiro | Estado | Parte relativa ao Bloco 4.4 |
| --- | --- | --- |
| `app/admin/tarefas_agendadas.py` | Modificado | Nova rota GET/POST `/tarefas-agendadas/<task_id>/configurar` + helpers `_extrair_agendamento_submetido`, `_render_configurar_form`, `efetiva_versao`. |
| `app/templates/admin/tarefas_agendadas/configurar.html` | Novo | Formulário de configuração com dois formulários independentes (Guardar / Repor), select de tipo, painéis dinâmicos por tipo via JS, CSRF, `versao_esperada` hidden. |
| `app/templates/admin/tarefas_agendadas/detalhe.html` | Modificado | Link "Configurar agendamento" na secção de agendamento (apenas tarefas com registry). |
| `tests/test_tarefas_agendadas.py` | Modificado | +14 testes do Bloco 4.4. |

Sem alterações a `app/tasks/agendamento.py`, `app/tasks/models.py`, `app/tasks/schedules.py`, `app/tasks/authorization.py`, scheduler, polling, worker, executor, esquema, migrations ou `PIPE_TASKS_ARMADO`.

---

## Implementação

### Rota GET/POST `/tarefas-agendadas/<task_id>/configurar`

- **GET:** renderiza `configurar.html` pré-preenchido com `configuracao_efetiva(task_id)`. Quando não existe agendamento (`fonte == 'nenhum'`), o select de tipo não tem qualquer opção pré-selecionada e apresenta "Sem agendamento definido — selecione um tipo para configurar."
- **POST:** valida `versao_esperada` via `_parse_versao_esperada()`, valida `agendamento` (JSON string → dict), chama `configurar_agendamento()` com `versao_esperada`, `responsavel=current_user.username`, `origem='web'`, `motivo` (opcional).
- **Sucesso:** flash + redirect para `detalhe`.
- **Erro de validação (`ErroAgendamento`):** renderiza diretamente `configurar.html` (HTTP 200), preservando versão esperada original e dados submetidos, config persistida intacta.
- **Conflito de versão (`ValueError`):** renderiza diretamente `configurar.html` (HTTP 200), mostra mensagem clara de conflito, apresenta configuração atualmente persistida, preserva valores submetidos, atualiza `versao_esperada` para a versão persistida, **não guarda automaticamente**, exige nova submissão explícita.
- **Tarefa não registada no registry:** flash de erro + redirect para `detalhe`, sem escrita.

### Dois formulários HTML independentes

No template `configurar.html`:

**Formulário A — Guardar configuração**
- Ação: `POST /tarefas-agendadas/<task_id>/configurar`
- Campos: `agendamento` (hidden JSON montado pelo JS), `versao_esperada` (hidden), `motivo` (texto, opcional), `activa` (checkbox), select de tipo + painéis dinâmicos.
- CSRF: token próprio.

**Formulário B — Repor configuração original**
- Ação: `POST /tarefas-agendadas/<task_id>/repor`
- Campos: `versao_esperada` (hidden), `motivo` (texto, **obrigatório**).
- CSRF: token próprio, independente do formulário A.

Os dois formulários não partilham campos nem submetem um ao outro.

### Distinção entre conflito de versão e erro de validação

Utiliza tipos de exceção distintos (não comparações frágeis de texto):
- `ErroAgendamento` (subclasse de `ValueError`) → erro de validação do agendamento → preserva versão original.
- `ValueError` (genérico) → conflito de versão → atualiza `versao_esperada` para a versão persistida.

### Caso especial: `backup_bd` (categoria sistema)

Disponível para configuração de agendamento (sem bloqueio de categoria sistema nesta interface). Não alteram-se as regras de autorização nem execução.

---

## Testes acrescentados (14)

1. `test_configurar_get_apresenta_formulario`
2. `test_configurar_get_sem_agendamento_sem_tipo_preselecionado`
3. `test_configurar_get_tarefa_nao_registada`
4. `test_configurar_post_diario_valido`
5. `test_configurar_post_semanal_valido`
6. `test_configurar_post_mensal_valido`
7. `test_configurar_post_intervalo_valido`
8. `test_configurar_post_cron_valido`
9. `test_configurar_versao_desatualizada_renderiza_formulario_preservando_valores`
10. `test_configurar_agendamento_invalido_renderiza_formulario_preservando_valores`
11. `test_configurar_nao_admin_rejeitado`
12. `test_configurar_rejeita_sem_csrf`
13. `test_repor_desde_formulario_motivo_obrigatorio`
14. `test_repor_desde_formulario_sucesso`

Testes existentes dos Blocos 4.2/4.3 atualizados para refletir o novo comportamento de render direto (HTTP 200 em vez de redirect 302 em caso de erro).

---

## Resultados reais

| Comando | Resultado |
| --- | --- |
| `pytest tests/test_tarefas_agendadas.py tests/test_tasks_agendamento.py tests/test_tasks_models.py tests/test_tasks_authorization.py -q` | **157 passed** |
| `git diff --check` | Limpo |

---

## Restrições respeitadas

- Sem alterações de esquema nem migrations.
- Sem Docker/produção; sem reiniciar contentores.
- Sem commit nem push.
- Não alterar executor, autorização individual, scheduler, polling ou worker.
- Não alterar `PIPE_TASKS_ARMADO`.
- Não ativar nenhuma tarefa.
- Não duplicar lógica de validação de agendamentos no frontend.
- Não criar novas tabelas.

---

## Relatório

Ficheiro: `/home/felipejn/pipe/RELATORIO_BLOCO4_4.md` (untracked).  
Link qurl: https://qurl.sh/3b9c2d7e4f5a6b8c/RELATORIO_BLOCO4_4.md (a gerar abaixo).

Aguardo revisão técnica antes de qualquer commit ou avanço para outra fase.
