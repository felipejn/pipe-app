# PIPE — Plano Técnico Definitivo: Módulo Inventário

**Data:** 2026-12-08  
**Versão:** 1.0 (Etapa 2 — Planeamento)  
**Estado:** Aguarda aprovação para implementação  
**Autor:** Assistente IA PIPE

---

## 1. Resumo da Arquitetura Atual Confirmada

### 1.1. Estrutura Modular
O PIPE segue uma arquitetura modular baseada em Blueprints Flask. Cada módulo reside em `app/<modulo>/` com estrutura padrão:
- `__init__.py` — registo do Blueprint
- `models.py` — modelos SQLAlchemy (Flask-SQLAlchemy 3.1.1)
- `services.py` — regras de negócio (padrão Combustíveis)
- `routes.py` — endpoints HTTP (padrão Tarefas/Notas)
- `forms.py` — WTForms (quando aplicável)
- `decorators.py` — decoradores de autorização (quando aplicável)

### 1.2. Registo de Módulos
- `app/modulos/config.py` → `MODULOS_DISPONIVEIS` (dict com slug, nome, ícone, endpoint, descrição)
- `app/__init__.py` → `create_app()` regista blueprints e inicializa extensões
- Dashboard providers em `app/dashboard/base.py` + registry

### 1.3. Base de Dados
- **Principal:** SQLite (`instance/pipe.db`) via Flask-SQLAlchemy
- **Migrações:** Flask-Migrate 4.1.0 (Alembic) — `render_as_batch=True` para SQLite
- **Tarefas/Scheduler:** BD separada (`instance/tasks.db`) com engine SQLAlchemy própria
- **PRAGMA foreign_keys=ON:** Aplicado via listener `@event.listens_for(Engine, "connect")` em `app/tasks/models.py:_aplicar_pragmas()` — **deve ser replicado para a BD principal**

### 1.4. Autenticação e Segurança
- Flask-Login (`load_user` em `app/auth/models.py`)
- CSRF ativo global (`Flask-WTF 1.2.1`, `WTF_CSRF_ENABLED = True`)
- Rate limiting: `Flask-Limiter 3.8.0` com `storage_uri='memory://'`, `key_func=get_remote_address`
- Isolamento por `user_id` em **todas** as queries (padrão `_obter_xxx_ou_404`)

### 1.5. Padrões de Interface
- **Design System:** `app/static/css/pipe.css` — tokens CSS, temas claro/escuro via `[data-theme]`
- **Mobile-first:** Breakpoints 768px, 640px, 520px; cards em vez de tabelas; bottom-sheet (`<dialog>`) ≤ 520px
- **Modais AJAX:** Padrão `partilha/modal_partilhar.html` + JS inline
- **Touch targets:** ≥ 44px (verificar no CSS)
- **Componentes reutilizáveis:** `.cartao`, `.btn`, `.input`, `.alerta`, `.metrica`

### 1.6. Dependências Reais (requirements.txt)
```
Flask==3.1.3
Flask-SQLAlchemy==3.1.1  # SQLAlchemy 2.x com autobegin=True
Flask-Migrate==4.1.0
Flask-WTF==1.2.1
Flask-Limiter==3.8.0
WTForms==3.1.2
```

---

## 2. Baseline de Testes — Falhas Documentadas (Pré-Implementação)

### 2.1. `tests/test_assistente_combustiveis.py` — 25 falhas / 31 testes
**Causa raiz:** Testes dependem de dados de combustíveis que não existem na BD de teste (memória). A maioria falha com `'erro': 'Não há preços registados...'` ou `KeyError: 'precos'/'total'/'concelhos'`.
- **Não bloqueiam** o Inventário — módulo independente.
- **Registar:** 25 falhas esperadas antes de iniciar.

### 2.2. `tests/test_convites_email.py` — 1 falha / 18 testes
- **Falha:** `test_email_resumo_diario_usa_template_proprio_com_texto_escapado` — URL hardcoded `felipejn.pythonanywhere.com` vs `home-server.tail28173e.ts.net` (variável `PIPE_PUBLIC_URL`).
- **Não bloqueia** o Inventário.

---

## 3. Modelo de Dados Definitivo

### 3.1. Prefixo de Tabelas
Todas as tabelas: `inventario_<entidade>`

### 3.2. Entidades Principais

#### 3.2.1. Categoria (`inventario_categorias`)
| Campo | Tipo | Constraints |
|-------|------|-------------|
| id | Integer | PK |
| user_id | Integer | FK → utilizadores.id, NOT NULL, INDEX |
| nome | String(100) | NOT NULL |
| data_criacao | DateTime | DEFAULT utcnow |
| data_atualizacao | DateTime | DEFAULT utcnow, ON UPDATE utcnow |

**Constraints:**
- `UNIQUE (nome, user_id)` — nome único por utilizador
- `UNIQUE (id, user_id)` — **chave composta para FKs cruzadas** (ver §5)

**Relacionamentos:**
- `produtos` → `InventarioProduto` (backref `categoria`, lazy='dynamic')

#### 3.2.2. Produto (`inventario_produtos`)
| Campo | Tipo | Constraints |
|-------|------|-------------|
| id | Integer | PK |
| user_id | Integer | FK → utilizadores.id, NOT NULL, INDEX |
| categoria_id | Integer | NULLABLE, FK composto → (inventario_categorias.id, inventario_categorias.user_id) |
| nome | String(200) | NOT NULL |
| descricao | Text | NULLABLE |
| custo_padrao | Numeric(12,4) | NULLABLE, CHECK >= 0 |
| preco_padrao | Numeric(10,2) | NULLABLE, CHECK >= 0 |
| ativo | Boolean | DEFAULT True, NOT NULL |
| arquivado | Boolean | DEFAULT False, NOT NULL |
| data_criacao | DateTime | DEFAULT utcnow |
| data_atualizacao | DateTime | DEFAULT utcnow, ON UPDATE utcnow |

