-- Parte 3: verificacoes de qualidade na zona trusted (Athena). Uma instrucao por vez.
-- Esperado: V1 = 12 e 46; V2 = tudo zero; V3 = nenhuma linha; V4 = colunas e tipos do DDL.

-- V1: contagem de registros
SELECT 'documentos' AS tabela, count(*) AS registros FROM horizonte_d1.documentos
UNION ALL
SELECT 'chunks', count(*) FROM horizonte_d1.chunks;

SELECT status, count(*) AS registros
FROM horizonte_d1.chunks
GROUP BY status
ORDER BY status;

-- V2: valores nulos ou vazios (documentos)
SELECT
  count_if(doc_id IS NULL OR trim(doc_id) = '')                   AS doc_id,
  count_if(titulo IS NULL OR trim(titulo) = '')                   AS titulo,
  count_if(area_responsavel IS NULL OR trim(area_responsavel) = '') AS area_responsavel,
  count_if(vigencia_inicio IS NULL)                               AS vigencia_inicio,
  count_if(versao IS NULL OR trim(versao) = '')                   AS versao,
  count_if(status IS NULL OR trim(status) = '')                   AS status,
  count_if(arquivo IS NULL OR trim(arquivo) = '')                 AS arquivo
FROM horizonte_d1.documentos;

-- V2: valores nulos ou vazios (chunks)
SELECT
  count_if(doc_id IS NULL OR trim(doc_id) = '') AS doc_id,
  count_if(secao IS NULL OR trim(secao) = '')   AS secao,
  count_if(texto IS NULL OR trim(texto) = '')   AS texto,
  count_if(status IS NULL OR trim(status) = '') AS status
FROM horizonte_d1.chunks;

-- V3: duplicidade em documentos (chave: doc_id)
SELECT doc_id, count(*) AS ocorrencias
FROM horizonte_d1.documentos
GROUP BY doc_id
HAVING count(*) > 1;

-- V3: duplicidade em chunks (chave: doc_id + secao)
SELECT doc_id, secao, count(*) AS ocorrencias
FROM horizonte_d1.chunks
GROUP BY doc_id, secao
HAVING count(*) > 1;

-- V3 (extra): chunk cujo doc_id nao existe em documentos
SELECT c.doc_id, count(*) AS chunks_orfaos
FROM horizonte_d1.chunks c
LEFT JOIN horizonte_d1.documentos d ON c.doc_id = d.doc_id
WHERE d.doc_id IS NULL
GROUP BY c.doc_id;

-- V3 (extra): status do chunk diferente do status do documento
SELECT c.doc_id, c.status AS status_chunk, d.status AS status_documento, count(*) AS chunks
FROM horizonte_d1.chunks c
JOIN horizonte_d1.documentos d ON c.doc_id = d.doc_id
WHERE c.status <> d.status
GROUP BY c.doc_id, c.status, d.status;

-- V4: schema (colunas e tipos) das duas tabelas
SELECT table_name, column_name, ordinal_position, data_type
FROM information_schema.columns
WHERE table_schema = 'horizonte_d1'
ORDER BY table_name, ordinal_position;

-- Reconciliacao: secoes por documento no trusted (comparar com a contagem do raw)
SELECT doc_id, status, count(*) AS secoes_trusted
FROM horizonte_d1.chunks
GROUP BY doc_id, status
ORDER BY doc_id;
