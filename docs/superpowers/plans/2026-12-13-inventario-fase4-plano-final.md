# Plano da Fase 4 — Inventário: Histórico Global, Fotografias e Exportação CSV

**Versão:** Final Revisada (2026-12-13)  
**Estado:** Aguarda aprovação para implementação  
**Base:** Fase 3 aprovada (395 testes a passar)  
**Restrição:** Sem commits, push, deploy ou migrações até autorização explícita

---

## Sumário das Tarefas

| Tarefa | Descrição | Dependências |
|--------|-----------|--------------|
| **T1** | Serviço de histórico global + `HistoricoGlobalDTO` | — |
| **T2** | Rota e template de histórico global (HTML) | T1 |
| **T3** | Exportação CSV (streaming com validação *inline* e contagem real de bytes) | T1 |
| **T4** | Fotografias: backend (upload, validação rigorosa, reprocessamento sRGB, armazenamento atómico) | — (paralelizável com T1) |
| **T5** | Fotografias: frontend (listagem, detalhe, formulários) | T4 |
| **T6** | Atalho "Contei X" na lista de stock | Fase 3 concluída |

---

## 1. T1 — Serviço de Histórico Global

### 1.1 Ficheiros Envolvidos
- `app/inventario/services.py` — nova função `listar_movimentos_global()` + `HistoricoGlobalDTO`
- `app/inventario/forms.py` — `HistoricoFiltrosForm` (validação de parâmetros)

### 1.2 Especificação Técnica

#### `HistoricoGlobalDTO` (novo, não altera `MovimentoDTO`)
```python
@dataclass(slots=True)
class HistoricoGlobalDTO:
    id: int
    data_movimento: datetime
    tipo: str              # 'entrada' | 'saida' | 'ajuste'
    sentido: str | None    # 'aumentar' | 'diminuir' | None
    quantidade: Decimal
    motivo: str            # 'compra' | 'venda' | 'producao' | 'perda' | 'contagem' | 'outro'
    nota: str | None
    # Contexto do produto/variante
    produto_id: int
    produto_nome: str
    variante_id: int
    variante_sku: str
    variante_tamanho: str | None
    variante_cor: str | None
    unidade: str
```

#### `listar_movimentos_global(user_id, *, termo=None, produto_id=None, variante_id=None, tipo=None, motivo=None, data_de=None, data_ate=None, pagina=1, por_pagina=25)`
- **Join**: `InventarioMovimento` → `InventarioVariante` → `InventarioProduto`
- **Filtros**:
  - `termo`: pesquisa `ILIKE` em `produto.nome`, `variante.sku`, `variante.tamanho`, `variante.cor`
  - `produto_id`, `variante_id`: igualdade exata
  - `tipo`, `motivo`: igualdade exata (valores controlados)
  - `data_de`, `data_ate`: intervalo inclusivo em `data_movimento`
- **Ordenação**: `data_movimento DESC, id DESC` (determinística)
- **Paginação**: `por_pagina` limitado a 100; retorna `total`, `pagina`, `por_pagina`, `total_paginas`, `itens: list[HistoricoGlobalDTO]`
- **Isolamento**: `WHERE InventarioMovimento.user_id = :user_id` em *todas* as queries

### 1.3 Índices
- Existente: `ix_inventario_movimento_user_id_data_movimento` (`user_id, data_movimento`)
- Avaliar em produção: índice composto `(user_id, variante_id, data_movimento)` se `JOIN` for lento

### 1.4 Testes (12)
1. Acesso autenticado / 401 anónimo / 403 sem módulo
2. Lista vazia → estrutura correta
3. Pesquisa por `termo` (nome produto, SKU, tamanho, cor)
4. Filtro `produto_id` / `variante_id`
5. Filtro `tipo` (entrada/saida/ajuste)
6. Filtro `motivo` (compra/venda/producao/perda/contagem/outro)
7. Filtro `data_de` / `data_ate` / intervalo
8. Paginação: primeira, intermédia, última, fora do intervalo → vazio
9. Ordenação determinística (data + id)
10. Isolamento por utilizador (utilizador A não vê movimentos de B)
11. Parâmetros inválidos → `ValidacaoInventario` / 400
12. Datas invertidas (`data_de > data_ate`) → erro de validação

---

## 2. T2 — Rota e Template de Histórico Global

### 2.1 Ficheiros Envolvidos
- `app/inventario/routes.py` — `GET /inventario/historico` (`inventario.historico_global`)
- `app/templates/inventario/historico.html` (novo)
- `app/templates/inventario/_navegacao.html` — adicionar "Histórico" no grupo diário
- `app/templates/inventario/_componentes.html` — macro `render_movimento_global_linha()`

### 2.2 Especificação da Interface

#### Navegação (ordem no grupo diário)
`Início` → `Stock` → **`Histórico`** → `Produtos` → `Configuração`