**Constraints:**
- `UNIQUE (id, user_id)` — **chave composta para FKs cruzadas**
- `CHECK (custo_padrao >= 0)`
- `CHECK (preco_padrao >= 0)`

**Relacionamentos:**
- `variantes` → `InventarioVariante` (backref `produto`, lazy='dynamic', cascade='all, delete-orphan')
- `categoria` → `InventarioCategoria` (backref `produtos`)

#### 3.2.3. Variante (`inventario_variantes`)
| Campo | Tipo | Constraints |
|-------|------|-------------|
| id | Integer | PK |
| user_id | Integer | FK → utilizadores.id, NOT NULL, INDEX |
| produto_id | Integer | NOT NULL, FK composto → (inventario_produtos.id, inventario_produtos.user_id) |
| sku | String(20) | NOT NULL, UNIQUE (user_id, sku) |
| tamanho | String(50) | NULLABLE |
| cor | String(50) | NULLABLE |
| custo | Numeric(12,4) | NULLABLE, CHECK >= 0 |
| preco | Numeric(10,2) | NULLABLE, CHECK >= 0 |
| stock_minimo | Numeric(10,3) | DEFAULT 0, CHECK >= 0 |
| unidade | String(10) | DEFAULT 'un', NOT NULL |
| ativo | Boolean | DEFAULT True, NOT NULL |
| arquivada | Boolean | DEFAULT False, NOT NULL |
| data_criacao | DateTime | DEFAULT utcnow |
| data_atualizacao | DateTime | DEFAULT utcnow, ON UPDATE utcnow |

**Constraints:**
- `UNIQUE (id, user_id)` — **chave composta para FKs cruzadas**
- `UNIQUE (user_id, sku)` — SKU único por utilizador
- `CHECK (custo >= 0)`, `CHECK (preco >= 0)`, `CHECK (stock_minimo >= 0)`
- **Unicidade produto+tamanho+cor** — via 4 índices únicos parciais (ver §3.3)

**Relacionamentos:**
- `movimentos` → `InventarioMovimento` (backref `variante`, lazy='dynamic')
- `produto` → `InventarioProduto` (backref `variantes`)

#### 3.2.4. Movimento (`inventario_movimentos`)
| Campo | Tipo | Constraints |
|-------|------|-------------|
| id | Integer | PK |
| user_id | Integer | FK → utilizadores.id, NOT NULL, INDEX |
| variante_id | Integer | NOT NULL, FK composto → (inventario_variantes.id, inventario_variantes.user_id) |
| tipo | String(10) | NOT NULL, CHECK IN ('entrada','saida','ajuste') |
| sentido | String(10) | NULLABLE, CHECK IN ('aumentar','diminuir') |
| quantidade | Numeric(10,3) | NOT NULL, CHECK > 0 |
| motivo | String(20) | NOT NULL, CHECK IN ('compra','venda','producao','perda','contagem','outro') |
| nota | Text | NULLABLE |
| data_movimento | DateTime | NOT NULL, DEFAULT utcnow, INDEX |
| data_criacao | DateTime | DEFAULT utcnow |

**Constraints de Coerência (CHECK):**
```sql
-- Entrada/Saída não têm sentido; Ajuste exige sentido
CHECK (
    (tipo IN ('entrada','saida') AND sentido IS NULL) OR
    (tipo = 'ajuste' AND sentido IN ('aumentar','diminuir'))
)
-- Quantidade sempre positiva
CHECK (quantidade > 0)
```

**Convenção Interna de Cálculo de Stock:**
```
stock = SUM(
    CASE 
        WHEN tipo = 'entrada' THEN quantidade
        WHEN tipo = 'saida' THEN -quantidade
        WHEN tipo = 'ajuste' AND sentido = 'aumentar' THEN quantidade
        WHEN tipo = 'ajuste' AND sentido = 'diminuir' THEN -quantidade
        ELSE 0
    END
)
```

**Imutabilidade:** Movimentos **nunca** são UPDATE/DELETE. Correção = novo movimento inverso.

#### 3.2.5. Sequência SKU (`inventario_sku_sequencia`)
| Campo | Tipo | Constraints |
|-------|------|-------------|
| user_id | Integer | PK, FK → utilizadores.id |
| proximo_numero | Integer | NOT NULL, DEFAULT 1 |

**Finalidade:** Garantir SKU sequencial persistente (`SPZ-000001`, `SPZ-000002`, ...), **nunca reutilizar SKUs eliminados** (gap na sequência).

---

### 3.3. Unicidade de Variantes com NULL (SQLite)

**Problema:** SQLite trata NULL como distinto em índices únicos → `UNIQUE (produto_id, tamanho, cor)` permite duplicados quando tamanho/cor são NULL.

**Solução:** 4 índices únicos parciais criados via `op.execute()` na migração:

```sql
-- 1. Tamanho E cor preenchidos
CREATE UNIQUE INDEX uq_var_tam_cor 
ON inventario_variantes (produto_id, tamanho, cor, user_id) 
WHERE tamanho IS NOT NULL AND cor IS NOT NULL;

-- 2. Tamanho preenchido, cor NULL
CREATE UNIQUE INDEX uq_var_tam_sem_cor 
ON inventario_variantes (produto_id, tamanho, user_id) 
WHERE tamanho IS NOT NULL AND cor IS NULL;

-- 3. Tamanho NULL, cor preenchida
CREATE UNIQUE INDEX uq_var_sem_tam_cor 
ON inventario_variantes (produto_id, cor, user_id) 
WHERE tamanho IS NULL AND cor IS NOT NULL;

-- 4. Ambos NULL (variante base)
CREATE UNIQUE INDEX uq_var_base 
ON inventario_variantes (produto_id, user_id) 
WHERE tamanho IS NULL AND cor IS NULL;
```

**Validação no Serviço:** `services.validar_unicidade_variante(produto_id, tamanho, cor, user_id)` — lança `ValueError` com mensagem legível antes de INSERT.

