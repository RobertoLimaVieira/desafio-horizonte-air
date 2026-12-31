# Evidências em texto — Desafio 1 (Horizonte Tech)

Dados sintéticos. Marcações `[PREENCHER]` indicam evidência que só existe depois de executar o passo na conta AWS.

---

## Parte 0: setup com menor privilégio

### 0.1 Acesso à conta
- Identidade da sessão no console (ID da conta e usuário mascarados): perfil `AlunoAdmin`, conta `ID-CONTA`
- Região usada: `us-east-1` (N. Virginia)

### 0.2 Bucket e prefixos
- Nome do bucket: `desafio-d1-roberto`
- Prefixos (zonas): `raw/` (dado original), `trusted/` (dado validado), `refined/` (dado pronto para consumo)
- Block Public Access: Block all public access: On. As quatro configurações individuais: On.
- Observação: o console do S3 cria um objeto vazio por prefixo (`raw/`, `trusted/`, `refined/`) para que a zona apareça. Esses marcadores não são documentos e devem ser ignorados na reconciliação da Parte 3.

### 0.3 Política IAM mínima da role da Lambda

Role: `desafio-d1-ingestao-role`, criada pelo console. Arquivos: `infra/trust-policy.json` e `infra/lambda-policy.json`.

Política de confiança (quem pode assumir a role): somente o serviço `lambda.amazonaws.com`. Texto copiado da aba Trust relationships:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {
                "Service": "lambda.amazonaws.com"
            },
            "Action": "sts:AssumeRole"
        }
    ]
}
```

Política de permissões (política inline `desafio-ingestao-minima`, texto aplicado; o ID da conta está mascarado):

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "LerArquivoRecebidoEmRaw",
            "Effect": "Allow",
            "Action": "s3:GetObject",
            "Resource": "arn:aws:s3:::desafio-d1-roberto/raw/*"
        },
        {
            "Sid": "GravarRegistroIdempotente",
            "Effect": "Allow",
            "Action": "s3:PutObject",
            "Resource": "arn:aws:s3:::desafio-d1-roberto/refined/registro_ingestao/*"
        },
        {
            "Sid": "CriarLogGroupDaFuncao",
            "Effect": "Allow",
            "Action": "logs:CreateLogGroup",
            "Resource": "arn:aws:logs:us-east-1:ID-CONTA:log-group:/aws/lambda/desafio-ingestao"
        },
        {
            "Sid": "GravarLogsDaFuncao",
            "Effect": "Allow",
            "Action": [
                "logs:CreateLogStream",
                "logs:PutLogEvents"
            ],
            "Resource": "arn:aws:logs:us-east-1:ID-CONTA:log-group:/aws/lambda/desafio-ingestao:*"
        }
    ]
}
```

Políticas gerenciadas anexadas à role (esperado: nenhuma): nenhuma. A role tem somente a política inline `desafio-ingestao-minima`.

### 0.4 Justificativa de cada permissão

| Permissão | Recurso | Por que é necessária | Por que não é mais ampla |
|---|---|---|---|
| `s3:GetObject` | `BUCKET/raw/*` | A Lambda lê o objeto que acabou de chegar em `raw/` (tamanho, data e ETag usados no registro de metadados). | Só o prefixo `raw/`: não lê `trusted/` nem `refined/`, nem outros buckets. |
| `s3:PutObject` | `BUCKET/refined/registro_ingestao/*` | A Lambda grava um objeto de registro por arquivo, com chave determinística, para o reprocessamento sobrescrever em vez de duplicar (idempotência, Parte 1). | Prefixo exclusivo do registro. Gravar em `raw/` é negado de propósito: evitaria loop de eventos (a Lambda se dispararia sozinha). |
| `logs:CreateLogGroup` | log group `/aws/lambda/desafio-ingestao` | Cria o grupo de logs da função na primeira execução, caso não exista. | ARN exato do log group, não `arn:aws:logs:*:*:*`. |
| `logs:CreateLogStream`, `logs:PutLogEvents` | streams do mesmo log group | Grava o log de cada execução no CloudWatch (exigência da Parte 1). | Mesmo log group, sem acesso aos logs de outros componentes. |

Fora da política de propósito: `s3:ListBucket` (a lógica de idempotência usa chave determinística e dispensa a checagem de existência), `s3:DeleteObject`, qualquer ação `*`, Glue, Athena e Bedrock (a transformação e o assistente rodam com a identidade do aluno, não com a role da Lambda).

### 0.5 Teste de acesso negado

Execução: função temporária `desafio-teste-negado` (região `us-east-1`), que usa a mesma role da ingestão, `desafio-d1-ingestao-role` (`src/teste_acesso_negado.py`). A identidade abaixo, devolvida pela própria execução, confirma que a role usada foi a mínima, e não uma role gerada pelo console.

Retorno completo da segunda invocação, feita depois de colocar um objeto em `trusted/_teste_negado.txt` (ID da conta mascarado):

```json
{
  "identidade": "arn:aws:sts::ID-CONTA:assumed-role/desafio-d1-ingestao-role/desafio-teste-negado",
  "testes": [
    {
      "teste": "controle: gravar registro no prefixo permitido",
      "esperado": "PERMITIDO",
      "resultado": "PERMITIDO"
    },
    {
      "teste": "acao fora da politica: DeleteObject em raw/",
      "esperado": "NEGADO",
      "resultado": "NEGADO",
      "codigo": "AccessDenied",
      "mensagem": "User: arn:aws:sts::ID-CONTA:assumed-role/desafio-d1-ingestao-role/desafio-teste-negado is not authorized to perform: s3:DeleteObject on resource: \"arn:aws:s3:::desafio-d1-roberto/raw/_teste_negado.txt\" because no identity-based policy allows the s3:DeleteObject action"
    },
    {
      "teste": "acao fora da politica: PutObject em raw/ (evita loop de eventos)",
      "esperado": "NEGADO",
      "resultado": "NEGADO",
      "codigo": "AccessDenied",
      "mensagem": "User: arn:aws:sts::ID-CONTA:assumed-role/desafio-d1-ingestao-role/desafio-teste-negado is not authorized to perform: s3:PutObject on resource: \"arn:aws:s3:::desafio-d1-roberto/raw/_teste_negado.txt\" because no identity-based policy allows the s3:PutObject action"
    },
    {
      "teste": "recurso fora da politica: GetObject em trusted/",
      "esperado": "NEGADO",
      "resultado": "NEGADO",
      "codigo": "AccessDenied",
      "mensagem": "User: arn:aws:sts::ID-CONTA:assumed-role/desafio-d1-ingestao-role/desafio-teste-negado is not authorized to perform: s3:GetObject on resource: \"arn:aws:s3:::desafio-d1-roberto/trusted/_teste_negado.txt\" because no identity-based policy allows the s3:GetObject action"
    }
  ]
}
```

Resumo:

| Teste | Esperado | Resultado | Código e ação negada |
|---|---|---|---|
| Controle: `PutObject` em `refined/registro_ingestao/` | PERMITIDO | PERMITIDO | não se aplica |
| `DeleteObject` em `raw/` | NEGADO | NEGADO | `AccessDenied`, ação `s3:DeleteObject` |
| `PutObject` em `raw/` | NEGADO | NEGADO | `AccessDenied`, ação `s3:PutObject` |
| `GetObject` em `trusted/` (objeto existente) | NEGADO | NEGADO | `AccessDenied`, ação `s3:GetObject` |