#### Página `/inventario/historico`
- **Cabeçalho**: "Histórico de movimentos" + subtítulo "Todos os movimentos de stock"
- **Pesquisa única**: `<input type="search" name="q" placeholder="Produto, variante, SKU, tamanho ou cor">`
- **Filtros** (formulário GET, submissão por botão):
  - Tipo: select (Todos / Entrada / Saída / Ajuste)
  - Motivo: select (Todos / Compra / Venda / Produção / Perda / Contagem / Outro)
  - Data de início: `datetime-local`
  - Data de fim: `datetime-local`
  - Botões: "Filtrar" (submit) + "Limpar" (link para URL base)
- **Tabela** (responsiva, scroll horizontal em mobile):
  | Coluna | Conteúdo |
  |--------|----------|
  | Data / Hora | `dd/mm/YYYY HH:MM` |
  | Produto | Nome do produto (link → histórico individual filtrado por esse produto) |
  | Variante | `SKU` + `(tamanho / cor)` se existirem |
  | Tipo | "Entrada de stock" / "Saída de stock" / "Ajuste de contagem" |
  | Sentido | "Aumenta" / "Diminui" / — |
  | Quantidade | `1.234 un` (3 casas, vírgula decimal PT-PT) |
  | Motivo | "Compra" / "Venda" / "Produção" / "Perda" / "Contagem" / "Outro" |
  | Nota | Texto ou "—" |
- **Paginação**: "Anterior" / "Página X de Y" / "Seguinte" (preserva todos os filtros)
- **Estado vazio**: "Sem movimentos" ou "Nenhum movimento com estes filtros"
- **Acessibilidade**: `aria-live` na contagem, `scope="col"` nos `<th>`, labels associados

#### Link para histórico individual
- Clicar no nome do produto → `/inventario/variantes/<id>/movimentos/historico?produto_id=<id>&...` (preserva filtros atuais)

### 2.3 Testes (10)
1. Renderização completa (cabeçalho, pesquisa, filtros, tabela, paginação)
2. Pesquisa `q` filtra correctamente
3. Cada filtro isolado (tipo, motivo, data_de, data_ate)
4. Combinação de múltiplos filtros
5. Paginação navega e preserva filtros
6. Ordenação cronológica descendente
7. Estado vazio (sem movimentos / sem resultados com filtros)
8. Link do produto abre histórico individual com filtro `produto_id`
9. Acessibilidade: labels, aria, navegação por teclado
10. Navegação destaca "Histórico" como activo

---

## 3. T3 — Exportação CSV

### 3.1 Ficheiros Envolvidos
- `app/inventario/routes.py` — `GET /inventario/historico/exportar` (`inventario.historico_exportar`)
- `app/inventario/services.py` — `exportar_movimentos_global()` (gerador)

### 3.2 Especificação Técnica

#### Rota
```
GET /inventario/historico/exportar?q=&tipo=&motivo=&data_de=&data_ate=
```
- **Parâmetros**: idênticos à listagem (sem `pagina`/`por_pagina`)
- **Resposta**: `text/csv; charset=utf-8` com `Content-Disposition: attachment; filename="historico-stock-YYYY-MM-DD-HHMM.csv"`

#### Geração *streaming* com validação *inline* e contagem real de bytes UTF-8
```python
import csv
import tempfile
import os
from io import BytesIO

def exportar_movimentos_global(user_id, *, termo=None, produto_id=None, ...):
    """
    Gera CSV para ficheiro temporário em modo binário, validando limites durante a escrita.
    Conta bytes reais UTF-8 (incluindo BOM, separadores, acentos).
    Retorna caminho do ficheiro temporário se dentro dos limites.
    Levanta ExportacaoExcedeLimites se ultrapassar linhas ou bytes.
    """
    # Ficheiro temporário em modo binário para contagem exacta de bytes
    fd, temp_path = tempfile.mkstemp(suffix='.csv')
    try:
        with os.fdopen(fd, 'wb') as f:
            writer = csv.writer(
                BytesIO(),  # buffer intermediário para encoding controlado
                delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n'
            )
            
            # Preparar linhas como strings, depois codificar para bytes UTF-8
            def write_row(campos):
                buffer = BytesIO()
                w = csv.writer(buffer, delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n')
                w.writerow(campos)
                return buffer.getvalue()
            
            # BOM UTF-8 + cabeçalho
            bom = '\ufeff'.encode('utf-8')
            header_bytes = write_row([
                'Data/Hora', 'Produto', 'Variante (SKU)', 'Tamanho', 'Cor',
                'Tipo', 'Sentido', 'Quantidade', 'Unidade', 'Motivo', 'Nota'
            ])
            f.write(bom)
            f.write(header_bytes)
            linhas = 1
            bytes_escritos = len(bom) + len(header_bytes)
            
            # Query base (sem LIMIT/OFFSET)
            stmt = _build_movimentos_global_query(user_id, termo, produto_id, ...)
            
            for row in session.execute(stmt):
                dto = _to_historico_global_dto(row)
                linha_bytes = write_row(_formatar_linha_csv(dto))
                
                # Validação *inline* ANTES de escrever
                if linhas + 1 > current_app.config['MAX_CSV_ROWS']:
                    raise ExportacaoExcedeLimites(f'Excede {MAX_CSV_ROWS} linhas')
                if bytes_escritos + len(linha_bytes) > current_app.config['MAX_CSV_BYTES']:
                    raise ExportacaoExcedeLimites(f'Excede {MAX_CSV_BYTES} bytes')
                
                f.write(linha_bytes)
                linhas += 1
                bytes_escritos += len(linha_bytes)
            
            return temp_path
    except Exception:
        # Limpeza garantida em qualquer erro
        try: os.unlink(temp_path)
        except OSError: pass
        raise
```