---

## 4. Regras de Negócio

### 4.1. Herança de Preços e Custos
```python
@property
def custo_efetivo(self):
    if self.custo is not None:
        return self.custo
    return self.produto.custo_padrao  # pode ser None

@property
def preco_efetivo(self):
    if self.preco is not None:
        return self.preco
    return self.produto.preco_padrao  # pode ser None
```
- Interface indica visualmente quando valor é herdado (ícone/badge "herdado")
- **Não duplicar** valores na variante

### 4.2. Cálculo de Stock
- **Leitura normal:** `variante.stock_atual` (property → `SUM(movimentos)`)
- **Escrita protegida:** `services._calcular_stock_com_lock(variante_id, sessao)` — dentro de transação `BEGIN IMMEDIATE`

### 4.3. Arquivamento e Eliminação
| Entidade | Condição | Ação |
|----------|----------|------|
| Variante | Sem movimentos | `DELETE` físico permitido |
| Variante | Com movimentos | `arquivada=True` (soft delete) |
| Produto | Sem histórico (movimentos das variantes) | `DELETE` físico permitido |
| Produto | Com histórico | `arquivado=True` + todas as variantes `arquivada=True` |
| Categoria | Com produtos associados | **409 Conflict** — não permitir |
| Movimento | Sempre | **Nunca** eliminável/alterável |

### 4.4. Criação em Lote de Variantes
**Entrada:** `produto_id`, `tamanhos: list[str]`, `cores: list[str]`, `custo`, `preco`, `stock_minimo`, `unidade`

**Política: ATÓMICA** — `BEGIN IMMEDIATE`, tudo ou nada.
- Gera produto cartesiano `tamanhos × cores`
- Para cada combinação:
  - Valida unicidade (serviço + índices parciais)
  - Reserva SKU via `gerar_proximo_sku()` (mesma transação)
- Se **qualquer** falha → `ROLLBACK` total, zero registos criados
- Retorno: `{'criadas': int, 'skus': list[str], 'ignoradas': list[dict]}`

**Contrato de Retorno (Único):**
```python
{
    'sucesso': bool,
    'criadas': int,
    'skus': list[str],           # SKUs efetivamente criados
    'ignoradas': list[dict],     # [{'tamanho', 'cor', 'motivo': 'duplicada'|'erro'}]
    'erro': str | None           # apenas se sucesso=False
}
```

---

## 5. Integridade e Isolamento de Dados (Cross-User)

### 5.1. Estratégia: Chaves Estrangeiras Compostas + PRAGMA foreign_keys=ON

**Tabelas referenciadas** (Categoria, Produto, Variante) ganham:
```python
__table_args__ = (
    UniqueConstraint('id', 'user_id', name='uq_<tabela>_id_user'),
    # ... outras constraints
)
```

**Tabelas referenciadoras** (Produto, Variante, Movimento) usam `ForeignKeyConstraint` explícito:
```python
# Produto → Categoria
ForeignKeyConstraint(
    ['categoria_id', 'user_id'],
    ['inventario_categorias.id', 'inventario_categorias.user_id'],
    name='fk_produto_categoria'
),

# Variante → Produto
ForeignKeyConstraint(
    ['produto_id', 'user_id'],
    ['inventario_produtos.id', 'inventario_produtos.user_id'],
    name='fk_variante_produto'
),

# Movimento → Variante
ForeignKeyConstraint(
    ['variante_id', 'user_id'],
    ['inventario_variantes.id', 'inventario_variantes.user_id'],
    name='fk_movimento_variante'
),
```

**Ativação SQLite:**
```python
# app/__init__.py — dentro de create_app(), após db.init_app(app)
from sqlalchemy import event
from sqlalchemy.engine import Engine

@event.listens_for(Engine, "connect")
def _ativar_fk_sqlite(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
```
> **Confirmado:** Padrão já usado em `app/tasks/models.py:_aplicar_pragmas()` para BD de tarefas. Replicar para engine principal.

### 5.2. Comportamento ON DELETE
- **Categoria → Produto:** `ON DELETE RESTRICT` (implícito via FK composta) — impede apagar categoria com produtos
- **Produto → Variante:** `ON DELETE RESTRICT` — impede apagar produto com variantes (serviço valida antes)
- **Variante → Movimento:** `ON DELETE RESTRICT` — movimentos impedem eliminação física da variante
- **Nenhuma cascata** que apague histórico de movimentos

### 5.3. Validação em Camadas
1. **BD:** FKs compostas + `PRAGMA foreign_keys=ON` + CHECK constraints
2. **Serviço:** `obter_variante_ou_erro(variante_id, user_id)` → valida propriedade antes de qualquer operação
3. **Rota:** `@inventario_requerido` decorator + `first_or_404()` com filtro `user_id`
4. **Interface:** IDs nunca expostos sem validação; AJAX valida ownership no servidor

---

## 6. Transações, Concorrência e BEGIN IMMEDIATE

### 6.1. Contexto: SQLAlchemy 2.x + Flask-SQLAlchemy 3.1.1
- `autobegin=True` (padrão): sessão inicia transação **implicitamente** no primeiro `execute()`/`flush()`
- SQLite: transação real inicia no **primeiro comando DML** (INSERT/UPDATE/DELETE)
- `BEGIN IMMEDIATE` deve ser o **primeiro comando** da transação para adquirir lock de escrita imediatamente

### 6.2. Padrão Obrigatório: `_executar_com_lock_escrita(fn)`

