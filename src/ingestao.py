"""Funcao Lambda de ingestao por evento (Parte 1).

Disparada pelo S3 quando um arquivo chega em raw/. Para cada arquivo:
  1. le os metadados com head_object (nome, tamanho, ETag, data e hora);
  2. grava UM registro por arquivo em refined/registro_ingestao/, com chave
     deterministica derivada do nome do objeto;
  3. escreve uma linha de log JSON no CloudWatch.

Idempotencia: reprocessar o mesmo arquivo sobrescreve o mesmo registro, com
o mesmo conteudo. O registro guarda apenas campos estaveis (sem data/hora);
a data e hora de cada execucao fica no log, que e acrescentado a cada vez.

Sem loop: o evento so vale para o prefixo raw/ e a funcao grava somente em
refined/. O codigo ainda ignora qualquer chave fora de raw/ ou terminada em "/".
"""
import json
import logging
import urllib.parse

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")

PREFIXO_ORIGEM = "raw/"
PREFIXO_REGISTRO = "refined/registro_ingestao/"


def chave_registro(chave):
    nome = chave[len(PREFIXO_ORIGEM):].replace("/", "__")
    return f"{PREFIXO_REGISTRO}{nome}.json"


def processar(bucket, chave):
    cabecalho = s3.head_object(Bucket=bucket, Key=chave)
    registro = {
        "bucket": bucket,
        "chave": chave,
        "nome": chave.rsplit("/", 1)[-1],
        "tamanho_bytes": cabecalho["ContentLength"],
        "etag": cabecalho["ETag"].strip('"'),
    }
    destino = chave_registro(chave)
    corpo = json.dumps(registro, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    s3.put_object(Bucket=bucket, Key=destino, Body=corpo, ContentType="application/json")
    detalhes_log = {
        "ultima_modificacao": cabecalho["LastModified"].isoformat(),
        "tipo_conteudo": cabecalho.get("ContentType"),
    }
    return registro, destino, detalhes_log


def lambda_handler(event, context):
    gravados = 0
    for item in event.get("Records", []):
        bucket = item["s3"]["bucket"]["name"]
        chave = urllib.parse.unquote_plus(item["s3"]["object"]["key"])
        if not chave.startswith(PREFIXO_ORIGEM) or chave.endswith("/"):
            logger.info(json.dumps({"evento": "ignorado", "chave": chave}, ensure_ascii=False))
            continue
        registro, destino, detalhes = processar(bucket, chave)
        logger.info(
            json.dumps(
                {
                    "evento": "arquivo_recebido",
                    **registro,
                    **detalhes,
                    "evento_em": item.get("eventTime"),
                    "registro_chave": destino,
                },
                ensure_ascii=False,
            )
        )
        gravados += 1
    return {"registros_gravados": gravados}
