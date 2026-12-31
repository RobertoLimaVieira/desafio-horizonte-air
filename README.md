# Desafio 1: do dado ao assistente na nuvem (Horizonte Tech)

Fellowship AWS AI FDE Foundations, turma SEP 26. Dados e empresa sintéticos.

Levar o assistente de perguntas e respostas do Desafio Bootcamp para a AWS: ingestão por evento, catálogo e consultas, qualidade e reconciliação, geração com Amazon Bedrock e custo conhecido.

## Estrutura

```
README.md    decisões, custo estimado, Como usei IA
saidas.md    evidência em texto de cada Parte, na ordem
reflexao.md  reflexão por escrito
infra/       política IAM e scripts de configuração
src/         função Lambda e script do assistente
sql/         consultas do Athena
```

## Decisões tomadas

Cada decisão lista o que se ganha e o que se perde.

### Parte 0

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D0.1 | Uma única role mínima, com política inline, para a Lambda de ingestão. Nenhuma política gerenciada anexada. | Política e role têm o mesmo ciclo de vida, e nada herdado amplia o acesso. | Se outra função precisar de acesso, é preciso uma segunda role ou ampliar esta. |
| D0.2 | Registro de idempotência em `refined/registro_ingestao/`, nunca em `raw/`. | Evita loop de eventos (a Lambda gravando no prefixo que a dispara) sem criar um quarto prefixo. | `refined/` deixa de ser vazia. As tabelas do Glue apontam só para `trusted/`, então o registro não contamina consultas. |
| D0.3 | Sem `s3:ListBucket`. | Menos uma permissão. A chave determinística do registro dispensa checar se o arquivo já foi processado. | Sem listar, não há como detectar "arquivo novo versus reenvio" dentro da função. O reprocessamento sempre sobrescreve. |
| D0.4 | Bedrock fora da role da Lambda. | O assistente roda com a identidade do aluno, e cada identidade recebe só o que usa. | Se o assistente virar uma Lambda no futuro, a política precisará crescer e ser reavaliada. |
| D0.5 | Teste de acesso negado por uma Lambda de teste que usa a mesma role. | É a role real que tenta a ação proibida, não uma simulação ou o usuário do aluno. | Cria uma função temporária e um objeto de controle, removidos na Parte 5. |
| D0.6 | Block Public Access ligado e sem versionamento. | Bucket nunca público e sem custo de versões antigas. | Sem versionamento, um objeto sobrescrito não é recuperável. Aceitável para dados sintéticos recarregáveis. |

### Parte 1

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D1.1 | Um registro por arquivo em `refined/registro_ingestao/`, com chave derivada do nome do objeto, sobrescrito a cada reprocessamento. | Idempotência sem precisar ler nem listar nada, o que mantém a role sem `ListBucket` e sem leitura em `refined/`. | O registro guarda só o estado atual, sem histórico de versões. |
| D1.2 | O registro contém apenas campos estáveis (bucket, chave, nome, tamanho, ETag). A data e hora ficam no log. | Reenviar o mesmo arquivo gera um registro com bytes idênticos, então o resultado não muda. | O registro não diz quando o arquivo chegou. Essa informação existe apenas no CloudWatch. |
| D1.3 | Metadados lidos com `head_object`. | Usa a permissão `s3:GetObject` já concedida e dá acesso a tamanho, ETag e data e hora. | Se o objeto for apagado entre o evento e a leitura, a execução falha. |
| D1.4 | Evento só para o prefixo `raw/`, mais uma guarda no código para chaves fora de `raw/` ou terminadas em `/`. | Elimina o risco de loop recursivo. | Qualquer arquivo colocado fora de `raw/` não é registrado. |
| D1.5 | Em caso de erro, a função falha em vez de engolir a exceção. | Permite as novas tentativas automáticas do Lambda em invocação assíncrona. | Um erro de permissão será repetido sem necessidade antes de desistir. |

