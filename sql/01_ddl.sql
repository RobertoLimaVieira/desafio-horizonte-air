-- Parte 2: catalogo sem crawler. Execute UMA instrucao por vez no editor do Athena.
-- O bucket abaixo e o do desafio; troque se o seu for outro.

CREATE DATABASE IF NOT EXISTS horizonte_d1;

CREATE EXTERNAL TABLE IF NOT EXISTS horizonte_d1.documentos (
  doc_id           string,
  titulo           string,
  area_responsavel string,
  vigencia_inicio  date,
  versao           string,
  status           string,
  arquivo          string
)
STORED AS PARQUET
LOCATION 's3://desafio-d1-roberto/trusted/documentos/';

CREATE EXTERNAL TABLE IF NOT EXISTS horizonte_d1.chunks (
  doc_id string,
  secao  string,
  texto  string
)
PARTITIONED BY (status string)
STORED AS PARQUET
LOCATION 's3://desafio-d1-roberto/trusted/chunks/';

-- Carrega as particoes status=vigente e status=revogada a partir do caminho no S3.
MSCK REPAIR TABLE horizonte_d1.chunks;

-- Conferencias (esperado: duas particoes; 12 documentos; 46 chunks)
SHOW PARTITIONS horizonte_d1.chunks;
DESCRIBE horizonte_d1.documentos;
DESCRIBE horizonte_d1.chunks;