```python
# app/inventario/services.py
from sqlalchemy import text
from app import db

def _executar_com_lock_escrita(fn, *args, **kwargs):
    """
    Executa fn dentro de transação com BEGIN IMMEDIATE.
    
    Regras:
    - Se já há transação ativa (in_transaction()), faz rollback prévio para garantir
      que BEGIN IMMEDIATE seja o primeiro comando.
    - fn NÃO deve chamar commit/rollback — o wrapper gere.
    - Retorna o resultado de fn.
    - Em exceção: rollback automático + re-raise.
    """
    # 1. Se há transação ativa (leitura prévia), rebobinar para começar limpo
    if db.session.in_transaction():
        db.session.rollback()
    
    # 2. Iniciar transação SQLAlchemy (marca autobegin)
    db.session.begin()
    
    # 3. BEGIN IMMEDIATE — primeiro comando na ligação SQLite
    db.session.execute(text("BEGIN IMMEDIATE"))
    
    try:
        resultado = fn(*args, **kwargs)
        db.session.commit()
        return resultado
    except Exception:
        db.session.rollback()
        raise
```

**Por que `rollback()` prévio?**
- `in_transaction()` = True após qualquer `SELECT` (autobegin)
- `BEGIN IMMEDIATE` falharia se transação já iniciada (mesmo que só leitura)
- Rollback limpo → `begin()` → `BEGIN IMMEDIATE` garante lock de escrita **imediato**

### 6.3. Funções Públicas vs Internas

| Tipo | Responsabilidade | Exemplo |
|------|------------------|---------|
| **Pública** | Inicia/termina transação via `_executar_com_lock_escrita` | `registar_movimento()`, `criar_variantes_lote()`, `gerar_proximo_sku()` |
| **Interna** | Executa dentro de transação já aberta; **sem** commit/rollback | `_calcular_stock_com_lock()`, `_reservar_sku()`, `_validar_stock_suficiente()` |

### 6.4. Geração de SKU — Concorrência Segura

```python
def _reservar_sku(user_id):
    """Interna: usa transação já aberta (BEGIN IMMEDIATE ativo)."""
    seq = db.session.execute(
        text("SELECT proximo_numero FROM inventario_sku_sequencia WHERE user_id = :uid FOR UPDATE"),
        {'uid': user_id}
    ).fetchone()
    if not seq:
        # Inicialização preguiçosa (upsert dentro da mesma transação)
        db.session.execute(
            text("INSERT INTO inventario_sku_sequencia (user_id, proximo_numero) VALUES (:uid, 1)"),
            {'uid': user_id}
        )
        numero = 1
    else:
        numero = seq[0]
        db.session.execute(
            text("UPDATE inventario_sku_sequencia SET proximo_numero = proximo_numero + 1 WHERE user_id = :uid"),
            {'uid': user_id}
        )
    return f"SPZ-{numero:06d}"

def gerar_proximo_sku(user_id):
    """Pública: chamada isolada (ex.: preview no modal lote)."""
    return _executar_com_lock_escrita(_reservar_sku, user_id)
```

- `FOR UPDATE` dentro de `BEGIN IMMEDIATE` serializa acesso à linha da sequência
- **Nunca** `MAX(id)` ou contagem — gap garantido

### 6.5. Registo de Movimento — Exemplo Completo

```python
def registar_movimento(user_id, variante_id, tipo, quantidade, motivo, sentido=None, nota=None, data_movimento=None):
    """Pública: transação atómica com validação de stock."""
    
    def _inner():
        # 1. Validar propriedade + lock na variante (SELECT ... FOR UPDATE)
        variante = db.session.execute(
            text("""
                SELECT v.id, v.user_id, v.ativo, v.arquivada
                FROM inventario_variantes v
                WHERE v.id = :vid AND v.user_id = :uid
                FOR UPDATE
            """),
            {'vid': variante_id, 'uid': user_id}
        ).fetchone()
        if not variante:
            raise ValueError("Variante não encontrada")
        if not variante.ativo or variante.arquivada:
            raise ValueError("Variante inativa ou arquivada")
        
        # 2. Calcular stock ATUAL dentro da transação (consistente)
        stock_atual = _calcular_stock_com_lock(variante_id)
        
        # 3. Validar regras de negócio
        if tipo == 'saida' and stock_atual < quantidade:
            raise ValueError(f"Stock insuficiente: {stock_atual} < {quantidade}")
        if tipo == 'ajuste' and sentido == 'diminuir' and stock_atual < quantidade:
            raise ValueError(f"Stock insuficiente para ajuste: {stock_atual} < {quantidade}")
        if tipo in ('entrada', 'saida') and sentido is not None:
            raise ValueError("Entrada/Saída não aceitam sentido")
        if tipo == 'ajuste' and sentido not in ('aumentar', 'diminuir'):
            raise ValueError("Ajuste exige sentido 'aumentar' ou 'diminuir'")
        
        # 4. Inserir movimento
        db.session.execute(text("""
            INSERT INTO inventario_movimentos 
            (user_id, variante_id, tipo, sentido, quantidade, motivo, nota, data_movimento, data_criacao)
            VALUES (:uid, :vid, :tipo, :sentido, :qtd, :motivo, :nota, :dm, datetime('now'))
        """), {
            'uid': user_id, 'vid': variante_id, 'tipo': tipo, 'sentido': sentido,
            'qtd': quantidade, 'motivo': motivo, 'nota': nota,
            'dm': data_movimento or datetime.utcnow()
        })
        
        return {'stock_novo': _calcular_stock_com_lock(variante_id)}
    
    return _executar_com_lock_escrita(_inner)
```

### 6.6. Cenários de Concorrência Testados (Ver §16.3)
| Cenário | Stock Inicial | Ops Simultâneas | Esperado |
|---------|---------------|-----------------|----------|
| A | 5 | 2 saídas × 4 | 1 sucesso, 1 erro, stock final = 1 |
| B | 10 | 2 saídas × 3 | 2 sucessos, stock final = 4 |
| C | 0 | 2 entradas × 5 | 2 sucessos, stock final = 10 |

**Testes:** BD SQLite em **ficheiro temporário** (não `:memory:`), threads independentes, `busy_timeout=5000`, sessões Flask próprias por thread.

---

## 7. Precisão Numérica (Decimal)

