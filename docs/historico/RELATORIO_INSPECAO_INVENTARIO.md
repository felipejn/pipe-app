# PIPE — Relatório de Inspeção Técnica para Módulo Inventário (Etapa 1)

**Data:** 2026-12-08  
**Versão do PIPE analisada:** v1.8.57  
**Ficheiros analisados:** Ver lista completa no final do relatório  

---

## 1. Resumo da Arquitetura Atual

### 1.1 Estrutura de Pastas
```
pipe/
├── app/
│   ├── __init__.py              # Factory create_app() + registo de Blueprints
│   ├── extensions.py            # Limiter (Flask-Limiter), Migrate
│   ├── auth/                    # Autenticação, User, Convite, 2FA
│   ├── tarefas/                 # Blueprint Tarefas (modelos, forms, routes, seed)
│   ├── notas/                   # Blueprint Notas (modelos, routes)
│   ├── calendario/              # Blueprint Calendário (modelos, routes, API REST)
│   ├── combustiveis/            # Blueprint Combustíveis (modelos, routes, services, seed)
│   ├── meteorologia/            # Blueprint Meteorologia (models, routes, services)
│   ├── resumo_diario/           # Blueprint Resumo Diário (models, routes, services)
│   ├── modulos/                 # Loja de Módulos (UserModulo, config, routes)
│   ├── partilha/                # Partilha de recursos (tarefa, nota, evento)
│   ├── notifications/           # Sistema de notificações (Telegram + Email)
│   ├── dashboard/               # Providers de resumo (tarefas, calendario)
│   ├── tasks/                   # Núcleo scheduler APScheduler (BD própria tasks.db)
│   ├── services/                # Serviços transversais (backup_service.py)
│   ├── admin/                   # Administração (tarefas agendadas, utilizadores)
│   ├── static/                  # CSS (pipe.css), JS (pipe.js), PWA assets
│   └── templates/               # Jinja2 (base.html, por módulo, partials)
├── migrations/                  # Alembic (baseline 3b14f5bd26a5 + 7 migrações)
├── tests/                       # Pytest (conftest protege BD real)
├── config.py                    # Config classes (development, production, testing)
├── requirements.txt             # Flask, SQLAlchemy, APScheduler, etc.
├── docker-compose.yml           # Web + worker (imagens separadas)
└── AGENTS.md                    # Instruções persistentes (PT-PT)
```

