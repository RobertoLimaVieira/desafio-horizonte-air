-- Parte 2: tres consultas. A C2 junta as duas tabelas.

-- C1: documentos por status e area responsavel
SELECT status, area_responsavel, count(*) AS qtd_documentos
FROM horizonte_d1.documentos
GROUP BY status, area_responsavel
ORDER BY status, area_responsavel;

-- C2 (junta documentos e chunks): numero de secoes por documento
SELECT d.doc_id, d.titulo, d.status, count(*) AS qtd_secoes
FROM horizonte_d1.chunks c
JOIN horizonte_d1.documentos d ON c.doc_id = d.doc_id
GROUP BY d.doc_id, d.titulo, d.status
ORDER BY d.doc_id;

-- C3: secoes de documentos vigentes que tratam de trabalho remoto
SELECT doc_id, secao
FROM horizonte_d1.chunks
WHERE status = 'vigente'
  AND lower(texto) LIKE '%remot%'
ORDER BY doc_id, secao;