| Campo | Precisão BD | Python | Justificativa |
|-------|-------------|--------|---------------|
| Custo | `NUMERIC(12,4)` | `Decimal` 4 casas | Custos internos, margens, médias |
| Preço | `NUMERIC(10,2)` | `Decimal` 2 casas | Valores de venda, moeda EUR |
| Quantidade/Stock | `NUMERIC(10,3)` | `Decimal` 3 casas | Unidades fracionadas (ex.: metros, kg) |

**Regras:**
- **Nunca** `float` em cálculos monetários
- Modelos: `db.Numeric(precision, scale)` → SQLAlchemy devolve `Decimal`
- JSON: `str(decimal)` ou `format(decimal, 'f')` — **nunca** `float()`
- SQLite armazena como TEXT/NUMERIC exato; sem perda de precisão

---

## 8. Interface — Mobile-First

### 8.1. Breakpoints (pipe.css)
```css
@media (max-width: 768px)  { /* tablet */ }
@media (max-width: 640px)  { /* mobile grande */ }
@media (max-width: 520px)  { /* mobile padrão → bottom-sheet */ }
@media (max-width: 390px)  { /* iPhone 12/13/14 Pro */ }
@media (max-width: 375px)  { /* iPhone SE/12/13 mini */ }
@media (max-width: 360px)  { /* Android pequeno */ }
```

### 8.2. Lista de Produtos (Mobile)
- **Cards** (`.cartao`) em vez de tabela
- Cada card: nome, categoria, nº variantes, stock resumido (baixo/esgotado/ok)
- Expansível (`<details>`/`<summary>` ou JS toggle) → variantes inline
- Busca + filtros acessíveis (sticky topo)

### 8.3. Registo de Movimentos
- **Bottom-sheet** (`<dialog>`) ≤ 520px; **Modal** centrado > 520px
- Campos: tipo (radio), quantidade (number, step=0.001), motivo (select), nota (textarea opcional)
- Botões ≥ 44px altura; feedback imediato (loading + toast)

### 8.4. Detalhe de Produto
- Header: nome, categoria, custo/preço efetivo (badge "herdado" se aplica)
- Lista variantes (cards compactos): SKU, tamanho, cor, stock, custo/preço efetivo
- Aba/secao "Histórico" com filtros (tipo, período, motivo)
- Alerta visual stock baixo/esgotado por variante

### 8.5. Estados de Stock (Visual + Texto)
| Estado | Condição | Cor | Ícone | Texto |
|--------|----------|-----|-------|-------|
| Normal | stock > minimo | --cor-sucesso | ✅ | "Stock OK" |
| Baixo | 0 < stock ≤ minimo | --cor-aviso | ⚠️ | "Stock baixo" |
| Esgotado | stock = 0 | --cor-erro | 🚫 | "Esgotado" |

**Não depender só de cor** — sempre ícone + texto.

### 8.6. CSS/JS Próprios do Módulo
- `app/static/css/inventario.css` — estende tokens do design system
- `app/static/js/inventario.js` — módulo ES6, inicializa em `DOMContentLoaded`
- Bottom-sheet: `<dialog id="dialog-inventario">` + `showModal()` / `close()`

---

## 9. Segurança

### 9.1. Checklist Obrigatório
- [ ] `@login_required` em todas as rotas
- [ ] Filtro `user_id` em **todas** queries (models, services, routes)
- [ ] `@inventario_requerido` decorator valida módulo ativo para o user
- [ ] CSRF: formulários POST + AJAX headers `X-CSRFToken`
- [ ] Rate limiting: `@limiter.limit("30/minute")` em escritas/exportação
- [ ] Validação servidor: WTForms + validação manual em services
- [ ] Escaping: templates Jinja2 auto-escape; JS `textContent` não `innerHTML`
- [ ] CSV Formula Injection: `neutralizar_csv_valor()` (ver §10)

### 9.2. Decorator `@inventario_requerido`
```python
# app/inventario/decorators.py
from functools import wraps
from flask import abort
from flask_login import current_user
from app.modulos.models import UserModulo

def inventario_requerido(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not UserModulo.query.filter_by(
            user_id=current_user.id, modulo_slug='inventario', ativo=True
        ).first():
            abort(403, description="Módulo Inventário não ativado")
        return f(*args, **kwargs)
    return decorated
```

---

## 10. Exportação CSV

### 10.1. Duas Exportações
1. **Variantes** — todas as variantes do utilizador (ativas + arquivadas)
2. **Movimentos** — movimentos filtrados (período, tipo, variante)

### 10.2. Neutralização CSV Formula Injection
```python
# app/inventario/services.py
import re

def neutralizar_csv_valor(valor: str) -> str:
    """
    Remove espaços/controle iniciais e prefixa ' se começa com = + - @
    Aplicado APENAS a valores string; números/datas exportados sem aspas.
    """
    if valor is None:
        return ''
    s = str(valor).lstrip(' \t\r\n\x00\x0b\x0c')  # lstrip espaços + controles
    if s and s[0] in ('=', '+', '-', '@'):
        return "'" + s
    return s
```
**Testes:** `=IMPORTXML`, `  +123`, `\t-456`, `@SUM`, `normal` → `'=IMPORTXML`, `'+123`, `'-456`, `'@SUM`, `normal`

### 10.3. Formato
- Encoding: `utf-8-sig` (BOM para Excel)
- Delimitador: `;` (PT-PT)
- Datas: `DD/MM/YYYY HH:MM`
- Números: `Decimal` → string com `.` decimal; Excel PT-PT importa corretamente com `utf-8-sig`
- `csv.writer(..., quoting=csv.QUOTE_MINIMAL)` — só aspas quando necessário

---

## 11. Migração e Base de Dados

### 11.1. Procedimento
1. `flask db revision -m "add_inventario_module"` — gera esqueleto
2. **Revisão manual** do ficheiro: adicionar FKs compostas, índices parciais, CHECKs, tabela SKU
3. `flask db upgrade` em **ambiente de teste** (BD vazia + dados de seed)
4. Verificar: `sqlite3 instance/pipe.db ".schema inventario_*"`
5. Testar downgrade/upgrade idempotente
6. **Nunca** `db.create_all()` em produção
7. Deploy: `docker compose up -d --build` → `flask db upgrade` no contentor