### Parte 2

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D2.1 | Catálogo criado com `CREATE EXTERNAL TABLE` no Athena, sem executar o crawler do Glue. | O crawler é cobrado a cada execução, e aqui a estrutura é conhecida. O DDL fica versionado em `sql/` e os tipos são explícitos (por exemplo, `date`). | O esquema é manual. Se a estrutura mudar, é preciso editar o DDL, e novas partições exigem `MSCK REPAIR TABLE`. |
| D2.2 | Transformação em Python (`pandas` e `pyarrow`), executada com a identidade do aluno no CloudShell, não na role da Lambda. | A role mínima da Parte 0 não precisa crescer: nenhuma permissão de leitura em `raw/` além da já concedida, nem escrita em `trusted/`. | A transformação é manual e não acontece por evento, então não escalaria sem uma etapa automatizada. |
| D2.3 | `chunks` particionada por `status` (valores `vigente` e `revogada`). | O padrão de consulta é "somente documentos vigentes", então o filtro pula uma partição inteira. A coluna tem poucos valores, o que evita partições demais. | Com 1 documento revogado em 12, a diferença medida foi pequena: 4,91 KB com filtro contra 5,71 KB sem filtro, cerca de 14% a menos. O ganho real aparece com mais volume e versões antigas. |
| D2.4 | `documentos` sem partição. | São 12 linhas, e particionar só criaria arquivos minúsculos. | Nenhuma relevante neste volume. |
| D2.5 | Um chunk por seção `## `. O título `#` e a linha de metadados do cabeçalho ficam fora. | Regra simples, conferida nas 3 amostras (FAQ-001: 6, POL-002: 4, POL-003: 4 seções) e validada pelo total de 46 do enunciado. | Se algum documento tiver subseções `###` ou estrutura diferente, elas ficam dentro do texto da seção pai. |
| D2.6 | `versao` como texto e `vigencia_inicio` como `date`. | A versão `4.0` não perde o zero e a data permite comparações. | Não é possível comparar versões como números. |
| D2.7 | O script apaga somente `trusted/documentos/` e `trusted/chunks/` antes de gravar. | Execuções repetidas dão o mesmo resultado e nenhuma partição antiga sobra. | Qualquer arquivo colocado à mão nesses prefixos é apagado. |

Observação sobre os dados: em `metadados.csv`, o status do documento revogado é `revogada` (feminino), e não `revogado`. Esse é o nome da partição e o valor usado nos filtros. O arquivo usa quebra de linha CRLF, tratada na leitura.

### Parte 3

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D3.1 | Verificações de qualidade em SQL no Athena, versionadas em `sql/04_qualidade.sql`. | Reaproveita o catálogo da Parte 2, é reproduzível e custa centavos. | Não há alerta automático nem bloqueio da carga. A verificação é executada à mão. |
| D3.2 | Contagem de seções da origem feita com `grep` sobre cópias dos arquivos de `raw/`, e não com o próprio script de transformação. | A reconciliação compara duas medições independentes. | Passo manual extra no CloudShell, e a regra do `grep` (`## `) precisa ser a mesma do chunking. |
| D3.3 | Verificações extras de integridade: chunks sem documento e status do chunk diferente do status do documento. | Pegam erros que contagem, nulos e duplicidade não pegam. | Duas consultas a mais. |

| D3.4 | Falha de qualidade demonstrada por um teste induzido, feito em uma CTE no Athena. | Nenhum dado nem arquivo é alterado e não há nada a limpar depois. | Não é uma falha ocorrida de verdade. Demonstra a capacidade de detectar e tratar, e não uma ocorrência. O texto do `saidas.md` o identifica como induzido. |