Leitura do quarto teste: na primeira execução, a chave pedida em `trusted/` ainda não existia. Como a role não tem `s3:ListBucket`, o S3 negou a listagem que usa para decidir entre "não existe" e "sem permissão", e a mensagem citou `s3:ListBucket` (`AccessDenied` em `arn:aws:s3:::desafio-d1-roberto`). O acesso foi negado, mas a mensagem não isolava `s3:GetObject`. Depois de criar o objeto `trusted/_teste_negado.txt` e repetir o teste, a mensagem passou a citar `s3:GetObject` nesse objeto, o que comprova que a leitura fora de `raw/` é bloqueada pela política.

Consequência para a Parte 1: sem `s3:ListBucket`, ler um objeto inexistente em `raw/` devolve `AccessDenied`, e não "não encontrado". A função de ingestão só lê objetos que acabaram de chegar pelo evento, então isso não a afeta, mas deve ser lembrado ao depurar.

Objetos criados pelo teste, a remover na Parte 5: `refined/registro_ingestao/_teste_controle.txt` e `trusted/_teste_negado.txt`. Função a remover: `desafio-teste-negado`.

### 0.6 Histórico de ajustes de permissão (insumo da reflexão 3)

| Data | Ajuste | Motivo | Permissão removida ou reduzida |
|---|---|---|---|
| Parte 0 | Nenhum ajuste necessário | A política foi criada já no escopo mínimo | Nenhuma remoção ou redução até aqui |

Registre cada mudança real, inclusive permissões testadas e descartadas. Não crie uma permissão ampla de propósito só para reduzi-la depois.

---

## Parte 1: ingestão por evento

### 1.1 Função Lambda
- Nome: `desafio-ingestao` (igual ao nome usado nos ARNs de log da política)
- Runtime: Python 3.12. Role: `desafio-d1-ingestao-role`. Código: `src/ingestao.py`
- Timeout: 30 segundos. Memória: 128 MB.

### 1.2 Configuração do evento S3
Trigger S3 da função `desafio-ingestao` (aba Configuration, Triggers), copiado em texto. O ID da conta está mascarado.

- Bucket ARN: `arn:aws:s3:::desafio-d1-roberto`
- Event types: `s3:ObjectCreated:*`
- Prefix: `raw/` (sem filtro de sufixo)
- isComplexStatement: No
- Notification name: `869d2c5f-74ff-436e-9d7f-9732407e4c03`
- Service principal: `s3.amazonaws.com`
- Source account: `ID-CONTA`
- Statement ID: `lambda-a59dfbfe-ee57-4b17-893f-2a399f5d5e08`

O Statement ID identifica a política baseada em recurso que o console adicionou à própria função, autorizando o serviço `s3.amazonaws.com` a invocá-la. Essa autorização fica na função, e não na role de execução, então a política da role continuou sem nenhuma permissão nova.

### 1.3 Envio dos 13 arquivos para `raw/`
Arquivos enviados para `raw/` (13): `metadados.csv`, o FAQ e as 11 políticas, incluindo a revogada POL-004.

```
metadados.csv
FAQ-001_perguntas_frequentes.md
POL-001_onboarding.md
POL-002_ferias.md
POL-003_beneficios.md
POL-004_home_office_v1_REVOGADA.md
POL-005_trabalho_hibrido_v2.md
POL-006_reembolso.md
POL-007_avaliacao_desempenho.md
POL-008_desligamento.md
POL-009_seguranca_informacao.md
POL-010_treinamento.md
POL-011_codigo_conduta.md
```

Envio inicial de `metadados.csv`, isolado, como teste da função (registro criado em 26/12/2026, 13:38, UTC-03:00). Envio dos 12 documentos em seguida, em 26/12/2026, por volta de 13:48 (UTC-03:00), conforme o horário das linhas de log.

### 1.4 Trecho do log da execução
Log group: `/aws/lambda/desafio-ingestao`. Consulta no Logs Insights com o filtro `arquivo_recebido`. Três linhas completas, copiadas do resultado:

```
2026-12-26 16:48:11.563  [INFO] 419ed064-26f7-4bff-b76d-fce81683e949
{"evento": "arquivo_recebido", "bucket": "desafio-d1-roberto", "chave": "raw/FAQ-001_perguntas_frequentes.md", "nome": "FAQ-001_perguntas_frequentes.md", "tamanho_bytes": 893, "etag": "45a557936bf519406207b946cc5de729", "ultima_modificacao": "2026-12-26T16:48:10+00:00", "tipo_conteudo": "text/markdown", "evento_em": "2026-12-26T16:48:09.646Z", "registro_chave": "refined/registro_ingestao/FAQ-001_perguntas_frequentes.md.json"}

2026-12-26 16:48:12.194  [INFO] c3ca96a3-0312-4c98-b31e-7aa93fec9b0b
{"evento": "arquivo_recebido", "bucket": "desafio-d1-roberto", "chave": "raw/POL-005_trabalho_hibrido_v2.md", "nome": "POL-005_trabalho_hibrido_v2.md", "tamanho_bytes": 742, "etag": "f547bd5eecc00772f471d58244009f0c", "ultima_modificacao": "2026-12-26T16:48:12+00:00", "tipo_conteudo": "text/markdown", "evento_em": "2026-12-26T16:48:11.316Z", "registro_chave": "refined/registro_ingestao/POL-005_trabalho_hibrido_v2.md.json"}

2026-12-26 16:48:12.206  [INFO] f87efd14-de90-4b16-93d2-b8850b4d34a9
{"evento": "arquivo_recebido", "bucket": "desafio-d1-roberto", "chave": "raw/POL-002_ferias.md", "nome": "POL-002_ferias.md", "tamanho_bytes": 806, "etag": "935e494ab8a0e0d9dd754a420f549b01", "ultima_modificacao": "2026-12-26T16:48:11+00:00", "tipo_conteudo": "text/markdown", "evento_em": "2026-12-26T16:48:10.357Z", "registro_chave": "refined/registro_ingestao/POL-002_ferias.md.json"}
```

Total de linhas `arquivo_recebido` no log group, com período de 7 dias: 13 (as 12 dos documentos e 1 do reenvio de `metadados.csv`, em 28/12). A consulta por linhas `REPORT RequestId` também retornou 13 execuções com log. A métrica Invocations da aba Monitor da função mostra 14 invocações no período. A diferença de uma execução é tratada na seção 1.7.

### 1.5 Registros gerados
Objetos em `refined/registro_ingestao/` (13, um por arquivo enviado):

```
FAQ-001_perguntas_frequentes.md.json
metadados.csv.json
POL-001_onboarding.md.json
POL-002_ferias.md.json
POL-003_beneficios.md.json
POL-004_home_office_v1_REVOGADA.md.json
POL-005_trabalho_hibrido_v2.md.json
POL-006_reembolso.md.json
POL-007_avaliacao_desempenho.md.json
POL-008_desligamento.md.json
POL-009_seguranca_informacao.md.json
POL-010_treinamento.md.json
POL-011_codigo_conduta.md.json
```

Conteúdo de `metadados.csv.json`. O campo `etag` é o ETag do arquivo original em `raw/`, e não o do próprio registro:

```json
{
  "bucket": "desafio-d1-roberto",
  "chave": "raw/metadados.csv",
  "etag": "781eb59c9ab2d8d974ed6f71365f1b84",
  "nome": "metadados.csv",
  "tamanho_bytes": 1402
}
```

### 1.6 Reprocessamento idempotente

Arquivo reenviado: `metadados.csv`, em 28/12/2026, às 15:54 (UTC-03:00).

| Medida | Antes do reenvio | Depois do reenvio |
|---|---|---|
| Objetos em `refined/registro_ingestao/` | 13 | 13 |
| ETag do registro `metadados.csv.json` | `f6173b5efe3f2252b750df012473b285` | `f6173b5efe3f2252b750df012473b285` |
| Última modificação do registro | 26/12/2026, 13:38:40 (UTC-03:00) | 28/12/2026, 15:54:31 (UTC-03:00) |
| Linhas de log de `metadados.csv` | 0 | 1 |
| Invocações da função, métrica Invocations da aba Monitor | 13 (14 do total menos o reenvio) | 14 |

Leitura: a função foi invocada de novo (14 invocações no total), mas o número de registros continuou 13 e o ETag do registro não mudou, porque o conteúdo gravado é idêntico. Só a data de última modificação do registro mudou, o que prova que ele foi regravado e não duplicado. O reprocessamento é idempotente no resultado, enquanto o log, por natureza, é acrescentado a cada execução.

### 1.7 Ajustes de permissão nesta Parte
Anomalia de log observada, com causa ainda não confirmada.

- Fato 1: a aba Monitor mostra 14 invocações da função, uma por upload (1 de `metadados.csv` em 26/12, 12 documentos em 26/12 e 1 reenvio em 28/12).
- Fato 2: só 13 execuções deixaram log (13 linhas `REPORT` e 13 linhas `arquivo_recebido`).
- Fato 3: a execução sem log é a primeira, de `metadados.csv`, em 26/12 às 13:38 (UTC-03:00). O registro dela existe, com última modificação em 26/12 às 13:38:40, e a medição de linhas de log de `metadados.csv` antes do reenvio foi 0.
- Fato 4: o log group `/aws/lambda/desafio-ingestao` consta como criado em 26/12. O horário exato não foi registrado.
- Hipóteses, não confirmadas: a primeira invocação de uma função nova ocorreu antes de o log group existir, ou a entrega dos logs dessa invocação falhou de forma transitória. A segunda hipótese é menos provável, porque um problema de permissão de logs teria se repetido nas execuções seguintes, que registraram log normalmente.
- Impacto: nenhum no resultado da ingestão. O registro foi criado e o reprocessamento posterior provou a idempotência.
- Tratamento: anomalia registrada sem alterar a evidência. Confirmado pelo aluno que, entre 13:38 e 13:48 do dia 26, nenhuma configuração foi alterada (política, nome da função e trigger permaneceram iguais). Isso enfraquece a hipótese de alteração de configuração entre as duas cargas e deixa a causa sem confirmação.


## Parte 2: catálogo e consultas

### 2.1 Regra de divisão em seções
Cada linha que começa com `## ` abre um chunk. O título `# ...` e a linha de metadados que vêm antes da primeira seção ficam fora dos chunks. A regra foi conferida em 3 documentos: FAQ-001 com 6 seções, POL-002 com 4 e POL-003 com 4. O enunciado indica 46 seções no total para os 12 documentos. A saída do script confirmou a regra: as contagens por documento somam 46 (seção 2.2).

### 2.2 Execução do script `src/transformar_trusted.py`
```
documentos: 12 linhas
secoes por documento:
  POL-001: 3
  POL-002: 4
  POL-003: 4
  POL-004: 3
  POL-005: 3
  POL-006: 4
  POL-007: 4
  POL-008: 4
  POL-009: 4
  POL-010: 3
  POL-011: 4
  FAQ-001: 6
chunks: 46 linhas (esperado pelo enunciado: 46)
chunks por status: {'vigente': 43, 'revogada': 3}
```

Não houve linhas `AVISO` na saída, ou seja, nenhum arquivo de `raw/` sem linha em `metadados.csv` e nenhum documento sem arquivo. A soma das contagens por documento é 46. O documento revogado (POL-004) contribui com 3 chunks, os demais 11 documentos com 43.

### 2.3 Arquivos gravados em `trusted/`
Esperado: `trusted/documentos/documentos.parquet`, `trusted/chunks/status=vigente/chunks.parquet` e `trusted/chunks/status=revogada/chunks.parquet`.

```
trusted/documentos/documentos.parquet          5,2 KB
trusted/chunks/status=revogada/chunks.parquet  2,9 KB
trusted/chunks/status=vigente/chunks.parquet   7,2 KB
```

### 2.4 Tabelas e esquema no Glue Data Catalog
Banco: `horizonte_d1`. Tabelas criadas com `CREATE EXTERNAL TABLE` (`sql/01_ddl.sql`). O crawler do Glue não foi executado (0 execuções), por decisão de custo (D2.1).

- `documentos` (sem partição): doc_id, titulo, area_responsavel, vigencia_inicio (date), versao, status, arquivo (as 7 colunas de `metadados.csv`)
- `chunks` (particionada por `status`): doc_id, secao, texto e a coluna de partição status

`SHOW PARTITIONS horizonte_d1.chunks`:

```
status=vigente
status=revogada
```

`DESCRIBE horizonte_d1.documentos`:

```
doc_id              string
titulo              string
area_responsavel    string
vigencia_inicio     date
versao              string
status              string
arquivo             string
```

`DESCRIBE horizonte_d1.chunks`:

```
doc_id              string
secao               string
texto               string
status              string

# Partition Information
# col_name            data_type           comment
status              string
```

Glue Data Catalog, tabela `chunks`: Location `s3://desafio-d1-roberto/trusted/chunks`. Colunas: `doc_id` (string), `secao` (string), `texto` (string) e `status` (string, marcada como chave de partição, "Partition (0)").

### 2.5 Consultas no Athena

C1, documentos por status e área (`sql/02_consultas.sql`):

```sql
SELECT status, area_responsavel, count(*) AS qtd_documentos
FROM horizonte_d1.documentos
GROUP BY status, area_responsavel
ORDER BY status, area_responsavel;
```
Resultado devolvido pelo Athena:

| # | status | area_responsavel | qtd_documentos |
|---|---|---|---|
| 1 | revogada | Pessoas e Cultura | 1 |
| 2 | vigente | Compliance | 1 |
| 3 | vigente | Financeiro | 1 |
| 4 | vigente | Pessoas e Cultura | 8 |
| 5 | vigente | Segurança da Informação | 1 |

A soma é 12 documentos: 11 vigentes e 1 revogado.

C2, junta `chunks` e `documentos`, seções por documento:

```sql
SELECT d.doc_id, d.titulo, d.status, count(*) AS qtd_secoes
FROM horizonte_d1.chunks c
JOIN horizonte_d1.documentos d ON c.doc_id = d.doc_id
GROUP BY d.doc_id, d.titulo, d.status
ORDER BY d.doc_id;
```
Resultado devolvido pelo Athena:

| # | doc_id | titulo | status | qtd_secoes |
|---|---|---|---|---|
| 1 | FAQ-001 | Perguntas Frequentes de Novos Colaboradores | vigente | 6 |
| 2 | POL-001 | Política de Onboarding | vigente | 3 |
| 3 | POL-002 | Política de Férias | vigente | 4 |
| 4 | POL-003 | Política de Benefícios | vigente | 4 |
| 5 | POL-004 | Política de Home Office (versão 1) | revogada | 3 |
| 6 | POL-005 | Política de Trabalho Híbrido (versão 2) | vigente | 3 |
| 7 | POL-006 | Política de Reembolso de Despesas | vigente | 4 |
| 8 | POL-007 | Política de Avaliação de Desempenho | vigente | 4 |
| 9 | POL-008 | Política de Desligamento | vigente | 4 |
| 10 | POL-009 | Política de Segurança da Informação | vigente | 4 |
| 11 | POL-010 | Política de Treinamento e Desenvolvimento | vigente | 3 |
| 12 | POL-011 | Código de Conduta e Canal de Denúncias | vigente | 4 |

A soma de `qtd_secoes` é 46. A junção funcionou: os 12 `doc_id` de `chunks` encontraram o documento correspondente.

C3, seções vigentes que tratam de trabalho remoto:

```sql
SELECT doc_id, secao
FROM horizonte_d1.chunks
WHERE status = 'vigente'
  AND lower(texto) LIKE '%remot%'
ORDER BY doc_id, secao;
```
Resultado devolvido pelo Athena:

| # | doc_id | secao |
|---|---|---|
| 1 | FAQ-001 | Posso trabalhar remoto todos os dias? |
| 2 | POL-003 | Auxílio para trabalho remoto |
| 3 | POL-005 | Auxílio para trabalho remoto |
| 4 | POL-005 | Regra de trabalho remoto |

### 2.6 Particionamento e dados varridos

A mesma consulta, com e sem o filtro de partição (`sql/03_particao.sql`):

| Execução | Filtro de partição | Dados varridos | Linhas retornadas |
|---|---|---|---|
| A | `status = 'vigente'` | 4,91 KB | 4 |
| B | nenhum | 5,71 KB | 6 |

Proporção entre A e B: com o filtro, a consulta varreu cerca de 86% dos dados da consulta sem filtro (4,91 KB contra 5,71 KB), ou seja, 0,80 KB a menos, cerca de 14%.

Justificativa da coluna de partição: o padrão de consulta dominante do assistente é "usar somente documentos vigentes". A regra de vigência mantém o documento revogado POL-004 fora do ranqueamento, então praticamente toda consulta sobre `chunks` filtra por `status`. Com a partição, o Athena lê só o caminho `status=vigente/` e pula `status=revogada/`. A coluna tem poucos valores distintos (`vigente` e `revogada`), o que evita criar partições demais e arquivos minúsculos.

Leitura da medição: a partição `status=revogada` tem 3 dos 46 chunks (cerca de 6,5% das linhas), mas representou cerca de 14% dos bytes varridos. Os tamanhos dos arquivos apoiam a explicação provável, que continua sem verificação direta: os 3 chunks revogados ocupam 2,9 KB, cerca de 29% dos 10,1 KB de arquivos de `chunks`, bem acima dos 6,5% das linhas. Isso é coerente com o custo fixo de cada arquivo Parquet (rodapé com metadados), que pesa mais em um arquivo muito pequeno. A consulta B devolveu 2 linhas a mais que a A (6 contra 4). Como só a POL-004 é revogada, essas 2 linhas são seções dela, o que mostra, além da economia, que o filtro de partição também protege a regra de vigência. Limites, ditos com honestidade: o corpus tem 1 documento revogado em 12, então a diferença absoluta é de menos de 1 KB. O Athena também cobra um mínimo por consulta (10 MB, conforme a página de preços do Athena), então as duas execuções têm o mesmo custo. O que a medição mostra é a proporção, e o ganho cresceria com o volume de documentos revogados e de versões antigas.

### 2.7 Custo da Parte 2
Execuções do crawler: 0. Consultas com dados executadas: 5 (C1, C2, C3, A e B), cada uma com cobrança mínima de 10 MB. Estimativa: 50 MB a US$ 5 por TB, cerca de US$ 0,00025. Os comandos de DDL, `SHOW` e `DESCRIBE` não estão contabilizados aqui. O valor definitivo entra na estimativa da Parte 5.


## Parte 3: qualidade e reconciliação

Verificações feitas no Athena sobre as tabelas da zona trusted (`sql/04_qualidade.sql`).

### 3.1 Verificações de qualidade

V1, contagem de registros. Esperado: `documentos` 12, `chunks` 46 (43 vigente e 3 revogada).
Resultado:

| tabela | registros |
|---|---|
| documentos | 12 |
| chunks | 46 |

| status | registros |
|---|---|
| revogada | 3 |
| vigente | 43 |

Aprovada: 12 documentos e 46 chunks, como esperado, com 43 chunks vigentes e 3 revogados.

V2, valores nulos ou vazios, em todas as colunas das duas tabelas. Esperado: zero em cada coluna.
Resultado, `documentos` (contagem de nulos ou vazios por coluna):

| doc_id | titulo | area_responsavel | vigencia_inicio | versao | status | arquivo |
|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Resultado, `chunks`:

| doc_id | secao | texto | status |
|---|---|---|---|
| 0 | 0 | 0 | 0 |

Aprovada: nenhum valor nulo nem vazio nas 11 colunas verificadas.

V3, duplicidade. Chaves: `doc_id` em `documentos` e `doc_id` mais `secao` em `chunks`. Também chunks sem documento correspondente e chunks com status diferente do status do documento. Esperado: nenhuma linha em cada consulta.
Resultado das quatro consultas (cada uma devolveu apenas o cabeçalho, sem nenhuma linha):

```
doc_id | ocorrencias                                    (duplicidade em documentos)
doc_id | secao | ocorrencias                            (duplicidade em chunks)
doc_id | chunks_orfaos                                  (chunks sem documento)
doc_id | status_chunk | status_documento | chunks       (status divergente)
```

Aprovada: nenhuma duplicidade, nenhum chunk órfão e nenhuma divergência de status.

V4, schema. Esperado: as 7 colunas de `documentos` e as 4 de `chunks` (com `status` como partição), com os tipos do DDL.
Resultado:

| table_name | column_name | ordinal_position | data_type |
|---|---|---|---|
| chunks | doc_id | 1 | varchar |
| chunks | secao | 2 | varchar |
| chunks | texto | 3 | varchar |
| chunks | status | 4 | varchar |
| documentos | doc_id | 1 | varchar |
| documentos | titulo | 2 | varchar |
| documentos | area_responsavel | 3 | varchar |
| documentos | vigencia_inicio | 4 | date |
| documentos | versao | 5 | varchar |
| documentos | status | 6 | varchar |
| documentos | arquivo | 7 | varchar |

Aprovada: 7 colunas em `documentos` e 4 em `chunks`, com `status` como quarta coluna (a partição). Os tipos `varchar` são a forma como o `information_schema` do Athena mostra as colunas declaradas como `string` no DDL, confirmadas pelo `DESCRIBE` da seção 2.4. `vigencia_inicio` é `date`, como definido.

### 3.2 Reconciliação raw × trusted

