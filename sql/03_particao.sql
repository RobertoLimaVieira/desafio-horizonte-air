-- Parte 2: a MESMA consulta com e sem o filtro de particao.
-- Rode cada uma e anote "Data scanned" (dados varridos) na aba de resultados.

-- A: com filtro de particao (le somente status=vigente)
SELECT doc_id, secao, length(texto) AS tamanho_texto
FROM horizonte_d1.chunks
WHERE lower(texto) LIKE '%remot%'
  AND status = 'vigente';

-- B: sem filtro de particao (le todas as particoes)
SELECT doc_id, secao, length(texto) AS tamanho_texto
FROM horizonte_d1.chunks
WHERE lower(texto) LIKE '%remot%';