#### Formula Injection — regra única aplicada a **todos os campos textuais**
```python
import re

def _sanitizar_celula(valor: str) -> str:
    """Normaliza e protege contra Formula Injection."""
    if valor is None:
        return ''
    s = str(valor)
    # 1. Quebras de linha → espaço
    s = s.replace('\r', ' ').replace('\n', ' ')
    # 2. Remove caracteres de controlo (exceto tab/CR/LF já tratados)
    s = re.sub(r'[\x00-\x08\x0B-\x1F\x7F]', '', s)
    # 3. Trim à esquerda (espaços e tabs)
    s = s.lstrip(' \t')
    # 4. Prefixo de fórmula?
    if s and s[0] in ('=', '+', '-', '@'):
        s = "'" + s
    return s
```

#### Formatação de Valores
| Tipo | Formato | Sanitização |
|------|---------|-------------|
| Texto (produto, variante, motivo, nota, SKU, tamanho, cor) | `_sanitizar_celula()` | Sim |
| Data/Hora | `dd/mm/YYYY HH:MM` | Não (formato fixo) |
| Tipo/Sentido | "Entrada de stock" / "Aumenta" / etc. | Não (valores controlados) |
| Quantidade | `'{:.3f}'.format(q).replace('.', ',')` | **Não** (vírgula decimal PT-PT, não começa com `=+-\@`) |
| Unidade | "un" / "kg" / etc. | Não (valor controlado) |

#### CSV Escaping
- `csv.writer(..., delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n')`
- Aspas só quando o campo contém `;`, `"`, `\n`, `\r`
- UTF-8 **com BOM** (`\ufeff` no início do ficheiro)

#### Limites (config)
```python
MAX_CSV_ROWS = 5000      # linhas (cabeçalho + dados)
MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MB
```

#### Comportamento em Excesso
- Interrompe escrita imediatamente **antes** de exceder
- Elimina ficheiro temporário
- Rota devolve `abort(413, 'Exportação excede o limite de 5000 linhas / 5 MB. Aplique filtros.')`
- **Nenhum** ficheiro residual deixado em disco

#### Limpeza do Ficheiro Temporário em Sucesso
- Rota usa `send_file(temp_path, ...)` com `after_request` registado para `os.unlink(temp_path)`
- Se cliente fechar ligação durante download → `teardown_request` garante limpeza

#### Exportação Completa
- **Todos** os registos que satisfazem os filtros (sem paginação)
- A paginação aplica-se **apenas** à tabela HTML

### 3.3 Testes (14)
1. CSV válido: headers, separador `;`, BOM UTF-8, encoding correto
2. Formula Injection bloqueado: `=CMD`, `+A1`, `-B2`, `@SUM`, ` =X` (espaço inicial), `\t=Y` (tab inicial)
3. Formula Injection **não** aplicado a quantidades (ex.: `1,234` mantém-se)
4. Caracteres de controlo removidos (`\x00`, `\x1F`, `\x7F`)
5. Quebras de linha normalizadas para espaço
6. Limite de linhas: 5001 registos → 413 antes de transferência
7. Limite de bytes: registos com acentos/UTF-8 → contagem real de bytes, 413 antes de transferência
8. Ficheiro temporário eliminado em caso de excesso/erro
9. Ficheiro temporário eliminado após download concluído (`after_request`)
10. Ficheiro temporário eliminado se cliente abortar download (`teardown_request`)
11. Filtros aplicados na exportação (mesmo resultado que listagem sem paginação)
12. Isolamento por utilizador (utilizador A não exporta dados de B)
13. Nome do ficheiro: `historico-stock-YYYY-MM-DD-HHMM.csv`
14. Streaming: memória constante independentemente do tamanho (até limite)

---

## 4. T4 — Fotografias: Backend

### 4.1 Ficheiros Envolvidos
- `app/inventario/models.py` — coluna `foto_path` em `InventarioProduto`
- `app/inventario/services.py` — `guardar_foto_produto()`, `apagar_foto_produto()`, `obter_foto_produto()`
- `app/inventario/forms.py` — `FotoProdutoForm` (validação)
- `app/inventario/routes.py` — rotas de upload, serve, delete
- `config.py` — novas configurações
- `requirements.txt` / `pyproject.toml` — dependências fixadas
- `Dockerfile` — instalação a partir de ficheiro de dependências
- `docker-compose.yml` — volume `/opt/pipe/uploads:/app/uploads`
- Migração Alembic: `alembic revision --autogenerate -m "adiciona foto_path a inventario_produto"`