A contagem de seções na origem foi feita de forma independente do script de transformação, com `grep -c '^## '` sobre cópias dos arquivos de `raw/`. Assim, o script não valida a si mesmo.

Cópia de `raw/` no CloudShell (`aws s3 cp ... --recursive`). Arquivos copiados (`ls | wc -l`): 13. Contagem de linhas `## ` por arquivo (`grep -c '^## '`):

```
FAQ-001_perguntas_frequentes.md: 6
POL-001_onboarding.md: 3
POL-002_ferias.md: 4
POL-003_beneficios.md: 4
POL-004_home_office_v1_REVOGADA.md: 3
POL-005_trabalho_hibrido_v2.md: 3
POL-006_reembolso.md: 4
POL-007_avaliacao_desempenho.md: 4
POL-008_desligamento.md: 4
POL-009_seguranca_informacao.md: 4
POL-010_treinamento.md: 3
POL-011_codigo_conduta.md: 4
```

Soma da origem: 46 seções em 12 documentos.

| Medida | raw | trusted | Diferença | Explicação |
|---|---|---|---|---|
| Arquivos de dados | 13 (12 documentos `.md` e `metadados.csv`) | 12 linhas em `documentos` | 1 | O `metadados.csv` é a fonte da tabela `documentos`, não um documento. Os marcadores de pasta (`raw/`, `trusted/`, `refined/`) são objetos vazios e não são contados. |
| Documentos | 12 arquivos `.md` | 12 linhas em `documentos` | 0 | Um arquivo por linha de `metadados.csv`. |
| Seções | 46 (soma do `grep`) | 46 linhas em `chunks` | 0 | Cada linha `## ` virou um chunk. O cabeçalho do arquivo (título `#` e linha de metadados) fica fora dos chunks por regra. |
| Documentos vigentes | 11 (`metadados.csv`) | 11 em `documentos` | 0 | Conferido na consulta C1. |
| Documentos revogados | 1 (POL-004) | 1 em `documentos` | 0 | O valor de status é `revogada`. |
| Seções de documentos vigentes | 43 (46 menos as 3 da POL-004) | 43 em `chunks` | 0 | Partição `status=vigente`. |
| Seções de documentos revogados | 3 (POL-004) | 3 em `chunks` | 0 | Partição `status=revogada`. |

Reconciliação por documento. As seções do trusted vêm da consulta C2:

| doc_id | Status | Seções no raw | Chunks no trusted | Diferença | Explicação |
|---|---|---|---|---|---|
| FAQ-001 | vigente | 6 | 6 | 0 | Sem diferença |
| POL-001 | vigente | 3 | 3 | 0 | Sem diferença |
| POL-002 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-003 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-004 | revogada | 3 | 3 | 0 | Sem diferença |
| POL-005 | vigente | 3 | 3 | 0 | Sem diferença |
| POL-006 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-007 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-008 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-009 | vigente | 4 | 4 | 0 | Sem diferença |
| POL-010 | vigente | 3 | 3 | 0 | Sem diferença |
| POL-011 | vigente | 4 | 4 | 0 | Sem diferença |
| Total | | 46 | 46 | 0 | |

A única diferença de contagem entre as zonas é a de arquivos de dados (13 contra 12), explicada pelo `metadados.csv`. Todas as demais contagens coincidem.

### 3.3 Falhas encontradas e tratamento
Nenhuma das quatro verificações falhou nos dados reais, nem as duas verificações extras de integridade. A reconciliação não apresentou diferença de contagem sem explicação.

Teste induzido de falha de qualidade. Isto não foi uma falha real nos dados: foi criado de propósito para demonstrar que as verificações detectam o problema e que o tratamento o corrige (`sql/05_teste_induzido.sql`). Nada foi gravado: as duas falhas foram injetadas dentro da própria consulta, em uma CTE sobre `chunks`, sem alterar tabela nem arquivo no S3. As falhas injetadas foram uma duplicata da seção `Venda de dias` da POL-002 e uma seção sem texto.

| Passo | Verificação | Resultado esperado | Resultado obtido |
|---|---|---|---|
| T1 | Contagem de registros | 48 (46 reais mais 2 injetados) | 48 |
| T2 | Nulos ou vazios em `texto` | 1 | 1 |
| T3 | Duplicidade por `doc_id` e `secao` | POL-002, `Venda de dias`, 2 ocorrências | POL-002, `Venda de dias`, 2 |
| T4 | Contagem após o tratamento | 46 | 46 |

Detecção: a contagem (T1) já denuncia o problema, porque 48 difere dos 46 da origem. T2 e T3 localizam as causas: 1 valor nulo e 1 duplicata.

Tratamento aplicado em T4: remover as linhas com `texto` nulo ou vazio e deduplicar por `doc_id` e `secao`, mantendo uma linha por chave com `row_number()`. Após o tratamento, a contagem voltou a 46, igual à origem.


## Parte 4: assistente no Bedrock

Código: `src/assistente.py`, derivado do assistente do Desafio Bootcamp (`assistente_rag.ipynb`).

### 4.1 Modelo do Bedrock usado
Modelo: `minimax.minimax-m2.5` (MiniMax M2.5), região `us-east-1`. Confirmado como liberado na conta pelo comando `testar`, que devolveu os tokens e a latência sem erro de acesso.

Observação sobre o teste: a primeira chamada de `testar`, com limite de 20 tokens de saída, devolveu texto vazio (47 tokens de entrada, 20 de saída, 0,51 s). O M2.5 é um modelo com raciocínio, e os tokens de raciocínio contam no limite de saída, então os 20 tokens foram consumidos antes de qualquer texto aparecer. A mesma pergunta feita ao assistente com limite maior respondeu normalmente. Por isso o limite de saída da geração passou para 1000 tokens, e a tabela comparativa ganhou a coluna "Alerta do modelo" (resposta vazia ou cortada por limite).

Preços do modelo: US$ 0,30 por 1 milhão de tokens de entrada e US$ 1,20 por 1 milhão de tokens de saída, região US East (N. Virginia), conforme a página de preços do Amazon Bedrock, consultada em 28/12/2026.

Parâmetros da chamada: API Converse, `temperature` 0 e `maxTokens` 1000. O prompt de sistema manda responder somente com o trecho recuperado, sem acrescentar números, prazos ou condições, e dizer a mensagem padrão se o trecho não bastar.

### 4.2 Leitura do corpus pelo bucket
O assistente lê `raw/metadados.csv` e os 12 documentos `raw/*.md` do S3, e não do computador. Conferência com os valores do notebook do Bootcamp (a mesma regra de chunking e o mesmo TF-IDF devem dar os mesmos scores):

| Pergunta | Score no notebook | Score lido do bucket |
|---|---|---|
| P02 | 0.53 | 0.53 |
| P04 | 0.308 | 0.308 |
| P10 | 0.266 | 0.266 |

Saída do assistente ao carregar: `Corpus lido do S3: 12 documentos, 46 chunks.`

### 4.3 Funções preservadas
A função `buscar()` é idêntica, caractere por caractere, à do notebook do Bootcamp (comparação feita por programa sobre o código-fonte). Continua valendo a regra de vigência: só chunks com `status == "vigente"` entram no ranqueamento, então a POL-004 revogada fica de fora. O threshold continua em 0.28. Abaixo dele o modelo não é chamado e o STATUS é `nao_encontrado`. O modelo de saída continua com os cinco campos, PERGUNTA, RESPOSTA, FONTE, SCORE e STATUS, em texto puro. Só o campo RESPOSTA muda na versão gerada; FONTE e SCORE continuam vindo de `buscar()`.