### Parte 4

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D4.1 | API Converse do Amazon Bedrock. | Interface única entre modelos e devolve tokens de entrada e saída, base do custo. | Recursos específicos de um modelo ficam fora. |
| D4.2 | Prompt restritivo ao trecho recuperado, `temperature` 0 e `maxTokens` 1000. | Reduz invenção e dá respostas repetíveis. O limite de 1000 deixa folga para os tokens de raciocínio do MiniMax M2.5, que no teste de acesso, com limite de 20, devolveu texto vazio. | Respostas mais secas, e tokens de raciocínio que aumentam o custo e a latência de cada chamada. `temperature` 0 não tornou o texto idêntico entre duas execuções. |
| D4.3 | `buscar()` e o threshold 0.28 inalterados. O modelo só é chamado acima do limiar. | A regra de vigência e a decisão de `nao_encontrado` continuam as do Bootcamp, e a P10 não gera custo de tokens. | O threshold, calibrado para o TF-IDF, continua sendo a única barreira contra perguntas fora do escopo. |
| D4.4 | A versão extrativa foi mantida em `responder_extrativo()`. | Permite a comparação lado a lado com a gerada. | Duas funções para manter. |
| D4.5 | O STATUS continua vindo do threshold, e não do texto do modelo. | Segue o enunciado, em que só o campo RESPOSTA muda. | Se o modelo disser que não encontrou acima do limiar, o STATUS ainda será `encontrado`. Isso seria apontado na análise de fidelidade. |
| D4.6 | Leitura do corpus no S3 em tempo de execução, com quebra de linha CRLF normalizada para LF. | Reproduz o efeito da leitura em modo texto do notebook, mantendo os scores. | Cada execução relê 13 objetos do S3. |
| D4.7 | O assistente roda com a identidade do aluno (CloudShell), não com a role da Lambda. | A role mínima da Parte 0 permanece intocada, sem permissão de Bedrock. | Não é um serviço em execução contínua. |
| D4.8 | Fidelidade avaliada por leitura de cada resposta contra o trecho, com uma checagem automática de números como apoio. | Capta invenção que a automação não vê, como uma frase plausível sem base. | A leitura é manual, e a checagem de números só vê dígitos. |

Decisões da Parte 5: ver a seção Custo estimado.

## Custo estimado

Cerca de **US$ 0,20 por mês** para 1.000 perguntas ao assistente. Quase todo o valor é do Amazon Bedrock (modelo `minimax.minimax-m2.5`, US$ 0,30 por milhão de tokens de entrada e US$ 1,20 por milhão de tokens de saída, média medida de 195 tokens de entrada e 118 de saída por pergunta). S3, Lambda, CloudWatch, Athena e Glue somam menos de um centavo no AWS Pricing Calculator. As premissas completas e o cálculo estão na seção 5.1 do `saidas.md`.

Gasto real no console em 30/12/2026: US$ 0,42 no mês, todo do AWS Config, serviço que o desafio não usa e que parece ser configuração da conta. Os serviços do desafio não aparecem como gasto relevante, e o total está muito abaixo do limite de US$ 5.

### Parte 5

| # | Decisão | Ganho | Perda |
|---|---|---|---|
| D5.1 | Linha do Bedrock calculada à mão, com o modelo e os tokens medidos, em vez de usar outro modelo do calculador como substituto. | A estimativa descreve o modelo que o assistente realmente usa. | Esse valor fica fora do calculador e depende de os preços e das médias de tokens estarem corretos. |
| D5.2 | Registro de invocação de modelos do Bedrock mantido desligado (padrão). | Prompts e respostas não são guardados, o que reduz dados armazenados e custo. | Não há trilha do conteúdo das chamadas. Restam o CloudTrail e as medições de tokens e latência do próprio script. |
| D5.3 | Recursos do desafio removidos só depois do envio do Pull Request. | As evidências e os recursos ficam disponíveis até o envio. | Os recursos ficam ativos por alguns dias a mais, com custo desprezível. |

## Como usei IA

Usei o Claude (chat), ferramenta liberada para a turma, como apoio do começo ao fim do desafio. A IA escreveu os rascunhos de código, SQL e documentos e propôs os planos de cada Parte. Eu executei cada passo na minha conta AWS, decidi o que adotar e validei os resultados contra o enunciado e contra os dados reais. Nenhum resultado foi aceito sem conferência.

