# PIPE — Plano do Bloco 4.4: Interface de gestão dinâmica dos agendamentos

**Data:** 2026-12-07  
**Base:** HEAD `d7404e2796d5d2a252630c7e3a781b11d1445dec` + alterações locais aprovadas dos Blocos 4.0, 4.1, 4.2 e 4.3 (não commitadas).  
**Modo:** planeamento apenas. Não implementar código, não executar testes, não commit nem push.

---

## 1. Estado Git atual

- **Branch:** `main`
- **HEAD:** `d7404e2` (`d7404e2796d5d2a252630c7e3a781b11d1445dec`)
- **`origin/main`:** `cf3d451` → HEAD 1 commit à frente (Bloco 3, não empurrado; nenhum dos Blocos 4.x foi commitado)
- **Sem commit/push.** Todas as alterações dos Blocos 4.0 a 4.3 estão locais, por revisão.

---

## 2. O que já existe (inventário)

### Rotas (`app/admin/tarefas_agendadas.py`)

| Rota | Método | Descrição |
| --- | --- | --- |
| `/tarefas-agendadas` | GET | Listagem união registry ∪ task_config ∪ TaskQueue, com resumo de agendamento, próxima execução, origem (override/registry/nenhum), versão. |
| `/tarefas-agendadas/<task_id>` | GET | Detalhe: estado da tarefa, agendamento (somente leitura), próxima execução, auditoria, ações de autorização. |
| `/tarefas-agendadas/<task_id>/configurar` | POST | Recebe `agendamento` (string JSON), `versao_esperada`, `motivo` (opcional); persiste via `configurar_agendamento()`. Redireciona para `detalhe` em sucesso; em erro (ValueError/JSON inválido) faz flash + redirect para `detalhe`. |
| `/tarefas-agendadas/<task_id>/repor` | POST | Repoe valores do registry via `repor_configuracao()`. Motivo obrigatório. Redireciona para `detalhe`. |
| `/tarefas-agendadas/<task_id>/autorizar\|suspender\|bloquear` | POST | Alteração de autorização individual (não toca no agendamento). |

### Serviços (`app/tasks/agendamento.py`)

- `configuracao_efetiva(task_id)` → dict com `task_id`, `nome`, `categoria`, `agendamento` (dict ou None), `activa`, `timeout_s`, `tentativas_max`, `versao`, `override_personalizado` (bool), `fonte` (`'override'`\|`'registry'`\|`'nenhum'`), `tem_config`.
- `configurar_agendamento(task_id=..., agendamento_dict=..., activa=..., timeout_s=..., tentativas_max=..., versao_esperada=..., responsavel=..., origem='web', motivo=...)` → `(config, alterado)`.
- `repor_configuracao(task_id=..., versao_esperada=..., responsavel=..., origem='web', motivo=...)` → `(config, alterado)`.

### Helpers já na rota (`app/admin/tarefas_agendadas.py`)

- `_carregar_registry()` — propaga falhas de descoberta.
- `_parse_versao_esperada(valor)` — aceita int não negativo ou string só-dígitos; rejeita bool/float/negativo/vazio/não-dígitos.
- `_agendamento_efetivo(config, spec)` → `(estado, proxima_execucao, resumo)` com estados `desativada\|sem_agendamento\|invalida\|agendada`, cálculo local em `Europe/Lisbon`.
- `_resumo_agendamento(agg)` → resumo legível por tipo.

### Agendamentos suportados (`app/tasks/schedules.py`)

`TIPOS = ('diario', 'semanal', 'mensal', 'intervalo', 'cron')` com fábricas `diario()`, `semanal()`, `mensal()`, `intervalo()`, `cron()` e validação via `agendamento_de_dict()` / `validar_agendamento()`.

### Templates

- `index.html` — tabela de listagem, somente leitura, sem formulário de agendamento.
- `detalhe.html` — secção "Agendamento (somente leitura)" com resumo, estado, próxima execução, versão, activa. Sem formulário de edição.

---

## 3. Objetivo do Bloco 4.4

Permitir a um administrador configurar, através de interface web, os dias, horários e repetição das tarefas (incluindo `backup_bd`, categoria sistema, sem alterar as suas regras de autorização/execução), sem editar código, reutilizando as rotas e serviços existentes.