### 4.2 Migração (Única, Reversível)
```sql
-- alembic upgrade head
ALTER TABLE inventario_produto ADD COLUMN foto_path VARCHAR(255) NULL;
-- Guarda caminho relativo a UPLOAD_FOLDER: "<user_id>/<uuid12>_norm.webp"
-- alembic downgrade -1 remove a coluna
```

### 4.3 Configurações (`config.py`)
```python
# Uploads de fotografias — alinhado com volume Docker /app/uploads
UPLOAD_FOLDER = os.environ.get('PIPE_UPLOAD_FOLDER') or '/app/uploads'
MAX_FOTO_MB = _env_int('PIPE_MAX_FOTO_MB', 5)
FOTO_ALLOWED_MIME = {'image/jpeg', 'image/png', 'image/webp'}
FOTO_MAX_DIMENSION = 2000
FOTO_MAX_PIXELS = 4_000_000
FOTO_THUMB_SIZE = (300, 300)
FOTO_OUTPUT_FORMAT = 'WEBP'
FOTO_OUTPUT_QUALITY = 85
FOTO_OUTPUT_LOSSLESS = True
```

> **Nota**: Em desenvolvimento (`instance/uploads`), testing (temp dir), produção (`/app/uploads`). O `PIPE_UPLOAD_FOLDER` permite override por ambiente.

### 4.4 Dependências Fixadas (`requirements.txt` ou `pyproject.toml`)
```
# Imagem e validação
Pillow==10.4.0
python-magic==0.4.27
```

> **Versões**: Fixadas explicitamente. `Dockerfile` instala via `pip install -r requirements.txt`.

### 4.5 Dockerfile (Adições)
```dockerfile
# Bibliotecas de sistema para python-magic e Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmagic1 \
    libjpeg-dev zlib1g-dev libwebp-dev \
 && rm -rf /var/lib/apt/lists/*

# Python packages a partir de requirements.txt (versões fixadas)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
```

### 4.6 docker-compose.yml (Volume Alinhado)
```yaml
services:
  pipe:
    volumes:
      - /opt/pipe/instance:/app/instance
      - /opt/pipe/uploads:/app/uploads   # Persistente fora do contentor, alinhado com UPLOAD_FOLDER=/app/uploads
  pipe-worker:
    volumes:
      - /opt/pipe/instance:/app/instance
      - /opt/pipe/uploads:/app/uploads   # Mesmo volume se worker precisar aceder
```

### 4.7 Pipeline de Upload e Validação — Atómico e Seguro