### 1.2 Inicialização da Aplicação (`app/__init__.py`)
- **Factory pattern** `create_app(config_name)` — carrega config, inicializa extensões, regista Blueprints.
- **Extensões:** `SQLAlchemy`, `Flask-Login`, `Flask-WTF CSRFProtect`, `Flask-Session` (filesystem), `Flask-CORS` (só para cofre), `Flask-Limiter` (memory://, key_func com X-Forwarded-For para PythonAnywhere), `Flask-Migrate` (`render_as_batch=True` para SQLite).
- **Blueprints registados** (ordem): `auth`, `euromilhoes`, `settings`, `admin`, `admin.tarefas_agendadas`, `tarefas`, `notas`, `passwords`, `conversoes`, `cambio`, `cores`, `assistente`, `modulos`, `calendario`, `partilha`, `combustiveis`, `poupa_mais`, `meteorologia`, `resumo_diario`.
- **Limiter** inicializado *após* blueprints (para decoradores funcionarem).
- **Dashboard providers** carregados via `app.dashboard.registry.carregar_providers()` no arranque.
- **Security headers** em `@app.after_request` (CSP, HSTS em produção, etc.).
- **Rota raiz `/`** → `dashboard()` com `@login_required`, usa `get_modulos_ativos()` + providers.
- **TestingConfig**: SQLite em memória, `WTF_CSRF_ENABLED=False`, sessões em tempdir, `TASKS_DATABASE_URI` em memória.

### 1.3 Configuração (`config.py`)
- **Base `Config`**: `SECRET_KEY` obrigatória em produção, `SQLALCHEMY_DATABASE_URI` (pipe.db), `TASKS_DATABASE_URI` (tasks.db separada), configurações de backup, Telegram, Zoho Mail, Cofre (KDF 600k iterações), sessões.
- **DevelopmentConfig**: `DEBUG=True`, `SESSION_COOKIE_SECURE=False`, `SESSION_COOKIE_SAMESITE='Lax'`.
- **ProductionConfig**: `DEBUG=False`, `SESSION_COOKIE_SECURE=True`, `SESSION_COOKIE_SAMESITE='None'` (cross-site para extensão Chrome), `PREFERRED_URL_SCHEME='https'`.
- **TestingConfig**: Isolamento total (memória, tempdirs), `WTF_CSRF_ENABLED=False`.

### 1.4 Loja de Módulos (`app/modulos/`)
- **Modelo**: `UserModulo` (PK composta `user_id` + `modulo_slug`, `ativo` Boolean).
- **Config** (`app/modulos/config.py`): `MODULOS_DISPONIVEIS` — dicionário com 12 módulos (slug, nome, ícone, url_endpoint, descrição).
- **Registo**: `get_modulos_ativos(user_id)` → lista de slugs ativos.
- **Dashboard** usa `MODULOS_DISPONIVEIS` para renderizar cards + providers.
- **Ativação/desativação**: rota `/modulos/loja` (POST toggle por slug).

### 1.5 Base de Dados — Separação Funcional vs Scheduler
- **pipe.db** (funcional): utilizadores, tarefas, notas, eventos, euromilhoes, passwords, combustíveis, meteorologia, resumo_diario, partilha, módulos, convites, conversões, etc.
- **tasks.db** (scheduler): `task_execution`, `task_config`, `task_pedido`, `task_heartbeat`, `backup_registo`, `euromilhoes_sorteios`, `euromilhoes_entregas`. **Nunca** toca em `pipe.db`.
- **Flask-Migrate**: `render_as_batch=True` (SQLite). Migrações em `migrations/versions/`. Baseline `3b14f5bd26a5` cobre esquema inicial.

---

## 2. Módulos de Referência Recomendados e Justificação

| Módulo | Padrões Úteis para Inventário | Aproveitar | Evitar |
|--------|------------------------------|------------|--------|
| **Tarefas** | • Modelo hierárquico (Lista → Tarefa + Tags many-to-many)<br>• Formulários WTForms + validação<br>• Partilha via `obter_recurso_ou_404()` / `pode_aceder_recurso()`<br>• AJAX para ações rápidas (toggle, adição rápida)<br>• Seed idempotente no registo<br>• Dashboard provider | ✅ Estrutura hierárquica (Categoria → Produto → Variante)<br>✅ Formulários + modais<br>✅ Partilha (se futura)<br>✅ AJAX/JSON patterns<br>✅ Seed pattern | ⚠️ Tags many-to-many (Inventário usa tamanho/cor fixos) |
| **Notas** | • Modelo flexível (texto + checklist + etiquetas many-to-many)<br>• Cores semânticas (paleta Keep)<br>• Modal de leitura via AJAX (`/dados` + `Cache-Control: no-store`)<br>• Ações rápidas AJAX (fixar, arquivar, cor, toggle item)<br>• Partial `_cartao.html` reutilizável | ✅ Modal AJAX pattern<br>✅ Ações rápidas JSON<br>✅ Partials reutilizáveis<br>✅ Cores/ícones semânticos | ⚠️ Tipo livre (Inventário é estruturado) |
| **Calendário** | • API REST pura (`/api/eventos` GET/POST/PUT/DELETE)<br>• Rate limiting por endpoint (`@limiter.limit`)<br>• Fuso horário `Europe/Lisbon` + `ZoneInfo`<br>• Partilha integrada na query (OR dono/partilhado)<br>• JSON serializado com campos `pode_editar`, `partilhado`, `e_dono` | ✅ API REST pattern para CRUD<br>✅ Rate limiting<br>✅ Fuso horário correto<br>✅ Partilha na query | ⚠️ Eventos temporais (Inventário é stock estático) |
| **Combustíveis** | • 5 tabelas normalizadas (postos, preços, user_concelho, user_combustivel, estado_atualizacao)<br>• `services.py` com lógica de negócio isolada (API externa, dedup, obsolescência)<br>• Seed de concelhos pré-definidos<br>• Rate limiting `6/hour` na atualização<br>• Dashboard com estado de recolha (sucesso/erro/arquivados)<br>• Índices em FKs e colunas de filtro (`concelho`, `data_recolha`) | ✅ **Padrão principal**: models + services + routes separados<br>✅ Índices e constraints bem definidos<br>✅ Lógica de negócio em `services.py`<br>✅ Estado de sincronização (última atualização, erros)<br>✅ Seed de dados de referência | ⚠️ API externa (Inventário não tem) |
| **Resumo Diário** | • `services.py` com composição determinística + LLM opcional<br>• Configuração por utilizador (`ConfiguracaoResumoDiario` com UniqueConstraint user_id)<br>• Notificações via serviço central (`notification_service`)<br>• Rate limiting em endpoints API<br>• Fallback email quando Telegram falha | ✅ Configuração por user (stock mínimo, preferências)<br>✅ Serviço central de notificações<br>✅ Composição de dados de múltiplos módulos | ⚠️ LLM/redação (fora de âmbito) |

**Recomendação principal:** Seguir o padrão **Combustíveis** (models + services + routes) para separação de responsabilidades, com UI inspirada em **Tarefas/Notas** (modais, AJAX, partials) e API REST se necessário tipo **Calendário**.

---

## 3. Padrões Técnicos a Seguir

### 3.1 Modelos SQLAlchemy
```python
# Convenções observadas:
class Modelo(db.Model):
    __tablename__ = 'tabela_snake_case'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    # ... campos ...
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)
    data_edicao = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relacionamentos
    filhos = db.relationship('Filho', backref='pai', lazy='dynamic', cascade='all, delete-orphan')
    # Many-to-many via tabela de associação
    tags = db.relationship('Tag', secondary=tabela_assoc, backref='modelos', lazy='joined')
    
    # Constraints
    __table_args__ = (
        db.UniqueConstraint('campo1', 'user_id', name='uq_modelo_user'),
        db.CheckConstraint("campo IN ('a','b','c')", name='ck_modelo_campo'),
    )
```
- **Isolamento por `user_id`**: **Todas** as tabelas de dados de utilizador têm `user_id` FK + índice.
- **Datas**: `datetime.utcnow` (naive UTC) para criação/edição; `Date` para datas puras (limite, data_sorteio).
- **Decimais**: `db.Float` para preços (Combustíveis); considerar `db.Numeric(10, 2)` para custos/preços no Inventário.
- **Enums**: Strings com validação em Python (`PRIORIDADES = ('baixa','media','alta')`) + `CheckConstraint` na BD.
- **Soft delete**: `ativo` Boolean (Combustíveis `Posto.ativo`), `arquivada` (Notas), `concluida` (Tarefas).

### 3.2 Relacionamento com User
- FK obrigatória: `user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False)`
- Índice automático via `index=True` na coluna.
- Query padrão: `Modelo.query.filter_by(user_id=current_user.id)`
- Partilha: `PartilhaRecurso` (tabela centralizada) com `tipo_recurso`, `recurso_id`, `dono_id`, `utilizador_id`, `nivel` (leitura/edicao), `estado` (pendente/aceite/recusado).

### 3.3 Blueprints e Rotas
```python
# app/modulo/__init__.py
from flask import Blueprint
modulo = Blueprint('modulo', __name__, url_prefix='/modulo')
from app.modulo import routes  # noqa
```
- **Nomenclatura**: `modulo` (singular) para blueprint, `url_prefix='/modulo'`.
- **Roturas REST** (Calendário): `/api/recursos` GET/POST, `/api/recursos/<id>` PUT/DELETE.
- **Roturas tradicionais** (Tarefas/Notas): `/`, `/criar`, `/<id>/editar`, `/<id>/apagar`, `/<id>/toggle`.
- **AJAX endpoints**: `/rapida` (POST JSON), `/<id>/accao` (POST JSON), `/<id>/dados` (GET JSON).

### 3.4 Services (`services.py`)
- **Combustíveis/Resumo Diário**: Lógica de negócio isolada em `services.py`.
- Funções puras (sem `current_user`, sem `request`) — recebem `user_id` ou objetos.
- Transações geridas pelo caller (routes) ou `db.session.commit()` explícito no service.
- Erros: exceções customizadas (`ErroBackup`) ou retorno de dict com `sucesso`, `erro`.

### 3.5 Validação e Tratamento de Erros
- **WTForms** (`forms.py`): `ListaForm`, `TarefaForm` com validadores `DataRequired`, `Length`, `Optional`.
- **Server-side**: `form.validate_on_submit()` + `flash()` categorias (`sucesso`, `erro`, `aviso`, `info`).
- **AJAX**: Retorno `jsonify(ok=True/False, erro=...)` com status HTTP apropriado (400, 403, 201).
- **CSRF**: Global via `CSRFProtect(app)`. Templates usam `{{ csrf_token() }}` em meta tag + hidden input nos forms. **Nunca** `csrf_field()` (ver `combustiveis/routes.py` linha 71).
- **Rate limiting**: `@limiter.limit("N/minute|hour", methods=["POST"])` por endpoint.

### 3.6 Autenticação e Autorização
- `@login_required` em todas as rotas protegidas.
- Partilha: `obter_recurso_ou_404(tipo, id, user_id, nivel_minimo='leitura'|'edicao')` + `pode_aceder_recurso()`.
- Admin: `@admin_required` (decorator em `app/admin/decorators.py`).
- Ownership check: `e_dono = recurso.user_id == current_user.id`.

### 3.7 Frontend — Templates e Partials
- **Base**: `base.html` com navbar, alternador tema (localStorage `pipe-tema`), nav-secundária (Voltar/Home), alerts, CSP nonce via meta `csrf-token`.
- **Partials**: `_tarefa.html`, `_cartao.html` — reutilizados em listagens e AJAX.
- **Modais**: Estrutura padrão (overlay + painel), carregados via AJAX (`/dados` → render `visualizar.html` ou `editar.html`).
- **Formulários**: Classes CSS `.campo`, `.input`, `.btn`, `.btn-primario`, `.btn-secundario`, `.erro-campo`.
- **Grelhas**: CSS Grid (`modulos-grid`, `dashboard-grid`, `euro-layout`).
- **Responsivo**: `@media (max-width: 768px)`, `@media (max-width: 520px)` para bottom-sheets.

### 3.8 CSS — Design System (`pipe.css`)
- **Tokens semânticos**: `--cor-fundo`, `--cor-superficie`, `--cor-borda`, `--cor-primaria` (âmbar `#f59e0b`), `--cor-texto`, `--cor-sucesso/erro/info/aviso`.
- **Tema claro**: `[data-theme="light"]` override tokens — **não** duplicar regras.
- **Componentes reutilizáveis**: `.cartao`, `.input`, `.btn*`, `.alerta*`, `.metrica`, `.cartao-modulo`, `.bola-*`, `.item-jogo`, `.lista-jogos`.
- **Mobile-first**: Bottom-sheets para modais em `<520px` (`.janela-leitura`).

### 3.9 JavaScript (`pipe.js` + módulos próprios)
- **Base**: Alternância tema (localStorage), fechar alertas (click + auto 4s sucesso/info).
- **Módulos**: Cada módulo pode ter JS próprio (ex: `tarefas/index.html` inline scripts, `notas/index.js` se existir).
- **AJAX**: `fetch` com `credentials: 'include'`, headers `X-CSRFToken` (lido de meta tag), `Content-Type: application/json`.
- **PWA**: `manifest.json`, `sw.js` (network-first para CSS/JS/HTML, cache `pipe-v4`).

### 3.10 Testes (Pytest)
- **`conftest.py`**: Fixture `app` com `create_app('testing')`, `db.create_all()`, proteção `drop_all` contra BD real.
- **Fixtures**: `client`, `utilizador_a/b/c`, `_login()`, helpers `_criar_tarefa/nota/evento`.
- **Isolamento**: SQLite em memória, sessões em tempdir, `WTF_CSRF_ENABLED=False`.
- **Mocks**: `monkeypatch` para bloquear emails reais, APIs externas, notifications.
- **Cobertura**: Modelos, rotas (GET/POST), AJAX, partilha, seed, migrações.
- **Migrações testadas**: Aplicadas em `TestingConfig` via `db.create_all()` (não `flask db upgrade`).

---

## 4. Problemas, Inconsistências ou Riscos Encontrados

| # | Problema | Impacto no Inventário | Mitigação |
|---|----------|----------------------|-----------|
| 1 | **Decimais com `Float`** (Combustíveis `preco = db.Float`) | Precisão monetária (custos, preços venda, stock valorizado) | Usar `db.Numeric(12, 4)` para custos unitários, `db.Numeric(10, 2)` para preços venda; conversão em Python `Decimal` |
| 2 | **Sem `services.py` em Tarefas/Notas/Calendário** | Lógica de negócio espalhada nas routes | **Criar `services.py` no Inventário** desde o início (padrão Combustíveis) |
| 3 | **Partilha só para 3 tipos** (`tarefa`, `nota`, `evento`) | Inventário precisaria registar novo tipo em `PartilhaRecurso` | Se partilha for futura, preparar modelo genérico; por ora fora de âmbito |
| 4 | **Dashboard providers só para Tarefas/Calendário** | Inventário precisaria provider próprio para cards no dashboard | Implementar `InventarioProvider` se módulo aparecer no dashboard |
| 5 | **Seed só no registo (Tarefas)** | Categorias/Unidades de medida de referência precisam seed | Criar `seed.py` idempotente (ex: unidades `UN`, `KG`, `LT`, `CX`) |
| 6 | **Migrações manuais de baseline** | Nova migração para Inventário deve ser gerada via `flask db migrate` | Seguir fluxo: alterar models → `flask db migrate -m "msg"` → rever → testar → `flask db upgrade` |
| 7 | **Rate limiting em memória** (`memory://`) | Em produção multi-worker (Gunicorn) não partilha contadores | Aceitável para PythonAnywhere (single worker); documentar limitação |
| 8 | **Timezone naive UTC nas datas** (`datetime.utcnow`) | Consistência com `Europe/Lisbon` nos agendamentos | Usar `ZoneInfo('Europe/Lisbon')` para datas apresentadas; armazenar UTC |
| 9 | **UniqueConstraint nome + user_id** em Tags/Etiquetas | Categorias/Variantes precisarão constraints similares | Aplicar `__table_args__ = (db.UniqueConstraint('nome', 'user_id', name='uq_categoria_user'),)` |
| 10 | **Sem testes de migração automáticos** | Risco de migração quebrar em deploy | Testar migração em CI/local com `flask db upgrade` + `flask db check` |

---

## 5. Estratégia Recomendada para Implementar o Inventário

### 5.1 Estrutura de Módulo Proposta
```
app/inventario/
├── __init__.py              # Blueprint + import routes
├── models.py                # Categoria, Produto, Variante, Movimento, StockMinimo
├── forms.py                 # CategoriaForm, ProdutoForm, VarianteForm, MovimentoForm
├── services.py              # Lógica: stock_atual, valorizado, alertas, CSV export
├── routes.py                # Rotas CRUD + AJAX + API REST (se necessário)
├── seed.py                  # Categorias/Unidades base (idempotente)
└── dashboard.py             # Provider (opcional, para card no dashboard)
```

### 5.2 Modelo de Dados Preliminar
```python
# Categoria (hierárquica opcional: pai_id)
class Categoria(db.Model):
    __tablename__ = 'inventario_categorias'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(64), nullable=False)
    icone = db.Column(db.String(8), default='📦')
    pai_id = db.Column(db.Integer, db.ForeignKey('inventario_categorias.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('nome', 'user_id', name='uq_categoria_user'),)
    filhos = db.relationship('Categoria', backref=db.backref('pai', remote_side=[id]), lazy='dynamic')

# Produto (acabado)
class Produto(db.Model):
    __tablename__ = 'inventario_produtos'
    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(32), nullable=True)  # SKU interno
    nome = db.Column(db.String(128), nullable=False)
    descricao = db.Column(db.Text, nullable=True)
    categoria_id = db.Column(db.Integer, db.ForeignKey('inventario_categorias.id'), nullable=False, index=True)
    unidade = db.Column(db.String(8), nullable=False, default='UN')  # UN, KG, LT, CX, MT
    custo_medio = db.Column(db.Numeric(12, 4), default=0)  # PMP
    preco_venda = db.Column(db.Numeric(10, 2), nullable=True)
    ativo = db.Column(db.Boolean, default=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)
    data_edicao = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('codigo', 'user_id', name='uq_produto_codigo_user'),)
    categoria = db.relationship('Categoria', backref='produtos')
    variantes = db.relationship('Variante', backref='produto', lazy='dynamic', cascade='all, delete-orphan')

# Variante (tamanho + cor)
class Variante(db.Model):
    __tablename__ = 'inventario_variantes'
    id = db.Column(db.Integer, primary_key=True)
    produto_id = db.Column(db.Integer, db.ForeignKey('inventario_produtos.id'), nullable=False, index=True)
    tamanho = db.Column(db.String(32), nullable=True)  # S, M, L, XL, 42, 38, etc.
    cor = db.Column(db.String(32), nullable=True)
    codigo_barras = db.Column(db.String(64), nullable=True, unique=True)
    custo_medio = db.Column(db.Numeric(12, 4), default=0)
    preco_venda = db.Column(db.Numeric(10, 2), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    __table_args__ = (db.UniqueConstraint('produto_id', 'tamanho', 'cor', name='uq_variante_prod_tam_cor'),)
    movimentos = db.relationship('Movimento', backref='variante', lazy='dynamic')

# Movimento de stock (entradas, saídas, ajustes)
class Movimento(db.Model):
    __tablename__ = 'inventario_movimentos'
    ENTRADA = 'entrada'
    SAIDA = 'saida'
    AJUSTE = 'ajuste'
    TIPOS = (ENTRADA, SAIDA, AJUSTE)
    
    id = db.Column(db.Integer, primary_key=True)
    variante_id = db.Column(db.Integer, db.ForeignKey('inventario_variantes.id'), nullable=False, index=True)
    tipo = db.Column(db.String(8), nullable=False)  # entrada|saida|ajuste
    quantidade = db.Column(db.Numeric(10, 3), nullable=False)  # + para entrada, - para saída/ajuste
    custo_unitario = db.Column(db.Numeric(12, 4), nullable=True)  # só entradas
    documento = db.Column(db.String(64), nullable=True)  # ref. nota encomenda, guia, etc.
    observacoes = db.Column(db.Text, nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    data_movimento = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Propriedade calculada: stock_after = stock_before + quantidade
    # Stock atual = SUM(quantidade) por variante_id

# Stock Mínimo por variante
class StockMinimo(db.Model):
    __tablename__ = 'inventario_stock_minimo'
    id = db.Column(db.Integer, primary_key=True)
    variante_id = db.Column(db.Integer, db.ForeignKey('inventario_variantes.id'), nullable=False, unique=True)
    quantidade_minima = db.Column(db.Numeric(10, 3), nullable=False, default=0)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False)
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)
    data_edicao = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
```

### 5.3 Fluxo de Implementação (Etapa 2 → 3 → 4...)
1. **Etapa 2 — Planeamento**: Definir ficheiros exatos, migração, seeds, testes.
2. **Etapa 3 — Models + Migração**: Criar `models.py`, gerar migração Alembic, testar `upgrade`/`downgrade`.
3. **Etapa 4 — Services**: `services.py` com `calcular_stock(variante_id)`, `valorizar_stock(user_id)`, `alertas_stock_baixo(user_id)`, `exportar_csv(user_id)`.
4. **Etapa 5 — Forms + Routes**: CRUD Categorias/Produtos/Variantes, Movimentos (entrada/saída/ajuste), Histórico, Stock Mínimo.
5. **Etapa 6 — Frontend**: Templates (index, modais, partials), CSS (reutilizar tokens), JS (AJAX modais, toggle, CSV download).
6. **Etapa 7 — Testes**: Models, services, routes, AJAX, seed, migração.
7. **Etapa 8 — Integração**: Registar no `MODULOS_DISPONIVEIS`, provider dashboard, Loja de Módulos.
8. **Etapa 9 — Documentação**: Atualizar `Estado_Atual.md`, `CHANGELOG.md`, commit + push.

### 5.4 Decisões de Design Importantes
- **Produto vs Variante**: Produto = definição base (nome, categoria, unidade base); Variante = combinação tamanho+cor com stock próprio. Produtos sem variantes têm 1 variante "padrão" (tamanho=None, cor=None) criada automaticamente.
- **Stock calculado**: Não coluna `stock_atual` — calculado por `SUM(Movimento.quantidade)` agrupado por `variante_id`. View materializada ou propriedade híbrida se performance exigir.
- **Custo médio (PMP)**: Atualizado em `services.py` nas entradas: `novo_custo = ((stock_antigo * custo_antigo) + (qtd_nova * custo_nova)) / (stock_antigo + qtd_nova)`.
- **CSV Export**: `services.exportar_movimentos_csv(user_id, inicio, fim)` → `io.StringIO` + `csv.writer` → `Response` com `text/csv`.

---

## 6. Dependências/Funcionalidades Existentes para Reutilizar

| Funcionalidade | Localização | Como Reutilizar no Inventário |
|----------------|-------------|-------------------------------|
| **Autenticação/Autorização** | `app/auth/`, `login_required`, `admin_required` | `@login_required` em todas as rotas; ownership via `user_id` |
| **Partilha de recursos** | `app/partilha/` (`PartilhaRecurso`, utils) | Se partilha futura: registar tipo `produto`/`variante`; por ora não implementar |
| **Notificações** | `app/notifications/` (`notification_service`) | Alertas de stock mínimo → `notification_service.send(user, 'stock_baixo', ...)` |
| **Dashboard Providers** | `app/dashboard/` (`base.py`, `registry.py`) | Criar `InventarioProvider` com métricas: `produtos_ativos`, `variantes_com_stock_baixo`, `valor_stock` |
| **Loja de Módulos** | `app/modulos/` (`UserModulo`, `config.py`) | Adicionar `'inventario': {...}` em `MODULOS_DISPONIVEIS` |
| **Seed idempotente** | `app/tarefas/seed.py` (`semear_listas_predefinidas`) | `app/inventario/seed.py` → `semear_categorias_base()`, `semear_unidades_base()` |
| **Backup Service** | `app/services/backup_service.py` | Novo módulo incluído automaticamente nos backups diários (tabelas em `pipe.db`) |
| **Rate Limiting** | `app/extensions.py` (`limiter`) | `@limiter.limit("30/minute")` em POST/PUT/DELETE; `60/minute` em GET/listagem |
| **CSRF Protection** | `app/extensions.py` (`csrf`) | Automático; templates incluem `{{ csrf_token() }}` |
| **PWA / Service Worker** | `app/static/sw.js`, `manifest.json` | Funciona automaticamente; novo CSS/JS invalida cache via `?v=N` |
| **Temas Claro/Escuro** | `pipe.css` (`[data-theme="light"]`), `pipe.js` | Usar tokens semânticos; testar ambos os temas |
| **Test Fixtures** | `tests/conftest.py`, `test_partilha.py` | Fixtures `app`, `client`, `utilizador_a`, helpers `_criar_*` |

---

## 7. Pontos que Precisam de Decisão Antes de Implementar

| # | Decisão | Opções | Recomendação |
|---|---------|--------|--------------|
| 1 | **Unidades de medida** | Fixas (UN, KG, LT, CX, MT) vs configuráveis por user | Fixas (seed) + extensíveis via Categoria/Produto; evitar complexidade inicial |
| 2 | **Hierarquia de categorias** | Plana vs árvore (pai/filho) | Árvore opcional (`pai_id` self-referencial) — flexível sem custo |
| 3 | **Variante obrigatória** | Produto sem variante = 1 variante "padrão" auto-criada vs Produto = stock direto | Variante obrigatória (sempre existe 1 variante por produto) — simplifica queries de stock |
| 4 | **Custo médio (PMP) vs Último custo** | PMP (ponderado) vs último custo de entrada | PMP — standard contabilístico; implementar em `services.py` |
| 5 | **Preço de venda por variante ou por produto** | Herda do produto (override opcional) vs independente por variante | Produto define base; Variante pode sobrescrever `preco_venda` |
| 6 | **Movimento de ajuste** | Quantidade absoluta (novo stock) vs delta (+/-) | Delta (quantidade assinada) — consistente com entrada/saída; `tipo='ajuste'` |
| 7 | **Rastreabilidade de documentos** | Campo `documento` livre vs FK para tabela `Documento` | Campo livre (`String(64)`) — fora de âmbito integração compras/vendas |
| 8 | **Exportação CSV** | Apenas movimentos vs produtos + stock + movimentos | 3 endpoints: `/exportar/produtos`, `/exportar/stock`, `/exportar/movimentos` |
| 9 | **Dashboard card** | Mostrar apenas alertas stock baixo vs métricas completas | Métricas: `total_produtos`, `variantes_stock_baixo`, `valor_stock_total`, `ultimo_movimento` |
| 10 | **API REST vs Server-rendered** | Híbrido (página principal server, modais AJAX) vs Full SPA | Híbrido (padrão PIPE): `index.html` server-rendered, modais via AJAX `/dados`, ações via JSON |

---

## 8. Ficheiros Analisados (Lista Representativa)

### Core & Config
- `app/__init__.py` (225 linhas)
- `app/extensions.py` (14 linhas)
- `config.py` (143 linhas)
- `AGENTS.md`

### Módulos de Referência
- `app/tarefas/__init__.py`, `models.py`, `routes.py`, `forms.py`, `seed.py`
- `app/notas/__init__.py`, `models.py`, `routes.py`
- `app/calendario/__init__.py`, `models.py`, `routes.py`
- `app/combustiveis/__init__.py`, `models.py`, `routes.py`, `services.py`, `seed.py`
- `app/resumo_diario/__init__.py`, `models.py`, `routes.py`, `services.py`
- `app/modulos/__init__.py`, `models.py`, `config.py`, `routes.py`
- `app/partilha/__init__.py`, `models.py`, `utils.py`, `routes.py`
- `app/notifications/__init__.py`, `service.py`, `channels/`
- `app/dashboard/base.py`, `registry.py`

### Auth & Base
- `app/auth/models.py` (User, Convite)
- `app/templates/base.html`
- `app/static/css/pipe.css` (500+ linhas)
- `app/static/js/pipe.js`

### Testes & Migrações
- `tests/conftest.py`
- `tests/test_tarefas_listas_predefinidas.py`
- `tests/test_partilha.py`
- `tests/test_combustiveis_*.py`
- `migrations/versions/3b14f5bd26a5_baseline.py`
- `migrations/versions/c43fd13b2c0b_adiciona_tabela_partilha_recurso.py`
- `migrations/versions/a91e7c30d4b2_adiciona_meteorologia_previsao_cache.py`

### Deploy & Operação
- `docker-compose.yml` (web + worker imagens separadas)
- `Dockerfile`
- `requirements.txt`, `requirements-dev.txt`
- `scripts/backup_bd.py`
- `Estado_Atual.md`, `CHANGELOG.md`

---

## 9. Confirmação Final

**Confirmo expressamente que NÃO fiz qualquer alteração no repositório durante esta inspeção.**  
Apenas li ficheiros, analisei a estrutura e compilei este relatório técnico.

---

*Relatório gerado na Etapa 1 de preparação do Módulo Inventário. Próxima etapa: Planeamento detalhado (Etapa 2) com aprovação explícita antes de qualquer implementação.*