### 4.4 Saída das 10 perguntas nas duas versões
Saída gerada por `assistente.py avaliar`, com o modelo `minimax.minimax-m2.5`, threshold 0.28 e limite de saída de 1000 tokens. Os textos abaixo são a saída original, sem edição.

#### P01

Versão extrativa:

```
PERGUNTA: Com quantos dias de antecedência devo solicitar minhas férias?
RESPOSTA: A solicitação é feita no portal de Pessoas e Cultura com antecedência mínima de 30 dias em relação ao início das férias. O gestor direto aprova ou recusa em até 5 dias úteis.
FONTE: POL-002 | Política de Férias | Seção: Como solicitar
SCORE: 0.41
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Com quantos dias de antecedência devo solicitar minhas férias?
RESPOSTA: Com antecedência mínima de 30 dias em relação ao início das férias.
FONTE: POL-002 | Política de Férias | Seção: Como solicitar
SCORE: 0.41
STATUS: encontrado
```

#### P02

Versão extrativa:

```
PERGUNTA: Quantos dias por semana posso trabalhar de forma remota?
RESPOSTA: O colaborador pode trabalhar de forma remota em até 3 dias por semana. Os dias presenciais obrigatórios são terça-feira e quinta-feira.
FONTE: POL-005 | Política de Trabalho Híbrido (versão 2) | Seção: Regra de trabalho remoto
SCORE: 0.53
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Quantos dias por semana posso trabalhar de forma remota?
RESPOSTA: Você pode trabalhar de forma remota em até 3 dias por semana.
FONTE: POL-005 | Política de Trabalho Híbrido (versão 2) | Seção: Regra de trabalho remoto
SCORE: 0.53
STATUS: encontrado
```

#### P03

Versão extrativa:

```
PERGUNTA: Qual é o valor do vale-refeição por dia?
RESPOSTA: O valor do vale-refeição é de 40 reais por dia útil trabalhado. O crédito é feito no primeiro dia útil de cada mês.
FONTE: POL-003 | Política de Benefícios | Seção: Vale-refeição
SCORE: 0.56
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Qual é o valor do vale-refeição por dia?
RESPOSTA: O valor do vale-refeição é de 40 reais por dia útil trabalhado.
FONTE: POL-003 | Política de Benefícios | Seção: Vale-refeição
SCORE: 0.56
STATUS: encontrado
```

#### P04

Versão extrativa:

```
PERGUNTA: Qual é o prazo para enviar uma nota fiscal de reembolso?
RESPOSTA: A nota fiscal deve ser enviada no portal Financeiro em até 15 dias corridos após a data da despesa. Notas enviadas fora do prazo não são reembolsadas.
FONTE: POL-006 | Política de Reembolso de Despesas | Seção: Prazo para envio
SCORE: 0.31
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Qual é o prazo para enviar uma nota fiscal de reembolso?
RESPOSTA: O prazo para enviar a nota fiscal é de até 15 dias corridos após a data da despesa, pelo portal Financeiro.
FONTE: POL-006 | Política de Reembolso de Despesas | Seção: Prazo para envio
SCORE: 0.31
STATUS: encontrado
```

#### P05

Versão extrativa:

```
PERGUNTA: Qual é o tamanho mínimo da senha corporativa?
RESPOSTA: As senhas devem ter no mínimo 12 caracteres, com letras, números e símbolos. A troca de senha é obrigatória a cada 180 dias.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Senhas
SCORE: 0.33
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Qual é o tamanho mínimo da senha corporativa?
RESPOSTA: O tamanho mínimo da senha corporativa é de 12 caracteres, conforme estabelecido na política de segurança da informação.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Senhas
SCORE: 0.33
STATUS: encontrado
```

#### P06

Versão extrativa:

```
PERGUNTA: Em quais meses acontece a avaliação de desempenho?
RESPOSTA: A avaliação de desempenho ocorre duas vezes por ano, nos meses de junho e dezembro.
FONTE: POL-007 | Política de Avaliação de Desempenho | Seção: Ciclo
SCORE: 0.50
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Em quais meses acontece a avaliação de desempenho?
RESPOSTA: A avaliação de desempenho ocorre duas vezes por ano, nos meses de junho e dezembro.
FONTE: POL-007 | Política de Avaliação de Desempenho | Seção: Ciclo
SCORE: 0.50
STATUS: encontrado
```

#### P07

Versão extrativa:

```
PERGUNTA: Em quantos dias devo devolver o notebook após o desligamento?
RESPOSTA: O colaborador deve devolver notebook, monitor, cadeira e crachá em até 5 dias úteis após o último dia de trabalho. A devolução é agendada com o time de TI.
FONTE: POL-008 | Política de Desligamento | Seção: Devolução de equipamentos
SCORE: 0.39
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Em quantos dias devo devolver o notebook após o desligamento?
RESPOSTA: O notebook deve ser devolvido em até 5 dias úteis após o último dia de trabalho.
FONTE: POL-008 | Política de Desligamento | Seção: Devolução de equipamentos
SCORE: 0.39
STATUS: encontrado
```

#### P08

Versão extrativa:

```
PERGUNTA: Posso colocar dados de clientes em uma ferramenta de inteligência artificial externa?
RESPOSTA: É proibido inserir dados de clientes, dados pessoais ou código-fonte proprietário em ferramentas de inteligência artificial externas sem aprovação prévia da área de Segurança da Informação. O pedido de aprovação é feito por chamado no portal de TI.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Uso de ferramentas de inteligência artificial externas
SCORE: 0.47
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Posso colocar dados de clientes em uma ferramenta de inteligência artificial externa?
RESPOSTA: Não, é proibido inserir dados de clientes em ferramentas de inteligência artificial externas sem aprovação prévia da área de Segurança da Informação, que deve ser solicitada por chamado no portal de TI.
FONTE: POL-009 | Política de Segurança da Informação | Seção: Uso de ferramentas de inteligência artificial externas
SCORE: 0.47
STATUS: encontrado
```

#### P09

Versão extrativa:

```
PERGUNTA: Qual é o orçamento anual de treinamento por colaborador?
RESPOSTA: Cada colaborador tem um orçamento anual de 2000 reais para treinamentos. O saldo não utilizado não é transferido para o ano seguinte.
FONTE: POL-010 | Política de Treinamento e Desenvolvimento | Seção: Orçamento
SCORE: 0.32
STATUS: encontrado
```

Versão gerada:

```
PERGUNTA: Qual é o orçamento anual de treinamento por colaborador?
RESPOSTA: Cada colaborador tem um orçamento anual de 2000 reais para treinamentos.
FONTE: POL-010 | Política de Treinamento e Desenvolvimento | Seção: Orçamento
SCORE: 0.32
STATUS: encontrado
```

#### P10

Versão extrativa:

```
PERGUNTA: Qual é a política de estacionamento da empresa?
RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.
FONTE: nenhuma
SCORE: 0.27
STATUS: nao_encontrado
```

Versão gerada:

```
PERGUNTA: Qual é a política de estacionamento da empresa?
RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.
FONTE: nenhuma
SCORE: 0.27
STATUS: nao_encontrado
```