A interface deve permitir:
1. Consultar a configuração efetiva de cada tarefa.
2. Escolher o tipo de agendamento (exigem escolha explícita quando não existe agendamento prévio).
3. Apresentar os campos adequados ao tipo selecionado.
4. Definir dias da semana, dia do mês, horário, intervalo ou expressão cron, conforme aplicável.
5. Ativar ou desativar o agendamento.
6. Consultar a próxima execução prevista.
7. Repor a configuração original do registry (já implementado no 4.3).
8. Identificar claramente quando uma configuração é personalizada ou corresponde ao valor original.

---

## 4. Comportamento do POST `/configurar` em caso de erro

A rota POST `/configurar` existente faz commit próprio via serviço e, em caso de erro, apresenta flash + redirect. Para o Bloco 4.4 define-se concretamente o tratamento de erro na nova rota GET/POST `/configurar`:

- **Renderização direta sem redirect:** em caso de erro de validação ou conflito de versão no POST `/configurar`, a rota renderiza diretamente o template `configurar.html` (HTTP 200 com o formulário preenchido), **sem redirect** para `detalhe`. Isso permite preservar os valores submetidos no próprio pedido.
- **Conflito de versão:**
  - Mostrar mensagem clara de conflito (ex.: "A versão esperada não corresponde à versão atualmente persistida. Outra alteração foi feita entretanto.").
  - Apresentar a configuração atualmente persistida (tipo, parâmetros, versão, fonte).
  - Preservar os valores que o administrador tentou submeter (tipo selecionado, parâmetros, `activa`, motivo).
  - Atualizar o campo hidden `versao_esperada` para a versão atualmente persistida, para que uma nova submissão explícita use a versão correta.
  - **Não guardar automaticamente nada.** Exigir nova submissão explícita do administrador após corrigir a versão.
- **Erros de validação (JSON mal formado, tipo desconhecido, parâmetros fora de intervalo, etc.):**
  - Mostrar mensagem clara da causa.
  - Preservar a versão esperada original e todos os dados submetidos (tipo, parâmetros, `activa`, motivo).
  - A configuração persistida permanece intacta (o serviço já faz rollback; nenhuma escrita parcial fica persistida).
- **Não usar `request.form` no GET depois de um redirect** como mecanismo de recuperação dos dados, pois esses dados já não estarão disponíveis. A recuperação dos valores submetidos ocorre apenas no próprio pedido POST com erro (renderização direta do template com os dados do formulário).

---

## 5. Ficheiros exatos a alterar

| Ficheiro | Alteração prevista |
| --- | --- |
| `app/admin/tarefas_agendadas.py` | Nova rota que gere GET e POST `/tarefas-agendadas/<task_id>/configurar`: GET renderiza o formulário pré-preenchido com `configuracao_efetiva()`; POST valida, chama `configurar_agendamento()`, e em caso de erro renderiza diretamente `configurar.html` preservando os valores submetidos (sem redirect). O POST `/repor` existente é reutilizado sem alteração. |
| `app/templates/admin/tarefas_agendadas/configurar.html` | Novo template com **dois formulários HTML independentes**: (a) Guardar → POST `/configurar`, motivo opcional, CSRF + `versao_esperada` próprios; (b) Repor configuração original → POST `/repor`, motivo obrigatório, CSRF + `versao_esperada` próprios. Select de tipo sem predefinição quando não existe agendamento. Painéis dinâmicos por tipo via JS. Apresentação de mensagens de erro e de configuração persistida em caso de conflito. |
| `app/templates/admin/tarefas_agendadas/detalhe.html` | Adicionar link/botão "Configurar agendamento" na secção de agendamento (apenas quando `tem_registry` e não órfão). |
| `tests/test_tarefas_agendadas.py` | Testes do Bloco 4.4 (integração GET formulário + POST via rotas existentes), sem alterar testes dos blocos 4.2/4.3. |

**Não alterar:** `app/tasks/agendamento.py`, `app/tasks/models.py`, `app/tasks/schedules.py`, `app/tasks/authorization.py`, scheduler, polling, worker, executor, esquema, migrations, `PIPE_TASKS_ARMADO`, templates de outros módulos.

---

## 6. Campos e controlos necessários por tipo de agendamento

Todos os tipos partilham:
- **Tipo** (`select`): `diario`, `semanal`, `mensal`, `intervalo`, `cron`. Quando não existe agendamento definido (`fonte == 'nenhum'`), o select **não tem qualquer opção pré-selecionada** e apresenta "Sem agendamento definido". O utilizador deve escolher explicitamente um tipo antes de guardar. Guardar sem tipo selecionado → erro de validação (backend rejeita dicionário sem campo `tipo`).
- **Activa** (`checkbox`): "Agendamento activado" (mapeia para `activa`).
- **Motivo** (`texto`, opcional, igual ao Bloco 4.2): `(request.form.get('motivo') or '').strip() or None` — apenas no formulário "Guardar".
- **Versão esperada** (`hidden`): valor atual de `configuracao_efetiva()['versao']`, reenviado no submit para controlo otimista. Cada formulário tem o seu próprio campo hidden. Em conflito de versão, este campo é atualizado para a versão atualmente persistida.