| Parte | O que pedi à IA | O que eu fiz e validei |
|---|---|---|
| 0 | Plano da Parte 0, rascunho da política IAM mínima e da função de teste de acesso negado. | Criei o bucket, a role e a política inline no console, com os meus nomes (prefixo `desafio-`). Notei que a tela do Lambda não tinha o campo de role descrito no passo a passo e reportei, e a instrução foi corrigida. Executei o teste com a role real e conferi que as três ações proibidas deram `AccessDenied`. Repeti o teste com objeto existente, porque a mensagem do quarto caso citava `s3:ListBucket` e não provava o bloqueio de `s3:GetObject`. Conferi a trust policy, as políticas anexadas e o Block Public Access no console. |
| 1 | Código da Lambda de ingestão idempotente e o passo a passo do evento do S3. | Criei a função e o trigger, enviei os 13 arquivos e coletei logs, listagem e registros. Medi antes e depois do reenvio e percebi sozinho que o ETag anotado era de outro objeto, corrigindo a medição. Consultei Logs Insights, a aba Monitor e a data de criação do log group, e confirmei que nada foi alterado entre as duas cargas. Registrei a anomalia (14 invocações para 13 logs) sem forçar uma causa. |
| 2 | Script de transformação para Parquet e os DDLs do Athena. | Rodei o script no CloudShell e conferi a contagem por documento (soma 46). Criei banco e tabelas no Athena, conferi partições e esquema no Athena e no Glue, executei as consultas contra o que o `metadados.csv` indicava e medi os dados varridos com e sem filtro. |
| 3 | Verificações de qualidade em SQL e um teste induzido. | Executei as verificações e contei as seções da origem com `grep`, de forma independente do script. Aprovei o teste induzido como forma de demonstrar detecção e tratamento, já que nenhuma falha real ocorreu, e mantive a identificação como induzido. |
| 4 | Adaptação do assistente do Bootcamp para o Bedrock. | Localizei o projeto final do Bootcamp (o notebook) e o enviei. Escolhi o modelo entre os liberados na minha conta e confirmei o acesso. Rodei a avaliação duas vezes, na segunda com o script atualizado, para código e evidência coincidirem. Conferi que os scores lidos do S3 batem com os do notebook e li cada resposta gerada contra o trecho da fonte. |
| 5 | Premissas de custo, cálculo manual e inventário de logs e recursos. | Montei a estimativa no Pricing Calculator e removi a linha de outro modelo que não representava o projeto. Medi a duração da Lambda, confirmei o estado do registro de invocação do Bedrock, localizei um evento `Converse` no CloudTrail e consultei o faturamento, onde identifiquei o gasto do AWS Config, que não é do desafio. |
| Documentação | Rascunho do README e da reflexão a partir das evidências. | Revisei os textos contra as evidências, respondi às pendências (permissões, calculador, alterações entre cargas) e ajustei o que não correspondia ao que fiz. |

Decisões que foram minhas: a região e os nomes dos recursos, o modelo do Bedrock, a opção de não executar o crawler, a escolha do teste induzido e não inventar uma falha real, a decisão de não alterar permissões ao longo do desafio e a ordem de entrega.

Erro da IA que precisei corrigir: na primeira análise, a IA informou datas erradas (disse que hoje era 16/12 e que restavam 7 dias, quando o prazo original já havia passado). O prazo real, prorrogado até 31/12, foi o que usei.

### Sugestões da IA

| Parte | Sugestão da IA | Decisão | Motivo |
|---|---|---|---|
| 0 | Não incluir `s3:ListBucket` na role e usar chave determinística para a idempotência. | Aceita | O teste de acesso negado e o reprocessamento idempotente da Parte 1 mostraram que funciona sem essa permissão. |
| 2 | Criar as tabelas com `CREATE EXTERNAL TABLE`, sem executar o crawler. | Aceita | O crawler é cobrado a cada execução e a estrutura dos dados era conhecida. |
| 3 | Demonstrar a detecção e o tratamento de falha com um teste induzido, identificado como tal. | Aceita | Nenhuma falha real ocorreu, e o teste não altera dados nem deixa recursos. |
| 0 e 1 | Nomear os recursos com o prefixo `horizonte-` (bucket `horizonte-<nome>-sep26`, role `horizonte-ingestao-role`, funções `horizonte-ingestao` e `horizonte-teste-negado`). | Rejeitada | Usei o prefixo `desafio-` (bucket `desafio-d1-roberto`, role `desafio-d1-ingestao-role`, funções `desafio-ingestao` e `desafio-teste-negado`), para manter um padrão único em todos os recursos. A política IAM foi escrita com os ARNs dos nomes realmente usados, e a função de ingestão precisou se chamar `desafio-ingestao` para casar com o log group autorizado. |

## Como a Parte 0 foi feita

Executada manualmente pelo console da AWS, na região `us-east-1`. A política IAM aplicada está em `infra/lambda-policy.json` e a função de teste de acesso negado em `src/teste_acesso_negado.py`. O nome da função de ingestão da Parte 1 precisa ser `desafio-ingestao`, o mesmo usado nos ARNs de log da política.