```python
def guardar_foto_produto(user_id: int, produto_id: int, conteudo: bytes) -> str:
    """
    Valida, reprocessa e guarda fotografia de forma atómica.
    Retorna caminho relativo (foto_path) para gravar no modelo.
    Levanta ValidacaoInventario / StorageError em falha.
    Garante: nenhum ficheiro órfão em caso de erro parcial.
    """
    # 1. Tamanho do ficheiro (antes de tudo)
    max_bytes = MAX_FOTO_MB * 1024 * 1024
    if len(conteudo) > max_bytes:
        raise ValidacaoInventario(f'Ficheiro excede {MAX_FOTO_MB} MB')

    # 2. MIME real via python-magic (OBRIGATÓRIO)
    try:
        import magic
        mime = magic.Magic(mime=True).from_buffer(conteudo[:8192])
    except (ImportError, AttributeError, OSError) as e:
        current_app.logger.error(f'python-magic indisponível: {e}')
        raise ValidacaoInventario('Validação de imagem indisponível. Tente mais tarde.')  # HTTP 503
    
    if mime not in FOTO_ALLOWED_MIME:
        raise ValidacaoInventario('Formato não suportado. Use JPEG, PNG ou WebP.')

    # 3. Abrir imagem (Pillow) — valida dimensões IMEDIATAMENTE após open(), ANTES de load()
    from PIL import Image, ImageOps, ImageCms, ImageFile
    import warnings
    
    ImageFile.LOAD_TRUNCATED_IMAGES = False  # segurança: rejeita truncados
    
    # Tratar DecompressionBombWarning como erro
    warnings.filterwarnings('error', category=Image.DecompressionBombWarning)
    
    try:
        img = Image.open(BytesIO(conteudo))
        # Verificar dimensões e píxeis IMEDIATAMENTE (disponíveis após open, sem load completo)
        largura, altura = img.size
        if max(largura, altura) > FOTO_MAX_DIMENSION:
            raise ValidacaoInventario(f'Dimensão máxima excedida ({FOTO_MAX_DIMENSION} px).')
        if largura * altura > FOTO_MAX_PIXELS:
            raise ValidacaoInventario(f'Número de píxeis excedido ({FOTO_MAX_PIXELS:,}).')
        
        # Agora forçar descodificação completa para validar integridade
        img.load()
    except Image.DecompressionBombError:
        raise ValidacaoInventario('Imagem demasiado grande (decompression bomb).')
    except Image.DecompressionBombWarning:
        # Warning promovido a erro via filterwarnings
        raise ValidacaoInventario('Imagem demasiado grande (decompression bomb warning).')
    except (OSError, SyntaxError) as e:
        raise ValidacaoInventario('Ficheiro de imagem inválido ou corrompido.')
    finally:
        warnings.resetwarnings()

    # 4. Reprocessamento completo
    # 4.1 Correção de orientação EXIF + remoção de EXIF
    img = ImageOps.exif_transpose(img)
    
    # 4.2 Conversão EFETIVA para sRGB (sem fallback fictício)
    img = _converter_para_srgb(img)
    
    # 4.3 Tratamento de transparência/canal alfa
    # WebP lossless suporta alfa; converter para RGBA se tiver transparência, senão RGB
    if img.mode in ('RGBA', 'LA', 'PA'):
        # Manter alfa para WebP lossless
        pass  # img já está em modo com alfa
    elif img.mode != 'RGB':
        img = img.convert('RGB')
    
    # 4.4 Redimensionar se necessário (mantém proporção)
    if max(img.size) > FOTO_MAX_DIMENSION:
        img.thumbnail((FOTO_MAX_DIMENSION, FOTO_MAX_DIMENSION), Image.Resampling.LANCZOS)

    # 5. Gerar nomes únicos (isolamento por utilizador)
    import uuid, hashlib
    uid_dir = str(user_id)
    uuid12 = uuid.uuid4().hex[:12]
    sha8 = hashlib.sha256(conteudo).hexdigest()[:8]
    nome_base = f"{uuid12}_{sha8}"
    
    # Caminhos relativos a UPLOAD_FOLDER
    rel_original = f"{uid_dir}/{nome_base}_norm.webp"
    rel_thumb = f"{uid_dir}/{nome_base}_thumb.webp"
    abs_original = os.path.join(current_app.config['UPLOAD_FOLDER'], rel_original)
    abs_thumb = os.path.join(current_app.config['UPLOAD_FOLDER'], rel_thumb)
    
    # 6. Escrita atómica: ficheiros temporários + rename
    temp_files = []
    try:
        # Criar diretório do utilizador
        os.makedirs(os.path.dirname(abs_original), exist_ok=True)
        
        # 6.1 Guardar original normalizado (WebP lossless) — ficheiro temporário + rename
        temp_orig = abs_original + '.tmp'
        img.save(temp_orig, format='WEBP', lossless=True, method=6)
        temp_files.append(temp_orig)
        os.replace(temp_orig, abs_original)  # atómico no mesmo filesystem
        temp_files.remove(temp_orig)
        
        # 6.2 Gerar e guardar thumbnail (WebP quality=85) — ficheiro temporário + rename
        thumb = img.copy()
        thumb.thumbnail(FOTO_THUMB_SIZE, Image.Resampling.LANCZOS)
        temp_thumb = abs_thumb + '.tmp'
        thumb.save(temp_thumb, format='WEBP', quality=FOTO_OUTPUT_QUALITY, method=6)
        temp_files.append(temp_thumb)
        os.replace(temp_thumb, abs_thumb)  # atómico
        temp_files.remove(temp_thumb)
        
    except Exception:
        # Limpeza de QUALQUER ficheiro temporário/parcial em caso de erro
        for tf in temp_files:
            try: os.unlink(tf)
            except OSError: pass
        # Limpeza de ficheiros finais se foram criados parcialmente
        for pf in (abs_original, abs_thumb):
            try: os.unlink(pf)
            except OSError: pass
        raise

    # 7. Retornar caminho do original normalizado
    return rel_original
```

#### Conversão Efetiva para sRGB (`_converter_para_srgb`) — Sem Fallback Fictício
```python
def _converter_para_srgb(img: Image.Image) -> Image.Image:
    """
    Converte a imagem para sRGB usando gestão de cor ICC.
    - Se tem perfil ICC válido: converte via ImageCms.profileToProfile()
    - Se NÃO tem perfil ICC: assume sRGB (padrão web para JPEG/PNG/WebP), apenas garante modo RGB/RGBA
    - Se perfil ICC inválido/não suportado: REJEITA a imagem (levanta ValidacaoInventario)
    - Remove perfil ICC do resultado (já é sRGB)
    """
    from PIL import ImageCms
    import io
    
    # Perfil sRGB de referência (built-in do Pillow)
    try:
        srgb_profile = ImageCms.createProfile('sRGB')
    except Exception as e:
        current_app.logger.error(f'Falha ao criar perfil sRGB de referência: {e}')
        raise ValidacaoInventario('Erro interno de processamento de cor.')
    
    # Verificar se a imagem tem perfil ICC incorporado
    icc_profile = img.info.get('icc_profile')
    
    if icc_profile:
        try:
            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_profile))
            # Converter usando gestão de cor — outputMode preserva alfa se existir
            output_mode = 'RGBA' if img.mode in ('RGBA', 'LA', 'PA') else 'RGB'
            img = ImageCms.profileToProfile(img, src_profile, srgb_profile, outputMode=output_mode)
        except (ImageCms.PyCMSError, OSError, ValueError) as e:
            current_app.logger.warning(f'Perfil ICC inválido/não suportado: {e}')
            raise ValidacaoInventario('Perfil de cor da imagem não suportado. Converta para sRGB antes de fazer upload.')
    else:
        # Sem perfil ICC: assumir sRGB para JPEG/PNG/WebP (padrão web)
        # Apenas garantir modo RGB ou RGBA (preservar alfa se existir)
        if img.mode not in ('RGB', 'RGBA'):
            if img.mode in ('LA', 'PA'):
                img = img.convert('RGBA')
            else:
                img = img.convert('RGB')
    
    # Remover perfil ICC da imagem resultante (já é sRGB)
    if 'icc_profile' in img.info:
        del img.info['icc_profile']
    
    return img
```