Por tipo:

| Tipo | Campos específicos |
| --- | --- |
| `diario` | `hora` (0–23), `minuto` (0–59). |
| `semanal` | Dias da semana (checkboxes seg…dom, pelo menos um obrigatório), `hora`, `minuto`. |
| `mensal` | Dia do mês (1–31), `hora`, `minuto`. |
| `intervalo` | `segundos` (inteiro > 0). |
| `cron` | Expressão cron (texto de 5 campos). |

No submit do formulário "Guardar", o JS monta o dicionário `{'tipo': ..., 'parametros': {...}}`, serializa para JSON e coloca no `<input type="hidden" name="agendamento">`, juntamente com o hidden `versao_esperada` desse formulário. A validação semântica fica exclusivamente no backend (`agendamento_de_dict` → `configurar_agendamento`), sem duplicar lógica no frontend.

---

## 7. Interação dinâmica dos campos

- Ao carregar a página (GET `/configurar`), o tipo inicial vem da configuração efetiva (`override_personalizado` ? tipo do override : tipo do registry : **nenhuma seleção** quando `fonte == 'nenhum'`). Os painéis correspondentes são mostrados e os demais ocultos. Quando não existe agendamento, nenhum painel de tipo está visível e é apresentada a mensagem "Sem agendamento definido — selecione um tipo para configurar."
- Ao mudar o `select` de tipo, apenas o painel desse tipo fica visível; os campos dos painéis ocultos não são enviados (ou são enviados vazios, ignorados pelo JS ao montar o JSON).
- No `submit` do formulário "Guardar", o JS constrói o JSON do agendamento com base no tipo selecionado e nos campos visíveis, preenche o hidden `agendamento`, e submete. Se nenhum tipo estiver selecionado, o JS impede o submit e apresenta aviso inline.
- Em caso de erro (renderização direta do template), os valores submetidos são re-apresentados nos respetivos campos (tipo selecionado, parâmetros, `activa`, motivo) e o campo `versao_esperada` reflete a versão atualmente persistida.

---

## 8. Dois formulários HTML independentes

No template `configurar.html` existem dois formulários separados, cada um com o seu próprio CSRF token e `versao_esperada`:

### Formulário A — Guardar configuração
- **Ação:** `POST /tarefas-agendadas/<task_id>/configurar`
- **Campos:** `agendamento` (hidden JSON montado pelo JS), `versao_esperada` (hidden), `motivo` (texto, opcional), `activa` (checkbox), select de tipo + painéis dinâmicos.
- **CSRF:** token próprio (`csrf_token()`).
- **Sucesso:** flash + redirect para `detalhe`.
- **Erro (validação ou conflito):** renderização direta de `configurar.html` (HTTP 200), preservando valores submetidos, sem redirect.

### Formulário B — Repor configuração original
- **Ação:** `POST /tarefas-agendadas/<task_id>/repor`
- **Campos:** `versao_esperada` (hidden), `motivo` (texto, **obrigatório**).
- **CSRF:** token próprio (`csrf_token()`), independente do formulário A.
- **Sucesso:** flash + redirect para `detalhe`.
- **Erro (motivo em falta, versão desatualizada, tarefa não registada):** flash de erro + regresso (redirect para `detalhe`, comportamento já definido na rota 4.3), config anterior intacta.

Os dois formulários não partilham campos nem submetem um ao outro. Cada qual valida o seu próprio `versao_esperada` contra a versão atual no momento do submit.

---

## 9. Apresentação de estado, configuração efetiva e próxima execução

Reutilizar o que já existe no `detalhe`:

- **Estado:** `desativada` / `sem_agendamento` / `invalida` / `agendada` (calculado por `_agendamento_efetivo`).
- **Configuração efetiva:** `configuracao_efetiva(task_id)` fornece `override_personalizado` e `fonte`:
  - `fonte == 'override'` → apresentar "Personalizada (override)".
  - `fonte == 'registry'` → apresentar "Valor original do registry".
  - `fonte == 'nenhum'` → apresentar "Sem agendamento definido".
