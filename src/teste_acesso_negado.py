"""Funcao Lambda de TESTE da Parte 0 (acesso negado).

Roda com a MESMA role da funcao de ingestao e tenta acoes que a politica
nao permite. Cada tentativa e registrada no retorno da invocacao (nao no
CloudWatch, que esta fora da politica desta funcao de teste de proposito).
Uma tentativa permitida serve de controle: prova que o teste distingue
o que e permitido do que e negado.
"""
import os

import boto3
from botocore.exceptions import ClientError

BUCKET = os.environ["BUCKET"]
s3 = boto3.client("s3")
sts = boto3.client("sts")


def _tentar(nome, esperado, acao):
    try:
        acao()
        resultado, detalhe = "PERMITIDO", {}
    except ClientError as erro:
        info = erro.response["Error"]
        resultado = "NEGADO" if info["Code"] in ("AccessDenied", "403") else "ERRO"
        detalhe = {"codigo": info["Code"], "mensagem": info["Message"]}
    return {"teste": nome, "esperado": esperado, "resultado": resultado, **detalhe}


def handler(event, context):
    testes = [
        _tentar(
            "controle: gravar registro no prefixo permitido",
            "PERMITIDO",
            lambda: s3.put_object(
                Bucket=BUCKET,
                Key="refined/registro_ingestao/_teste_controle.txt",
                Body=b"controle do teste de acesso negado",
            ),
        ),
        _tentar(
            "acao fora da politica: DeleteObject em raw/",
            "NEGADO",
            lambda: s3.delete_object(Bucket=BUCKET, Key="raw/_teste_negado.txt"),
        ),
        _tentar(
            "acao fora da politica: PutObject em raw/ (evita loop de eventos)",
            "NEGADO",
            lambda: s3.put_object(Bucket=BUCKET, Key="raw/_teste_negado.txt", Body=b"x"),
        ),
        _tentar(
            "recurso fora da politica: GetObject em trusted/",
            "NEGADO",
            lambda: s3.get_object(Bucket=BUCKET, Key="trusted/_teste_negado.txt"),
        ),
    ]
    return {"identidade": sts.get_caller_identity()["Arn"], "testes": testes}