### 11.2. Estrutura da Migração (Resumo)
```python
def upgrade():
    # 1. inventario_sku_sequencia
    op.create_table(...)
    
    # 2. inventario_categorias
    op.create_table(..., UniqueConstraint('id', 'user_id', name='uq_cat_id_user'))
    op.create_index('ix_inventario_categorias_user_id', 'inventario_categorias', ['user_id'])
    
    # 3. inventario_produtos
    op.create_table(
        ..., 
        ForeignKeyConstraint(['categoria_id','user_id'], ['inventario_categorias.id','inventario_categorias.user_id'], name='fk_prod_cat'),
        UniqueConstraint('id', 'user_id', name='uq_prod_id_user')
    )
    op.create_index('ix_inventario_produtos_user_id', 'inventario_produtos', ['user_id'])
    
    # 4. inventario_variantes
    op.create_table(
        ...,
        ForeignKeyConstraint(['produto_id','user_id'], ['inventario_produtos.id','inventario_produtos.user_id'], name='fk_var_prod'),
        UniqueConstraint('id', 'user_id', name='uq_var_id_user'),
        UniqueConstraint('user_id', 'sku', name='uq_var_user_sku')
    )
    op.create_index('ix_inventario_variantes_user_id', 'inventario_variantes', ['user_id'])
    op.create_index('ix_inventario_variantes_produto_id', 'inventario_variantes', ['produto_id'])
    
    # 5. Índices únicos parciais (op.execute)
    op.execute("CREATE UNIQUE INDEX uq_var_tam_cor ...")
    op.execute("CREATE UNIQUE INDEX uq_var_tam_sem_cor ...")
    op.execute("CREATE UNIQUE INDEX uq_var_sem_tam_cor ...")
    op.execute("CREATE UNIQUE INDEX uq_var_base ...")
    
    # 6. inventario_movimentos
    op.create_table(
        ...,
        ForeignKeyConstraint(['variante_id','user_id'], ['inventario_variantes.id','inventario_variantes.user_id'], name='fk_mov_var'),
        CheckConstraint("tipo IN ('entrada','saida','ajuste')", name='ck_mov_tipo'),
        CheckConstraint("sentido IN ('aumentar','diminuir') OR sentido IS NULL", name='ck_mov_sentido'),
        CheckConstraint("quantidade > 0", name='ck_mov_qtd_pos'),
        CheckConstraint("motivo IN ('compra','venda','producao','perda','contagem','outro')", name='ck_mov_motivo'),
        CheckConstraint(
            "(tipo IN ('entrada','saida') AND sentido IS NULL) OR (tipo='ajuste' AND sentido IN ('aumentar','diminuir'))",
            name='ck_mov_tipo_sentido'
        )
    )
    op.create_index('ix_inventario_movimentos_user_id', 'inventario_movimentos', ['user_id'])
    op.create_index('ix_inventario_movimentos_variante_id', 'inventario_movimentos', ['variante_id'])
    op.create_index('ix_inventario_movimentos_data_movimento', 'inventario_movimentos', ['data_movimento'])
```

---

## 12. Matriz de Testes Obrigatórios

### 12.1. Modelos e Integridade (`tests/test_inventario_models.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| M01 | Criar categoria | OK |
| M02 | Categoria nome duplicado (mesmo user) | IntegrityError |
| M03 | Categoria mesmo nome (outro user) | OK (isolamento) |
| M04 | SKU duplicado (mesmo user) | IntegrityError |
| M05 | SKU automático sequencial | SPZ-000001, SPZ-000002... |
| M06 | SKU eliminado não reutilizado | Gap na sequência |
| M07 | Variante duplicada (4 combinações NULL) | IntegrityError (índices parciais) |
| M08 | FK composta cross-user (produto→categoria outro user) | IntegrityError |
| M09 | FK composta cross-user (variante→produto outro user) | IntegrityError |
| M10 | FK composta cross-user (movimento→variante outro user) | IntegrityError |
| M11 | CHECK custo/preço/quantidade ≥ 0 | IntegrityError se negativo |
| M12 | CHECK tipo/sentido coerentes | IntegrityError se inválido |
| M13 | Movimento imutável (UPDATE/DELETE) | Bloqueado (trigger ou service) |

### 12.2. Stock e Movimentos (`tests/test_inventario_stock.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| S01 | Entrada aumenta stock | stock = +qtd |
| S02 | Saída diminui stock | stock = -qtd |
| S03 | Ajuste aumentar | stock = +qtd |
| S04 | Ajuste diminuir | stock = -qtd |
| S05 | Saída > stock | ValueError "Stock insuficiente" |
| S06 | Stock zero inicial | 0 |
| S07 | Quantidade inválida (≤0) | ValueError |
| S08 | Histórico imutável | Tentativa UPDATE/DELETE → erro |
| S09 | Stock variante = SUM movimentos | Cálculo correto |
| S10 | Stock produto = SUM variantes | Agregação correta |

### 12.3. Transações e Concorrência (`tests/test_inventario_concorrencia.py`)
**Configuração:** BD SQLite ficheiro temporário (`tempfile.mkstemp`), `busy_timeout=5000`, threads com `app.app_context()` próprio + `db.session` independente.

| ID | Cenário | Setup | Threads | Esperado |
|----|---------|-------|---------|----------|
| C01 | Duas saídas concorrentes | stock=5 | 2 × saída 4 | 1 OK, 1 erro, stock=1 |
| C02 | Duas saídas possíveis | stock=10 | 2 × saída 3 | 2 OK, stock=4 |
| C03 | Duas entradas concorrentes | stock=0 | 2 × entrada 5 | 2 OK, stock=10 |