- **Próxima execução:** data/hora calculada localmente (`Europe/Lisbon`), já apresentada no `detalhe`.
- **Versão:** `versao` da `task_config` (0 se não existir), usada nos hiddens `versao_esperada` de ambos os formulários.

A página de configuração mostra, acima dos formulários, um resumo só-leitura da configuração efetiva atual (tipo, parâmetros, activa, fonte, versão, próxima execução) para o administrador conferir antes de alterar. Em caso de conflito, apresenta também a configuração atualmente persistida lado a lado com os valores submetidos.

---

## 10. Reposição da configuração original

Reutilizar a rota já implementada no Bloco 4.3, acionada pelo **Formulário B** independente:

- Botão "Repor configuração original" que submete `POST /tarefas-agendadas/<task_id>/repor`.
- `motivo` obrigatório (já imposto pela rota 4.3).
- `versao_esperada` passado ao serviço (hidden próprio do formulário B).
- Sucesso → flash + redirect para `detalhe`.
- Erro (versão desatualizada, motivo em falta, tarefa não registada) → flash + redirect, config anterior intacta.
- Tarefas não registadas no registry são rejeitadas na etapa `spec is None` (já implementado).

---

## 11. Caso especial: `backup_bd` (categoria sistema)

- A `backup_bd` é registada com `categoria='sistema'`. Nas rotas de **autorização** (`autorizar`/`suspender`/`bloquear`) existe bloqueio explícito para categoria sistema (não alterar).
- Na interface de **agendamento** (Bloco 4.4) não há tal bloqueio: `configurar_agendamento()` valida apenas `task_id` contra o registry e não consulta a categoria. Portanto o formulário de agendamento está disponível para `backup_bd` como para qualquer outra tarefa registada.
- Não alterar regras de autorização nem execução da `backup_bd`.

---

## 12. Testes previstos (`tests/test_tarefas_agendadas.py`)

Acrescentar, sem alterar testes dos blocos 4.2/4.3:

1. `test_configurar_get_apresenta_formulario` — GET `/configurar` para tarefa registada com override → 200, contém campos do tipo efetivo, CSRF token, hidden `versao_esperada` no formulário Guardar.
2. `test_configurar_get_sem_agendamento_sem_tipo_preselecionado` — GET `/configurar` para tarefa com `fonte == 'nenhum'` → 200, select sem tipo selecionado, mensagem "Sem agendamento definido", nenhum painel de tipo visível.
3. `test_configurar_get_tarefa_nao_registada` — GET `/configurar` para task_id ausente do registry → rejeitado (redirect/404), sem escrita.
4. `test_configurar_post_diario_valido` — POST via rota existente com agendamento `diario` → 302, `task_config` persistida, `override_personalizado=True`, auditoria, versão incrementada.
5. `test_configurar_post_semanal_valido` — POST com `semanal` (dias, hora, minuto) → persistido corretamente.
6. `test_configurar_post_mensal_valido` — POST com `mensal` (dia, hora, minuto) → persistido corretamente.
7. `test_configurar_post_intervalo_valido` — POST com `intervalo` (segundos) → persistido corretamente.
8. `test_configurar_post_cron_valido` — POST com expressão cron válida → persistido corretamente.
9. `test_configurar_versao_desatualizada_renderiza_formulario_preservando_valores` — POST com `versao_esperada` desatualizada → renderiza `configurar.html` (HTTP 200, não redirect), mostra mensagem de conflito, apresenta config atualmente persistida, preserva valores submetidos, atualiza `versao_esperada` para a versão persistida, config persistida inalterada.
10. `test_configurar_agendamento_invalido_renderiza_formulario_preservando_valores` — POST com JSON mal formado / tipo desconhecido / parâmetros fora de intervalo → renderiza `configurar.html` (HTTP 200), mostra mensagem de erro, preserva versão esperada original e dados submetidos, config persistida intacta.
11. `test_configurar_nao_admin_rejeitado` — não-admin → 403/302.
12. `test_configurar_rejeita_sem_csrf` — CSRF ativo, sem token → 400.
13. `test_repor_desde_formulario_motivo_obrigatorio` — POST `/repor` sem motivo → erro, sem escrita, config intacta.
14. `test_repor_desde_formulario_sucesso` — POST `/repor` válido → `agendamento=NULL`, valores do registry, `override_personalizado=False`, auditoria `acao='reconfigurar'`.

