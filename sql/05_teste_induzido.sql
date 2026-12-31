-- Parte 3: TESTE INDUZIDO de falha de qualidade. Nao e uma falha real.
-- Nada e gravado: a falha e criada dentro da propria consulta (CTE), sem tocar
-- nas tabelas nem no S3. Mostra que as verificacoes detectam o problema e que o
-- tratamento devolve a contagem correta. Uma instrucao por vez.

-- T1: deteccao pela contagem (esperado: 48, em vez de 46)
WITH chunks_teste AS (
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  UNION ALL
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  WHERE doc_id = 'POL-002' AND secao = 'Venda de dias'              -- duplicata induzida
  UNION ALL
  SELECT 'POL-002', 'Secao induzida sem texto', CAST(NULL AS varchar), 'vigente'  -- nulo induzido
)
SELECT count(*) AS registros FROM chunks_teste;

-- T2: deteccao de nulo (esperado: 1 em texto)
WITH chunks_teste AS (
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  UNION ALL
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  WHERE doc_id = 'POL-002' AND secao = 'Venda de dias'
  UNION ALL
  SELECT 'POL-002', 'Secao induzida sem texto', CAST(NULL AS varchar), 'vigente'
)
SELECT count_if(texto IS NULL OR trim(texto) = '') AS texto_nulo_ou_vazio
FROM chunks_teste;

-- T3: deteccao de duplicidade (esperado: POL-002 / Venda de dias com 2 ocorrencias)
WITH chunks_teste AS (
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  UNION ALL
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  WHERE doc_id = 'POL-002' AND secao = 'Venda de dias'
  UNION ALL
  SELECT 'POL-002', 'Secao induzida sem texto', CAST(NULL AS varchar), 'vigente'
)
SELECT doc_id, secao, count(*) AS ocorrencias
FROM chunks_teste
GROUP BY doc_id, secao
HAVING count(*) > 1;

-- T4: tratamento (remove nulos e vazios, depois deduplica por doc_id + secao). Esperado: 46
WITH chunks_teste AS (
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  UNION ALL
  SELECT doc_id, secao, texto, status FROM horizonte_d1.chunks
  WHERE doc_id = 'POL-002' AND secao = 'Venda de dias'
  UNION ALL
  SELECT 'POL-002', 'Secao induzida sem texto', CAST(NULL AS varchar), 'vigente'
),
sem_nulos AS (
  SELECT * FROM chunks_teste WHERE texto IS NOT NULL AND trim(texto) <> ''
),
deduplicado AS (
  SELECT doc_id, secao, texto, status
  FROM (
    SELECT *, row_number() OVER (PARTITION BY doc_id, secao ORDER BY texto) AS rn
    FROM sem_nulos
  )
  WHERE rn = 1
)
SELECT count(*) AS registros_apos_tratamento FROM deduplicado;
