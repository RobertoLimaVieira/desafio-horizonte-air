#!/usr/bin/env python3
"""Parte 2: raw -> trusted, em Parquet (tabelas documentos e chunks).

Le metadados.csv e os documentos .md da zona raw/ do bucket, monta:
  - documentos: 1 linha por documento, mesmas 7 colunas de metadados.csv;
  - chunks: 1 linha por secao ("## ") de cada documento, colunas
    doc_id, secao, texto e status (status vem de metadados.csv).
Grava em trusted/ em formato Parquet. chunks fica particionada por status
(trusted/chunks/status=<valor>/). A coluna status nao e gravada dentro do
arquivo da particao: ela vive no caminho.

Rodar com a identidade do aluno (por exemplo, no AWS CloudShell), nao com a
role da Lambda. O script e idempotente: apaga somente os prefixos
trusted/documentos/ e trusted/chunks/ antes de gravar.

Uso:
    python3 transformar_trusted.py --bucket <BUCKET>
    python3 transformar_trusted.py --bucket <BUCKET> --sem-upload   # so gera ./build/trusted
"""
import argparse
import csv
import io
import shutil
import sys
from datetime import date
from pathlib import Path

import boto3
import pandas as pd

PREFIXO_RAW = "raw/"
CHAVE_METADADOS = "raw/metadados.csv"
COLUNAS_DOCUMENTOS = [
    "doc_id", "titulo", "area_responsavel", "vigencia_inicio", "versao", "status", "arquivo",
]
ESPERADO_SECOES = 46


def ler_texto(s3, bucket, chave):
    corpo = s3.get_object(Bucket=bucket, Key=chave)["Body"].read()
    return corpo.decode("utf-8-sig")  # aceita arquivo com ou sem BOM


def carregar_documentos(s3, bucket):
    texto = ler_texto(s3, bucket, CHAVE_METADADOS)
    registros = []
    for linha in csv.DictReader(io.StringIO(texto, newline="")):
        limpa = {k.strip(): (v or "").strip() for k, v in linha.items() if k}
        limpa["vigencia_inicio"] = date.fromisoformat(limpa["vigencia_inicio"])
        registros.append(limpa)
    return pd.DataFrame(registros, columns=COLUNAS_DOCUMENTOS)


def listar_markdown(s3, bucket):
    chaves = []
    for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIXO_RAW):
        for obj in pagina.get("Contents", []):
            if obj["Key"].endswith(".md"):
                chaves.append(obj["Key"])
    return sorted(chaves)


def dividir_em_secoes(texto):
    """Cada linha que comeca com '## ' abre uma secao. O titulo '# ...' e a linha de
    metadados que vem antes da primeira secao ficam fora dos chunks."""
    secoes, titulo, corpo = [], None, []
    for linha in texto.splitlines():
        if linha.startswith("## "):
            if titulo is not None:
                secoes.append((titulo, "\n".join(corpo).strip()))
            titulo, corpo = linha[3:].strip(), []
        elif titulo is not None:
            corpo.append(linha)
    if titulo is not None:
        secoes.append((titulo, "\n".join(corpo).strip()))
    return secoes


def construir_chunks(s3, bucket, documentos):
    por_arquivo = {linha.arquivo: linha for linha in documentos.itertuples()}
    linhas, contagem, avisos = [], {}, []
    chaves = listar_markdown(s3, bucket)
    for chave in chaves:
        nome = chave[len(PREFIXO_RAW):]
        meta = por_arquivo.get(nome)
        if meta is None:
            avisos.append(f"Arquivo em raw/ sem linha em metadados.csv (ignorado): {nome}")
            continue
        secoes = dividir_em_secoes(ler_texto(s3, bucket, chave))
        contagem[meta.doc_id] = len(secoes)
        if not secoes:
            avisos.append(f"Documento sem nenhuma secao '## ': {nome}")
        for titulo, corpo in secoes:
            linhas.append({"doc_id": meta.doc_id, "secao": titulo, "texto": corpo, "status": meta.status})
    presentes = {c[len(PREFIXO_RAW):] for c in chaves}
    for nome in sorted(set(por_arquivo) - presentes):
        avisos.append(f"Documento de metadados.csv sem arquivo em raw/: {nome}")
    return pd.DataFrame(linhas, columns=["doc_id", "secao", "texto", "status"]), contagem, avisos


def gravar_parquet(documentos, chunks, destino):
    if destino.exists():
        shutil.rmtree(destino)
    (destino / "documentos").mkdir(parents=True)
    documentos.to_parquet(destino / "documentos" / "documentos.parquet", index=False, engine="pyarrow")
    for status, grupo in chunks.groupby("status"):
        pasta = destino / "chunks" / f"status={status}"
        pasta.mkdir(parents=True)
        grupo[["doc_id", "secao", "texto"]].to_parquet(pasta / "chunks.parquet", index=False, engine="pyarrow")


def enviar(s3, bucket, destino):
    for prefixo in ("trusted/documentos/", "trusted/chunks/"):
        for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefixo):
            itens = [{"Key": o["Key"]} for o in pagina.get("Contents", [])]
            if itens:
                s3.delete_objects(Bucket=bucket, Delete={"Objects": itens})
    enviados = []
    for arquivo in sorted(p for p in destino.rglob("*") if p.is_file()):
        chave = "trusted/" + arquivo.relative_to(destino).as_posix()
        s3.upload_file(str(arquivo), bucket, chave)
        enviados.append((chave, arquivo.stat().st_size))
    return enviados


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--saida", default="build/trusted")
    ap.add_argument("--sem-upload", action="store_true")
    args = ap.parse_args()

    s3 = boto3.client("s3")
    documentos = carregar_documentos(s3, args.bucket)
    chunks, contagem, avisos = construir_chunks(s3, args.bucket, documentos)
    destino = Path(args.saida)
    gravar_parquet(documentos, chunks, destino)

    print(f"documentos: {len(documentos)} linhas")
    print("secoes por documento:")
    for doc_id in documentos["doc_id"]:
        print(f"  {doc_id}: {contagem.get(doc_id, 0)}")
    print(f"chunks: {len(chunks)} linhas (esperado pelo enunciado: {ESPERADO_SECOES})")
    print("chunks por status:", chunks["status"].value_counts().to_dict())
    for aviso in avisos:
        print("AVISO:", aviso)
    if args.sem_upload:
        print(f"Arquivos gerados em {destino} (nada enviado ao S3).")
        return
    print("Enviados para o S3:")
    for chave, tamanho in enviar(s3, args.bucket, destino):
        print(f"  s3://{args.bucket}/{chave}  ({tamanho} bytes)")


if __name__ == "__main__":
    main()