Não repetir: testes de `configurar`/`repor` já existentes nos Blocos 4.2/4.3 (conflito de versão com redirect, motivo obrigatório em repor, órfãos, falha inesperada, etc.).

Execução prevista: `pytest tests/test_tarefas_agendadas.py` + regressões dos blocos 4.0–4.3 + `git diff --check`.

---

## 13. Limitações e ambiguidades identificadas

| Item | Observação |
| --- | --- |
| Contrato do POST `/configurar` | Espera `agendamento` como string JSON num campo de formulário. O frontend monta esse JSON via JS; não há validação frontend duplicada (toda a validação semântica é backend). |
| CSRF | Cada formulário inclui o seu próprio `csrf_token()` (proteção global já ativa). |
| Renderização direta em erro | A rota POST `/configurar` deve renderizar diretamente `configurar.html` em caso de erro (HTTP 200) em vez de redirect para `detalhe`. Isso exige que a nova rota do Bloco 4.4 assuma o controlo do POST (ou que a rota existente seja ajustada para renderizar em vez de redirectar em erro). |
| Tarefas órfãs (sem registry) | Não configuráveis: `spec is None` → rejeitado. O formulário só faz sentido para tarefas com registry. |
| `detalhe` 404 | Apenas quando `spec is None` **e** `fila is None`. Tarefa registada sem fila acede ao detalhe e pode usar o formulário de agendamento. |
| Cálculo da próxima execução | Local, `Europe/Lisbon`, sem comunicação com o worker. Não há garantia de que o worker apanhe a mudança imediatamente (depende do PollerConfig do Bloco 3, fora do escopo). |
| `activa` vs autorização | `activa` (em `task_config`) controla se o agendamento está ativo; `autorizacao` (em `task_queue`) é separada e não é alterada pelo Bloco 4.4. |
| `backup_bd` | Disponível para configuração de agendamento (sem bloqueio de categoria sistema), mas sem alterar autorização/execução. |
| Recuperação de dados após redirect | Não se usa `request.form` no GET depois de um redirect para recuperar dados submetidos; a preservação ocorre apenas no próprio pedido POST com erro (renderização direta do template com os dados do formulário). |

---

## 14. Divisão em etapas pequenas (para reduzir risco)

1. **Etapa 1 — Rota GET/POST `/configurar` + template `configurar.html`:** nova rota que gere GET (render formulário pré-preenchido) e POST (validar, chamar serviço, em erro renderizar diretamente `configurar.html` preservando valores). Dois formulários independentes (Guardar POST `/configurar`; Repor POST `/repor`), cada um com CSRF e `versao_esperada` próprios. Select de tipo sem predefinição quando `fonte == 'nenhum'` (mensagem "Sem agendamento definido"). Painéis dinâmicos por tipo via JS. Resumo só-leitura da config efetiva acima dos formulários.
2. **Etapa 2 — Comportamento de conflito de versão:** em conflito, mostrar mensagem clara, apresentar config atualmente persistida, preservar valores submetidos, atualizar `versao_esperada` para a versão persistida, não guardar automaticamente, exigir nova submissão explícita.
3. **Etapa 3 — Ligação a partir do `detalhe.html`:** link/botão "Configurar agendamento" na secção de agendamento (apenas tarefas com registry).
4. **Etapa 4 — Comportamento de erro de validação:** renderizar diretamente `configurar.html` (HTTP 200), preservar versão esperada original e dados submetidos, config persistida intacta.
5. **Etapa 5 — Reutilização do POST `/configurar` e POST `/repor` existentes:** confirmar que os contratos funcionam com os dois formulários independentes; ajustes mínimos se necessário.
6. **Etapa 6 — Testes:** os 14 testes listados na secção 12 + regressão.
7. **Etapa 7 — Relatório + qurl:** `RELATORIO_BLOCO4_4.md` e partilha via qurl.sh.

---

## 15. Restrições respeitadas

- Sem alterações de esquema nem migrations.
- Sem Docker/produção; sem reiniciar contentores.
- Sem commit nem push (plano apenas).
- Não alterar executor, autorização individual, scheduler, polling ou worker.
- Não alterar `PIPE_TASKS_ARMADO`.
- Não ativar nenhuma tarefa.
- Não duplicar lógica de validação de agendamentos no frontend.
- Não criar novas tabelas.

---

## 16. Entregável

Ficheiro: `PLANO_BLOCO4_4.md` (untracked, não incluído em commit).  
Link qurl: a gerar após escrita do ficheiro.

Aguardo aprovação do plano antes de implementar o Bloco 4.4.
