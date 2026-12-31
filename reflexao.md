# Reflexão

## 1. Qual decisão técnica você mudaria se refizesse o desafio? Por quê?

Se eu fosse refazer o desafio, eu mudaria a forma como registro a chegada dos arquivos logo na Parte 1.

Hoje, o registro que fica em `refined/registro_ingestao/` guarda só os dados mais estáveis do arquivo — bucket, chave, nome, tamanho e ETag. Eu fiz isso de propósito para garantir a idempotência: se o mesmo arquivo fosse reenviado, o resultado seria um objeto idêntico. Só que, nessa escolha, o horário de recebimento acabou ficando preso exclusivamente nos logs do CloudWatch.

E foi aí que a prática me mostrou o risco de depender de um lugar só. Quando olhei a aba Monitor da função, ela acusava 14 invocações, mas apenas 13 deixaram log. Justamente a primeira execução — a do `metadados.csv` — sumiu do CloudWatch. Eu só não perdi a data daquele primeiro recebimento porque, por sorte, tinha anotado o horário de modificação do registro antes de reenviar o arquivo, já que o reenvio acabou sobrescrevendo tudo depois.

Por isso, se eu começasse de novo, eu separaria essas duas responsabilidades: manteria o registro idempotente para representar o estado atual do arquivo, mas criaria também uma trilha de chegadas separada, gravando um objeto por evento com o horário na própria chave e em outro prefixo.

Eu sei que isso tem um custo: ia precisar liberar e justificar mais uma permissão de `PutObject` na role para esse novo prefixo, além de gerar mais objetos para gerenciar. Mas, olhando para o que aconteceu, acho que a troca compensa muito — eu ganharia uma trilha de auditoria que não depende do CloudWatch e que não se perde quando o pipeline precisa reprocessar algum arquivo.

## 2. Em qual pergunta de perguntas_gabarito.csv a resposta gerada foi pior que a extrativa? O que explica a diferença?

Foi na P05, que pergunta sobre o tamanho mínimo da senha corporativa. Enquanto a resposta extrativa devolve a seção inteira da POL-009 — trazendo o mínimo de 12 caracteres, a exigência de letras, números e símbolos, e a troca a cada 180 dias —, a versão gerada se limitou a dizer que o mínimo é de 12 caracteres, "conforme estabelecido na política de segurança da informação".

Não chegou a haver um erro factual, já que o número está correto e nenhum dado extra foi inventado na checagem automática. Mesmo assim, a gerada foi pior por dois motivos: primeiro, ela deixou de fora a regra de composição da senha, que é uma informação essencial para quem está fazendo essa pergunta; segundo, adicionou uma frase de atribuição que não estava no texto original do trecho, mesmo coincidindo com o título da fonte enviada no prompt.

Essa diferença vem da própria natureza de cada abordagem. A extrativa apenas copia a seção inteira, mantendo tudo sem interpretar nada. Já a gerada tenta reescrever o texto para responder estritamente ao que foi pedido — e, nesse esforço de resumir, o modelo decide o que cortar e acaba inserindo palavras próprias. Inclusive, em uma execução anterior com outro limite de saída, essa atribuição não apareceu, o que mostra que o texto gerado ainda pode variar entre rodadas mesmo com temperature 0.

## 3. Qual permissão você removeu ou reduziu durante o desafio? O que mudou?

Na verdade, eu não precisei remover nem reduzir nenhuma permissão durante o desafio, porque a política da role da Lambda já foi criada no escopo mínimo desde o início. Em vez de partir daquela role padrão que o console cria (que costuma vir com políticas gerenciadas e permissões de log mais amplas), eu criei a role do zero e escrevi apenas o que a função realmente precisava usar.

Na prática, o que eu fiz foi decidir logo de cara o que ficaria de fora. A role tem somente s3:GetObject em raw/, s3:PutObject em refined/registro_ingestao/ e as permissões de log amarradas ao ARN exato do grupo /aws/lambda/desafio-ingestao — sem s3:ListBucket, sem s3:DeleteObject e sem nenhum * em ações ou recursos.

Os testes de acesso negado confirmaram que esse desenho funcionou: tentativas de DeleteObject e PutObject em raw/, assim como GetObject em trusted/, foram bloqueadas com AccessDenied. O único efeito colateral dessa escolha foi que, sem s3:ListBucket, tentar ler um objeto inexistente também devolve AccessDenied em vez de "não encontrado". Mas eu aceitei esse comportamento tranquilamente, já que a função só lê arquivos que acabaram de chegar pelo próprio evento.