### 4.8 Rotas

| Método | Rota | Nome | Descrição |
|--------|------|------|-----------|
| `POST` | `/inventario/produtos/<int:produto_id>/foto` | `inventario.produto_foto_upload` | Upload (multipart/form-data, campo `foto`) |
| `GET` | `/inventario/produtos/<int:produto_id>/foto` | `inventario.produto_foto` | Serve original normalizado (WebP) |
| `GET` | `/inventario/produtos/<int:produto_id>/foto/thumb` | `inventario.produto_foto_thumb` | Serve thumbnail (WebP) |
| `DELETE` | `/inventario/produtos/<int:produto_id>/foto` | `inventario.produto_foto_apagar` | Apaga ficheiros + limpa `foto_path` |

#### Segurança nas Rotas de Serviço
- **Isolamento por utilizador**: `foto_path` começa com `<user_id>/` → rota verifica `current_user.id` antes de servir
- **Path traversal**: Nomes gerados por UUID+SHA; validação `os.path.commonpath([abs_path, UPLOAD_FOLDER]) == UPLOAD_FOLDER`
- **Cabeçalhos**: `Content-Security-Policy: default-src 'none'; img-src 'self'`, `X-Content-Type-Options: nosniff`

### 4.9 Arquivo / Reativação / Eliminação
| Ação | Comportamento dos Ficheiros |
|------|----------------------------|
| **Arquivar produto** | `foto_path` mantido; ficheiros **não apagados** |
| **Reativar produto** | `foto_path` mantido; ficheiros **não apagados** |
| **Eliminar produto** | Só permitido se **sem movimentos** (FK `InventarioMovimento` → `InventarioVariante` → `InventarioProduto`). Se permitido → apaga `<uuid>_norm.webp` + `<uuid>_thumb.webp` + limpa `foto_path` |

### 4.10 Testes (26)
1. Upload JPEG válido → guarda `_norm.webp` + `_thumb.webp`, retorna `foto_path`
2. Upload PNG válido → mesmo comportamento
3. Upload WebP válido → mesmo comportamento
4. Rejeita MIME inválido (ex.: `image/gif`, `application/pdf`)
5. Rejeita ficheiro > 5 MB
6. Rejeita se `python-magic` indisponível (mock import error → 503)
7. Rejeita dimensões > 2000 px **imediatamente após `Image.open()`, antes de `load()`**
8. Rejeita píxeis > 4 M **imediatamente após `Image.open()`, antes de `load()`**
9. `DecompressionBombError` capturado → erro controlado
10. `DecompressionBombWarning` promovido a erro → erro controlado
11. Ficheiro corrompido/truncado → erro controlado
12. Conversão sRGB: imagem com perfil ICC válido → convertida corretamente
13. Conversão sRGB: imagem sem perfil ICC → assumido sRGB, modo RGB/RGBA preservado
14. Perfil ICC inválido/não suportado → rejeita com erro controlado (sem fallback fictício)
15. Transparência/canal alfa preservado em WebP lossless
16. EXIF orientation corrigido e removido
17. Nomes únicos: dois uploads iguais → dois ficheiros diferentes (UUID)
18. Isolamento utilizador: utilizador A não acede ficheiros de B
19. Path traversal bloqueado (`commonpath` validação)
20. Rota serve original normalizado (WebP, `Content-Type: image/webp`)
21. Rota serve thumbnail (WebP, 300×300 máx)
22. DELETE apaga ambos ficheiros e limpa `foto_path`
23. Arquivar produto preserva ficheiros e `foto_path`
24. Reativar produto preserva ficheiros e `foto_path`
25. Eliminação definitiva só sem movimentos; apaga ficheiros
26. **Escrita atómica**: falha a meio (ex.: disco cheio) → zero ficheiros órfãos (temp + partial cleanup)

---

## 5. T5 — Fotografias: Frontend

### 5.1 Ficheiros Envolvidos
- `app/templates/inventario/produtos.html` — thumbnail 32×32 na listagem
- `app/templates/inventario/produto_detalhe.html` — foto original (máx 400px largura) + botões
- `app/templates/inventario/produto_form.html` (ou `_componentes.html`) — campo file com preview
- `app/templates/inventario/_componentes.html` — macros `render_foto_thumb()`, `render_foto_detalhe()`, `render_foto_upload()`
- `app/static/css/pipe.css` — estilos responsivos, drag-and-drop area

### 5.2 Especificação da Interface

#### Listagem de Produtos (`produtos.html`)
- Coluna "Foto" (primeira) com thumbnail 32×32 `object-fit: cover`
- Placeholder SVG se sem foto (ícone genérico, cor neutra)
- `alt="Foto de <nome do produto>"`