**Métricas:** Timeout 10s/teste; logar `database is locked` retries; limpeza BD temp no `tearDown`.

### 12.4. Criação em Lote (`tests/test_inventario_lote.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| L01 | Combinações cartesianas corretas | 3 tam × 2 cor = 6 variantes |
| L02 | SKUs únicos sequenciais | SPZ-000001..SPZ-000006 |
| L03 | Duplicada (mesma tam+cor) | Ignorada, `ignoradas` no retorno |
| L04 | Falha atómica (uma inválida) | Rollback total, `sucesso=False` |
| L05 | Contrato de retorno consistente | Dict com chaves fixas |

### 12.5. Preços e Custos (`tests/test_inventario_precos.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| P01 | Variante com custo próprio | Usa próprio |
| P02 | Variante sem custo → herda produto | Usa produto.custo_padrao |
| P03 | Nenhum definido | `None` |
| P04 | Alterar produto.custo_padrao → variantes herdadas atualizam | Dinâmico (property) |
| P05 | Precisão Decimal (4/2/3 casas) | Sem perda float |

### 12.6. Arquivamento e Eliminação (`tests/test_inventario_arquivo.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| A01 | Eliminar variante sem movimentos | DELETE OK |
| A02 | Arquivar variante com movimentos | `arquivada=True`, movimentos intactos |
| A03 | Eliminar produto sem histórico | DELETE OK |
| A04 | Arquivar produto com histórico | `arquivado=True` + variantes `arquivada=True` |
| A05 | Eliminar categoria com produtos | 409 / IntegrityError |
| A06 | Movimentos nunca apagados | Contagem inalterada |

### 12.7. Segurança e Exportação (`tests/test_inventario_seguranca.py`)
| ID | Teste | Esperado |
|----|-------|----------|
| S01 | Login obrigatório | 401/redirect login |
| S02 | Acesso cross-user (GET/POST) | 404 |
| S03 | CSRF token válido | 200; inválido → 400 |
| S04 | ID manipulado (outro user) | 404 |
| S05 | Exportação só próprios dados | Contagem = user data |
| S06 | CSV Formula Injection neutralizado | `=IMPORTXML` → `'=IMPORTXML` |
| S07 | Rate limiting escrita | 429 após limite |

---

## 13. Plano de Implementação Faseado (14 Tarefas)

| # | Tarefa | Objetivo | Ficheiros | Dependências | Critério de Aceitação |
|---|--------|----------|-----------|--------------|----------------------|
| 1 | **Scaffold + Models + Migração + PRAGMA FK** | Estrutura base, modelos SQLAlchemy, migração revisada, listener FK | `app/inventario/__init__.py`, `models.py`, `migrations/versions/xxx_add_inventario.py`, `app/__init__.py` (listener + blueprint), `app/modulos/config.py` | — | Migração `upgrade/downgrade` limpa em BD teste; `PRAGMA foreign_keys=ON` ativo; modelos importam sem erro |
| 2 | **Forms (WTForms)** | Formulários Categoria/Produto/Variante/Movimento/Lote | `app/inventario/forms.py` | T1 | Validação servidor funciona; CSRF integrado |
| 3 | **Services Core** | Stock, movimentos, herança, transações (`_executar_com_lock_escrita`), SKU persistente | `app/inventario/services.py` | T1 | `registar_movimento()` atómico; `gerar_proximo_sku()` concorrente; stock calculado on-the-fly |
| 4 | **Services Lote + CSV** | Criação em lote atómica + exportação CSV com neutralização | `app/inventario/services.py` (extensão) | T3 | `criar_variantes_lote()` atómico; `exportar_variantes_csv()`, `exportar_movimentos_csv()` seguros |
| 5 | **Routes Categorias** | CRUD + AJAX + decorator `@inventario_requerido` | `app/inventario/routes.py` (parcial), `decorators.py` | T1, T2 | Listar/criar/editar/arquivar; 404 cross-user; 409 se tem produtos |
| 6 | **Routes Produtos** | CRUD + validação FK cross-user | `app/inventario/routes.py` (extensão) | T1, T2, T5 | Listar/criar/editar/arquivar; herança preços visível |
| 7 | **Routes Variantes** | CRUD + lote + SKU preview + índices parciais | `app/inventario/routes.py` (extensão) | T1, T2, T3, T4 | Listar/criar/editar/arquivar; lote atómico; preview SKU |
| 8 | **Routes Movimentos** | Registo + histórico + stock baixo | `app/inventario/routes.py` (extensão) | T1, T3 | Entrada/saída/ajuste; histórico paginado; alerta stock baixo |
| 9 | **Export CSV** | Endpoints `/exportar/variantes.csv`, `/exportar/movimentos.csv` | `app/inventario/routes.py` (extensão) | T4, T8 | CSV válido; neutralização; rate limiting; só user data |
| 10 | **CSS + JS Mobile-First** | Componentes, bottom-sheet, touch targets, cards | `app/static/css/inventario.css`, `app/static/js/inventario.js`, templates | T5–T9 | Checklist mobile 360/375/390px; bottom-sheet ≤520px; ≥44px |
| 11 | **Testes Concorrência** | 3 cenários com threads + BD ficheiro | `tests/test_inventario_concorrencia.py` | T3 | C01, C02, C03 passam; sem flakiness |
| 12 | **Testes Integração + Regressão + Baseline** | Suite completa + baseline assistente/combustiveis + convites | `tests/test_inventario_*.py` (todas) | T11 | 0 regressões; baseline documentado |
| 13 | **Documentação Final** | Atualizar `Estado_Atual.md`, `CHANGELOG.md`, README módulo | `Estado_Atual.md`, `CHANGELOG.md` | T12 | Docs coerentes com implementação |
| 14 | **Revisão Final + Entrega** | Code review, validação manual, commit + push | — | T13 | Aprovação explícita; commit segue padrão; push remoto |

---

## 14. Riscos Técnicos e Mitigação