### 4.5 Tabela comparativa
| Pergunta | Doc esperado | Doc retornado | Score | STATUS extrativa | STATUS gerada | Números fora do trecho | Fatos esperados na resposta | Alerta do modelo | Tokens entrada/saída | Custo (US$) | Latência extrativa (ms) | Latência gerada (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P01 | POL-002 | POL-002 | 0.411 | encontrado | encontrado | nenhum | sim | nenhum | 200/111 | 0.000193 | 3.4 | 1.87 |
| P02 | POL-005 | POL-005 | 0.528 | encontrado | encontrado | nenhum | sim | nenhum | 197/106 | 0.000186 | 2.7 | 1.84 |
| P03 | POL-003 | POL-003 | 0.559 | encontrado | encontrado | nenhum | sim | nenhum | 191/108 | 0.000187 | 2.7 | 1.79 |
| P04 | POL-006 | POL-006 | 0.308 | encontrado | encontrado | nenhum | sim | nenhum | 199/114 | 0.000196 | 2.6 | 1.82 |
| P05 | POL-009 | POL-009 | 0.331 | encontrado | encontrado | nenhum | sim | nenhum | 187/118 | 0.000198 | 2.9 | 1.62 |
| P06 | POL-007 | POL-007 | 0.496 | encontrado | encontrado | nenhum | n.a. | nenhum | 177/111 | 0.000186 | 2.6 | 1.85 |
| P07 | POL-008 | POL-008 | 0.388 | encontrado | encontrado | nenhum | sim | nenhum | 202/113 | 0.000196 | 3.8 | 1.69 |
| P08 | POL-009 | POL-009 | 0.469 | encontrado | encontrado | nenhum | n.a. | nenhum | 211/178 | 0.000277 | 2.6 | 2.66 |
| P09 | POL-010 | POL-010 | 0.323 | encontrado | encontrado | nenhum | sim | nenhum | 187/104 | 0.000181 | 2.7 | 1.48 |
| P10 | nao_encontrado | POL-003 | 0.266 | nao_encontrado | nao_encontrado | nenhum | n.a. | modelo não chamado | 0/0 | 0.000000 | 2.7 | 0.00 |

Chamadas ao modelo: 9 de 10 perguntas (as demais ficaram abaixo do threshold).
Tokens de entrada (total): 1751. Tokens de saída (total): 1063.
Custo total (US$): 0.001801.
Latência média extrativa: 2.9 ms.
Latência média gerada, só nas perguntas com chamada ao modelo: 1.85 s.

### 4.6 Fidelidade ao documento
Critério: cada resposta gerada foi comparada com o trecho da fonte. "Fiel" quer dizer que tudo o que a resposta afirma está no trecho. "Fiel, com ressalva" quer dizer que nada contradiz o trecho, mas há um acréscimo que o trecho não traz literalmente, como uma interpretação ou uma atribuição. "Parcial" quer dizer que omite um fato central ou acrescenta detalhe que o trecho não sustenta. "Infiel" quer dizer que contradiz o trecho. A coluna "Números fora do trecho" é uma checagem automática de apoio.

| Pergunta | Veredito | Justificativa |
|---|---|---|
| P01 | Fiel | Dá os 30 dias de antecedência. Omite o portal e o prazo de 5 dias úteis do gestor. |
| P02 | Fiel | Dá "até 3 dias por semana". Omite os dias presenciais, que a pergunta não pedia. A POL-004 revogada não aparece. |
| P03 | Fiel | Dá os 40 reais por dia útil. Omite o dia do crédito. |
| P04 | Fiel | Dá os 15 dias corridos e o portal Financeiro. Omite que nota fora do prazo não é reembolsada. |
| P05 | Fiel, com ressalva | Dá os 12 caracteres. Acrescenta "conforme estabelecido na política de segurança da informação", que não está no texto do trecho, embora coincida com o título da fonte informada ao modelo. Omite a exigência de letras, números e símbolos e a troca a cada 180 dias. |
| P06 | Fiel | Praticamente idêntica ao trecho. |
| P07 | Fiel | Dá os 5 dias úteis após o último dia de trabalho. Omite os demais equipamentos e o agendamento com a TI. |
| P08 | Fiel, com ressalva | Começa com "Não", interpretação do modelo, já que o trecho diz "proibido sem aprovação prévia". A frase seguinte traz a condição e a solicitação por chamado, e a resposta bate com o gabarito. |
| P09 | Fiel | Dá os 2000 reais por ano. Omite que o saldo não é transferido. |
| P10 | Não aplicável | Nenhuma resposta foi gerada: o modelo não foi chamado. |

Resumo: nenhuma resposta gerada contradisse o trecho, inventou número, prazo ou condição, e a checagem automática de números deu "nenhum" em todas as 9 respostas. A coluna "Alerta do modelo" ficou em "nenhum" nas 9 chamadas, sem resposta vazia nem cortada por limite. As diferenças em relação à versão extrativa são de completude: a gerada responde direto e é mais curta, e a extrativa traz o contexto completo da seção.

Repetibilidade: uma execução anterior da mesma avaliação, feita com o limite de saída de 300 tokens, devolveu textos um pouco diferentes para a P01 e a P05, com `temperature` 0. Em um modelo com raciocínio, `temperature` 0 não garante respostas idênticas entre execuções.

### 4.7 Pergunta P10 (sem resposta no corpus)
```
PERGUNTA: Qual é a política de estacionamento da empresa?
RESPOSTA: Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura.
FONTE: nenhuma
SCORE: 0.27
STATUS: nao_encontrado
```

Na versão gerada, a P10 continua com `STATUS nao_encontrado` e FONTE `nenhuma`. O score foi 0.266, abaixo do threshold de 0.28, então o modelo não foi chamado: tokens 0/0, custo 0 e alerta "modelo não chamado" na tabela comparativa.

### 4.8 Custo e latência
- Chamadas ao modelo: 9 de 10 perguntas.
- Tokens: 1751 de entrada e 1063 de saída, no total. Média por chamada: cerca de 195 de entrada e 118 de saída.
- Custo total: US$ 0,001801, cerca de US$ 0,0002 por chamada, com US$ 0,30 por milhão de tokens de entrada e US$ 1,20 por milhão de tokens de saída. A versão extrativa não tem custo de modelo.
- Latência: a versão extrativa levou em média 2,9 ms por pergunta. A gerada levou em média 1,85 s nas 9 chamadas, entre 1,48 s (P09) e 2,66 s (P08), ou seja, cerca de 600 vezes mais.
- Os tokens de saída (104 a 178 por chamada) são bem maiores que o texto visível de cada resposta, o que é coerente com o raciocínio do modelo consumindo tokens. Isso é uma inferência, e o número de tokens de raciocínio não foi medido separadamente.


## Parte 5: custo e operação

### 5.1 Estimativa de custo mensal

Ferramenta: AWS Pricing Calculator, estimativa criada em 30/12/2026, região US East (N. Virginia). Valores dos serviços incluídos no calculador, em dólares, copiados do arquivo exportado da estimativa:

| Serviço | Mensal | 12 meses |
|---|---|---|
| S3 Standard | 0,00 | 0,00 |
| Data Transfer | 0,00 | 0,00 |
| AWS Lambda | 0,00 | 0,00 |
| Amazon CloudWatch | 0,00 | 0,01 |
| Amazon Athena | 0,00 | 0,00 |
| AWS Glue Data Catalog | 0,00 | 0,00 |
| Total dos serviços acima | 0,00 | 0,01 |

Valores menores que um centavo aparecem como 0,00 no calculador.

Amazon Bedrock: a linha do modelo `minimax.minimax-m2.5` foi calculada manualmente, com os preços do modelo e os tokens medidos na Parte 4, porque o modelo não estava disponível no calculador. Confirmado pelo aluno: o MiniMax M2.5 não apareceu entre os modelos listados no calculador. O arquivo exportado da estimativa contém uma linha de Bedrock com outro modelo (DeepSeek) e premissas de teste (1 requisição por minuto, 1 token de entrada e 1 de saída), no valor de US$ 0,10 por mês. Ela não representava este projeto e foi removida da estimativa no calculador em 30/12/2026. O total do calculador, sem essa linha, cobre apenas S3, Lambda, CloudWatch, Athena e Glue, e o Bedrock entra pelo cálculo manual.

Total mensal estimado: cerca de US$ 0,20, sendo US$ 0,00 do calculador e US$ 0,20 do Bedrock, calculado à mão.

Premissas de uso adotadas:

| Componente | Premissa |
|---|---|
| Assistente (Bedrock, `minimax.minimax-m2.5`, `us-east-1`) | 1.000 perguntas por mês que chegam ao modelo (uma chamada por pergunta, sem contar as barradas pelo threshold, que não têm custo). Média medida por chamada: 195 tokens de entrada e 118 de saída. Preços: US$ 0,30 e US$ 1,20 por milhão de tokens. |
| Lambda `desafio-ingestao` | 13 invocações por mês (uma carga completa do corpus), 128 MB de memória. Duração medida nas linhas `REPORT` do log: 191,7 ms em média, com máximo faturado de 943 ms, e memória máxima usada de cerca de 93 MB, dentro dos 128 MB configurados. |
| S3 | Menos de 1 MB armazenado (13 documentos, 3 arquivos Parquet e 13 registros de ingestão). Algumas centenas de requisições por mês. |
| Athena | 50 consultas por mês, cada uma cobrada pelo mínimo de 10 MB, ou seja, 0,5 GB varridos. |
| Glue Data Catalog | 1 banco e 2 tabelas. Nenhuma execução de crawler (0 por mês). |
| CloudWatch Logs | Menos de 1 MB de logs ingeridos por mês, de uma Lambda com 13 invocações. |

Cálculo manual. A linha do Bedrock da estimativa vem deste cálculo, e os demais valores conferem com o calculador:

| Serviço | Conta | Valor mensal (US$) |
|---|---|---|
| Bedrock | 195.000 tokens de entrada x 0,30 / 1.000.000, mais 118.000 tokens de saída x 1,20 / 1.000.000 | 0,20 |
| Athena | 0,5 GB = 0,0005 TB x 5 | 0,0025 |
| Lambda, S3, CloudWatch Logs e Glue | Volumes mínimos | desprezível, próximo de zero |
| Total | | cerca de 0,20 |

Leitura: a estimativa é dominada pelo Bedrock, que responde por quase todo o valor. Os demais serviços, nos volumes deste desafio, ficam próximos de zero. O custo é conhecido e fica muito abaixo do limite de US$ 5 por Fellow por mês.

Gasto real no console: página Bills, consultada em 30/12/2026 às 22:32 (UTC-03:00), período de 1 a 31/12/2026, status da fatura "Pending". O total estimado do mês é US$ 0,42. O maior gasto por serviço é o AWS Config, com US$ 0,42, na região US East (N. Virginia). O total e o gasto do Config coincidem, então os serviços usados neste desafio não aparecem como gasto relevante. Nenhuma Parte do desafio usa o AWS Config, e a cobrança é provavelmente de uma configuração da conta, que não foi alterada. O total está muito abaixo do limite de US$ 5 por Fellow por mês.

### 5.2 Onde ficam os logs de cada componente

| Componente | Onde estão os logs |
|---|---|
| Lambda `desafio-ingestao` | CloudWatch Logs, grupo `/aws/lambda/desafio-ingestao`. Uma linha JSON `arquivo_recebido` por arquivo, mais as linhas START, END e REPORT de cada execução. |
| Evento do S3 | O S3 não gera log próprio da notificação. A execução resultante aparece no log da Lambda. A configuração está em Lambda, aba Configuration, Triggers. |
| Athena | Aba Recent queries do console, com histórico de 45 dias. Confirmado: a aba contém todas as consultas executadas. Os arquivos de resultado ficam no S3, em `refined/athena-resultados/`. |
| Glue Data Catalog | Nenhum crawler foi criado, então não há logs de crawler. As alterações no catálogo ficam registradas no CloudTrail. |
| Amazon Bedrock | O registro de invocação de modelos (model invocation logging) vem desligado por padrão e não foi habilitado: Confirmado no console: Model invocation logging desabilitado.. As chamadas à API Converse ficam no CloudTrail, como eventos de gerenciamento: Evento `Converse` visto no CloudTrail, Event history, em 30/12/2026, às 10:05:15 (UTC-03:00). Tokens e latência de cada chamada foram registrados pelo próprio script, na tabela comparativa da seção 4.5. |
| Transformação e assistente (CloudShell) | Saída do terminal, copiada para este arquivo. Não há log persistente. |
| IAM | CloudTrail, com a criação da role e da política e os usos da role. |

### 5.3 Recursos criados e removidos

Nenhum crawler do Glue foi criado.

| Recurso | Serviço | Criado na Parte | Removido em |
|---|---|---|---|
| Função `desafio-teste-negado` | Lambda | 0 | `[PREENCHER]` |
| Objeto `refined/registro_ingestao/_teste_controle.txt` | S3 | 0 | `[PREENCHER]` |
| Objeto `trusted/_teste_negado.txt` | S3 | 0 | `[PREENCHER]` |
| Notificação de evento do S3 (prefixo `raw/`) | S3 | 1 | `[PREENCHER]` |
| Função `desafio-ingestao` | Lambda | 1 | `[PREENCHER]` |
| Grupo de logs `/aws/lambda/desafio-ingestao` | CloudWatch Logs | 1 | `[PREENCHER]` |
| Role `desafio-d1-ingestao-role` e política inline `desafio-ingestao-minima` | IAM | 0 | `[PREENCHER]` |
| Tabelas `documentos` e `chunks` e banco `horizonte_d1` | Glue Data Catalog | 2 | `[PREENCHER]` |
| Resultados em `refined/athena-resultados/` | S3 | 2 | `[PREENCHER]` |
| Objetos de `raw/`, `trusted/` e `refined/` e o bucket `desafio-d1-roberto` | S3 | 0 a 2 | `[PREENCHER]` |
| Arquivos no CloudShell (`assistente.py`, `transformar_trusted.py`, `raw_copia/`, `build/`, `resultados_parte4.md`) | CloudShell | 2 a 4 | `[PREENCHER]` |

Ordem de remoção prevista: primeiro a notificação do S3, depois a função, o grupo de logs, a role, as tabelas e o banco do Glue, os resultados do Athena, os objetos e, por último, o bucket.