#### Detalhe do Produto (`produto_detalhe.html`)
- Foto original normalizada (máx `width: 400px; height: auto;`)
- Botão "Alterar foto" → abre modal/área de upload
- Botão "Remover foto" → confirmação → `DELETE /foto`
- `alt="Foto de <nome do produto>"`

#### Formulário Criar/Editar Produto
- Área drag-and-drop + click para selecionar
- Preview imediato (client-side `FileReader`) antes de submeter
- Validação client-side: tipo (image/*), tamanho (≤ 5 MB) — **mas servidor revalida sempre**
- Campo oculto `foto_path` preservado ao editar (só atualiza se novo ficheiro)

#### Acessibilidade
- `aria-label` nos botões "Alterar", "Remover"
- `role="alert"` para erros de upload
- Navegação por teclado completa
- Contraste WCAG AA nas áreas de drop

### 5.3 Testes (6)
1. Thumbnail aparece na listagem (com/sem foto)
2. Foto original aparece no detalhe (máx 400px)
3. Upload via formulário cria foto + thumbnail
4. Remoção apaga ficheiros e atualiza UI
5. Preview client-side funciona antes de submit
6. Responsivo: mobile (stack), tablet, desktop

---

## 6. T6 — Atalho "Contei X" na Lista de Stock

### 6.1 Ficheiros Envolvidos
- `app/templates/inventario/stock.html` — botão "Contei" + modal inline
- `app/inventario/routes.py` — suporte a `?inline=1` em `corrigir_opcao` (render parcial)
- `app/static/css/pipe.css` — estilos do modal inline

### 6.2 Fluxo
1. Na lista de stock, cada linha tem botão "Contei" ao lado de "Corrigir"
2. Click → abre modal pequeno (ou expande inline) com:
   - Pergunta: "Quantas unidades contaste?"
   - Campo numérico (step=0.001, min=0) + botões −/+
   - Stock actual visível: "Stock actual: 12,345 un"
   - Botões: "Confirmar" / "Cancelar"
3. "Confirmar" → `POST /inventario/corrigir/<variante_id>` com `quantidade` → renderiza preview de correção (reutiliza `correcao_confirmar.html` parcial)
4. Confirmação final → grava ajuste → fecha modal → atualiza linha na lista (HTMX ou reload)
5. "Cancelar" / click fora → fecha modal sem alterações

### 6.3 Testes (4)
1. Botão "Contei" aparece em cada linha de stock
2. Modal abre com stock actual preenchido
3. Confirmação → preview correto → gravação → linha atualizada
4. Cancelamento → sem alterações

---

## 7. Segurança e Validação — Resumo Transversal

| Vetor | Mitigação |
|-------|-----------|
| **Upload malicioso** | `python-magic` MIME real + Pillow `open()` + dimensões/píxeis **antes de `load()`** + `DecompressionBombWarning`/`Error` |
| **Path traversal** | Nomes UUID + SHA; verificação `commonpath`; isolamento por `user_id` no path |
| **Formula Injection CSV** | `_sanitizar_celula()` em todos os campos textuais; numéricos formatados PT-PT sem prefixo |
| **CSV DoS (linhas/bytes)** | Contagem *inline* durante geração; bytes reais UTF-8; interrupção imediata; temp file eliminado |
| **Temp files residuais** | `try/finally` + `after_request` + `teardown_request` garante limpeza em sucesso, erro e abort |
| **Perfil ICC inválido** | Rejeita imagem; **sem fallback fictício**; não guarda versão com cores potencialmente incorretas |
| **Escrita atómica imagens** | Ficheiros `.tmp` + `os.replace()`; limpeza de parciais em `except` |
| **Isolamento utilizador** | `user_id` em todas as queries; path de upload começa com `<user_id>/`; rotas verificam ownership |

---

## 8. Dependências e Ordem de Execução

```
T1 (serviço histórico global + DTO)
  ↓
T2 (rota + template histórico global) ← pode paralelizar com T3
  ↓
T3 (exportação CSV streaming + validação inline + bytes reais) ← usa serviço de T1
  ↓
T4 (fotografias backend + migração + Docker + deps fixadas) ← independente, pode começar cedo
  ↓
T5 (fotografias frontend) ← depende de T4
  ↓
T6 (atalho "Contei X") ← independente, qualquer momento após Fase 3
```

**Ordem recomendada**: T1 → T2 → T3 → T4 → T5 → T6  
(T4 pode iniciar em paralelo com T1 se houver capacidade)

---

## 9. Testes — Contagem Final

| Tarefa | Testes Novos | Total Acumulado |
|--------|--------------|-----------------|
| Fase 1–3 (existentes) | — | 395 |
| T1 Histórico global | 12 | 407 |
| T2 Template histórico | 10 | 417 |
| T3 Exportação CSV | 14 | 431 |
| T4 Fotografias backend | 26 | 457 |
| T5 Fotografias frontend | 6 | 463 |
| T6 Atalho "Contei X" | 4 | **467** |
| **Total** | **≥ 72** | **≥ 467** |

**Critério**: Suite completa (≥ 467 testes) passa sem regressões.

---

## 10. Riscos Residuais

| Risco | Probabilidade | Impacto | Mitigação |
|-------|---------------|---------|-----------|
| `python-magic` / `libmagic1` falha no contentor | Baixa | Alto | `Dockerfile` instala explicitamente; healthcheck em `create_app()` valida import |
| Memória em CSV grande | Baixa | Médio | Geração *streaming* para temp file binário; limites baixos (5k linhas / 5 MB) |
| Pillow `DecompressionBombWarning/Error` não capturado | Baixa | Médio | `warnings.filterwarnings('error', ...)` + `Image.MAX_IMAGE_PIXELS` antes de `open()` |
| Perfil ICC exótico não suportado por `ImageCms` | Média | Baixo | Rejeita com erro controlado; utilizador converte para sRGB antes de upload |
| Eliminação definitiva bloqueada por FK | Média | Baixo | UI só mostra "Eliminar" se `Movimento.count() == 0`; serviço valida |
| Volume `/opt/pipe/uploads` não existe no host | Média | Médio | Documentar em `DEPLOY.md`; `mkdir -p /opt/pipe/uploads` no provisionamento |
| Migração `foto_path` falha em produção | Baixa | Alto | Testar em staging com cópia da BD real; `upgrade` + `downgrade` validados |
| Escrita atómica falha entre ficheiros (disco cheio, permissões) | Baixa | Médio | Limpeza em `except` remove parciais; transação BD só commit após sucesso de ficheiros |

---

## 11. Checklist de Deploy (Para Referência Futura)

> **Nota**: Não executar até autorização explícita.

1. `mkdir -p /opt/pipe/uploads` no host (permissões `www-data:www-data` ou utilizador da app)
2. `docker-compose build` (novo `Dockerfile` com `libmagic1`, `requirements.txt` fixado)
3. `docker-compose up -d --build pipe pipe-worker`
4. `docker-compose exec pipe flask db upgrade` (aplica migração `foto_path`)
5. Verificar healthcheck: `GET /inventario/health` (inclui validação `python-magic`)
6. Testar upload de fotografia em produção
7. Testar exportação CSV com dados reais (incl. acentos, limites)

---

## 12. Aprovação e Próximos Passos

- [ ] **Aprovação deste plano** (versão final revisada)
- [ ] Criação de branch/worktree `feature/fase-4-historico-fotos-csv`
- [ ] Implementação por tarefas (T1→T6) com commits atómicos por tarefa
- [ ] Execução de testes após cada tarefa + suite completa no fim
- [ ] Relatório final de implementação
- [ ] Atualização `Estado_Atual.md` + `CHANGELOG.md`
- [ ] Commit + push (após aprovação do relatório)
- [ ] Deploy (após aprovação do commit)

---

## 13. Resumo das Alterações nesta Revisão Final

| Ponto | Problema Identificado | Resolução no Plano |
|-------|----------------------|-------------------|
| **1. Validação imagens** | Dimensões/píxeis verificados só após `load()`; `DecompressionBombWarning` ignorado | Verificação **imediatamente após `Image.open()`** (`.size` disponível); `warnings.filterwarnings('error', Image.DecompressionBombWarning)` promove warning a erro |
| **2. Conversão sRGB** | Fallback com bytes fictícios (`b'...perfil sRGB mínimo...'`) | **Removido completamente**. Se `ImageCms.createProfile('sRGB')` falhar → erro interno. Se perfil ICC inválido → rejeita imagem. Tratamento explícito de alfa: preserva RGBA se existente, senão RGB |
| **3. Diretório uploads** | `UPLOAD_FOLDER` em config apontava para `instance/uploads`; Docker volume em `/app/uploads` | `UPLOAD_FOLDER = '/app/uploads'` (produção), override via `PIPE_UPLOAD_FOLDER`; Docker Compose volume `/opt/pipe/uploads:/app/uploads` alinhado |
| **4. CSV bytes reais** | `f.tell()` em modo texto não garante bytes UTF-8 reais | Escrita em **modo binário** (`os.fdopen(fd, 'wb')`); cada linha codificada via `BytesIO` + `csv.writer` → `len(linha_bytes)` exato incluindo BOM, separadores, acentos, `\r\n`; limpeza em `after_request` + `teardown_request` |
| **5. Dependências** | `pip install python-magic Pillow` sem versões no Dockerfile | Versões fixadas em `requirements.txt` (`Pillow==10.4.0`, `python-magic==0.4.27`); Dockerfile usa `pip install -r requirements.txt` |
| **6. Ficheiros órfãos** | Falha a guardar thumb deixava original; falha a meio deixava `.tmp` | **Escrita atómica**: `.tmp` + `os.replace()`; `try/except/finally` limpa **todos** parciais (temp + finais) em qualquer erro |

---

**Fim do Plano Final Revisado — Fase 4**  
*Documento guardado em: `docs/superpowers/plans/2026-12-13-inventario-fase4-plano-final.md`*  
*Versão anterior: `docs/superpowers/plans/PLANO_ETAPA6_INVENTARIO.md` (2026-12-13 01:56)*