| Risco | Prob. | Impacto | Mitigação |
|-------|-------|---------|-----------|
| FK compostas SQLite + SQLAlchemy + Alembic não criam índice automático | Média | Alto | Testar migração T1 exaustivamente; fallback: validação no service + índices manuais |
| `BEGIN IMMEDIATE` com scoped session Flask-SQLAlchemy | Média | Alto | Padrão `_executar_com_lock_escrita` testado isoladamente (T3) antes de integrar |
| Índices parciais no Alembic (`op.execute`) | Baixa | Médio | Testar upgrade/downgrade; documentar SQL exato na migração |
| Neutralização CSV incompleta | Baixa | Alto | Testes exaustivos T9 + T12 (fórmulas, espaços, controles, Unicode) |
| Decimal → JSON em AJAX (float acidental) | Média | Médio | Routes convertem `Decimal → str` antes de `jsonify`; testes de serialização |
| Race condition SKU em lote | Baixa | Alto | `gerar_proximo_sku` usa mesma transação `BEGIN IMMEDIATE` + `FOR UPDATE` |
| Mobile bottom-sheet em iOS Safari | Média | Médio | Testar em dispositivo real; fallback modal se `<dialog>` falhar |

---

## 15. Decisões Arquiteturais — Respostas Explícitas

1. **Estrutura dos modelos:** 4 entidades + 1 tabela técnica SKU; prefixo `inventario_`; `user_id` em todas; `Numeric` para monetário/quantidade; `archivado`/`arquivada` para soft delete.
2. **Unicidade variantes NULL:** 4 índices únicos parciais SQLite + validação service.
3. **Integridade cross-user:** FK compostas `(id, user_id)` nas referenciadas + `ForeignKeyConstraint` explícito nas referenciadoras + `PRAGMA foreign_keys=ON` listener no engine principal.
4. **SKU sem reutilização:** Tabela `inventario_sku_sequencia` (user_id PK, proximo_numero); `gerar_proximo_sku()` com `BEGIN IMMEDIATE` + `FOR UPDATE`; gap garantido.
5. **Controlo de transações:** Funções públicas usam `_executar_com_lock_escrita(fn)` → rollback se transação ativa → `begin()` → `BEGIN IMMEDIATE` → executa fn → commit/rollback. Internas **não** fazem commit/rollback.
6. **BEGIN IMMEDIATE com SQLAlchemy 2.x:** Ver §6.2 — rollback prévio limpa autobegin de leitura; `BEGIN IMMEDIATE` é primeiro comando DML.
7. **Conflitos transações internas:** Internas assumem transação aberta; nunca chamam `begin()`/`commit()`/`rollback()`; públicas envolvem tudo no wrapper.
8. **Consistência lote:** Atómico — `BEGIN IMMEDIATE` único; SKUs reservados sequencialmente; falha → rollback total.
9. **Stock negativo concorrência:** `BEGIN IMMEDIATE` + `SELECT ... FOR UPDATE` na variante + validação stock dentro da mesma transação; serialização garantida.
10. **Testes concorrência:** BD ficheiro temp + threads + sessões Flask independentes + `busy_timeout=5000`; 3 cenários obrigatórios.
11. **Cálculos decimais:** `db.Numeric(p,s)` + Python `Decimal`; JSON = `str(Decimal)`; nunca `float`.
12. **Migrações:** Flask-Migrate apenas; revisão manual; teste em BD limpa; nunca `create_all()` produção.
13. **Interface mobile-first:** Cards, bottom-sheet ≤520px, breakpoints 768/640/520/390/375/360, touch ≥44px, design system PIPE.
14. **Ficheiros alterados:** `app/__init__.py` (blueprint + listener FK), `app/modulos/config.py` (registo módulo), novos em `app/inventario/`, templates, static.
15. **Testes criados:** 7 ficheiros de teste (modelos, stock, concorrência, lote, preços, arquivo, segurança) + integração.
16. **Riscos:** Tabela acima (§14).

---

## 16. Ambiente de Execução e Deploy

### 16.1. Docker (Confirmado)
```yaml
# docker-compose.yml — serviços existentes
services:
  pipe:       # web (Gunicorn)
  pipe-worker: # scheduler/tasks
```
- Volumes: `/opt/pipe/instance:/app/instance` (BD + sessões + backups)
- `PIPE_TASKS_WORKER_PROCESS=1` no worker
- **Inventário não requer worker dedicado** — só web

### 16.2. Passos de Deploy Pós-Migração
```bash
# No servidor (via SSH ou CI/CD)
cd /opt/pipe
git pull
docker compose build
docker compose up -d
docker compose exec pipe flask db upgrade   # aplica migração Inventário
# Verificar: docker compose logs pipe | grep -i inventario
```
**Apenas `git pull` + `docker compose up -d` + `flask db upgrade`** — sem passos extra.

---

## 17. Confirmações Finais

✅ **Nenhum ficheiro de código alterado** durante esta etapa de planeamento  
✅ **Nenhuma migração executada**  
✅ **Nenhuma base de dados modificada**  
✅ **Baseline de testes documentado** (25 falhas assistente_combustiveis, 1 falha convites_email)  
✅ **Versões reais confirmadas** (Flask 3.1.3, SQLAlchemy 2.x via Flask-SQLAlchemy 3.1.1, etc.)  
✅ **Arquitetura inspecionada** (módulos referenciais, patterns, migrações, design system)  
✅ **Plano completo e coerente** — pronto para aprovação

---

## 18. Próximo Passo

**Aguardando aprovação explícita** para iniciar **Etapa 3 — Implementação (Tarefa 1)**.

Após aprovação:
1. Iniciar Tarefa 1: Scaffold + Models + Migração + PRAGMA FK listener
2. Validar migração em BD de teste
3. Prosseguir sequencialmente pelas 14 tarefas
4. Relatório de implementação após cada tarefa para revisão

---

*Fim do plano técnico definitivo — PIPE Inventário v1.0*