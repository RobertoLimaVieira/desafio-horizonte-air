#!/usr/bin/env python3
"""Parte 4: assistente de perguntas e respostas com resposta gerada no Amazon Bedrock.

Origem: assistente do Desafio Bootcamp (notebook assistente_rag.ipynb).
O que muda em relacao ao Bootcamp:
  - o corpus e o metadados.csv sao lidos do bucket S3 (raw/), nao do computador;
  - responder() gera a RESPOSTA com um modelo do Bedrock, a partir do chunk
    recuperado; a versao extrativa original foi mantida em responder_extrativo().
O que NAO muda: buscar() (copiada sem alteracao, com a regra de vigencia que
deixa a POL-004 revogada fora do ranqueamento), o threshold (0.28) e o modelo
de saida de 5 campos. FONTE e SCORE vem sempre de buscar(), nunca do modelo.
Abaixo do threshold o modelo NAO e chamado e o STATUS e nao_encontrado.

Rodar com a identidade do aluno (por exemplo, no AWS CloudShell).

Uso:
  python3 assistente.py --bucket B --modelo ID testar
  python3 assistente.py --bucket B --modelo ID perguntar "Qual o valor do vale-refeicao?"
  python3 assistente.py --bucket B --modelo ID --gabarito perguntas_gabarito.csv \\
        --preco-entrada X --preco-saida Y --saida resultados_parte4.md avaliar
Precos em dolares por 1 milhao de tokens, lidos da pagina de precos do Bedrock.
"""
import argparse
import io
import re
import sys
import time

import boto3
import numpy as np
import pandas as pd
from botocore.exceptions import ClientError
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

PREFIXO_RAW = "raw/"
CHAVE_METADADOS = "raw/metadados.csv"
LIMIAR_SCORE = 0.28
MAX_TOKENS_GERACAO = 1000  # em modelos com raciocinio, os tokens de raciocinio contam neste limite
MENSAGEM_NAO_ENCONTRADO = "Não encontrei essa informação nas políticas vigentes. Procure a área de Pessoas e Cultura."

PROMPT_SISTEMA = (
    "Você é um assistente de políticas internas da Horizonte Tech Ltda. (empresa fictícia). "
    "Responda à pergunta usando SOMENTE o trecho fornecido. Não use conhecimento externo e "
    "não acrescente números, prazos, condições ou exceções que não estejam no trecho. "
    "Se o trecho não contiver a resposta, responda exatamente: "
    f"\"{MENSAGEM_NAO_ENCONTRADO}\" "
    "Responda em português, em uma ou duas frases, em texto puro, sem listas, sem markdown e sem emojis."
)

# Estado do corpus (preenchido por carregar_corpus) e do Bedrock (preenchido em main).
df_docs = df_chunks = matriz_chunks = vetorizador = None
CONFIG = {"bedrock": None, "modelo": None, "preco_entrada": None, "preco_saida": None}


# ---------------------------------------------------------------- corpus (S3)
def _ler_s3(s3, bucket, chave):
    corpo = s3.get_object(Bucket=bucket, Key=chave)["Body"].read()
    return corpo.decode("utf-8-sig").replace("\r\n", "\n")  # mesmo efeito da leitura em modo texto


def dividir_em_chunks(texto_documento):
    """Copiada do Bootcamp. Uma tupla (nome_secao, texto_secao) por secao '## '."""
    partes = re.split(r"\n(?=## )", texto_documento)
    secoes = []
    for parte in partes[1:]:
        parte = parte.strip("\n")
        linhas_parte = parte.split("\n", 1)
        nome_secao = linhas_parte[0][3:].strip()
        texto_secao = linhas_parte[1].strip() if len(linhas_parte) > 1 else ""
        secoes.append((nome_secao, texto_secao))
    return secoes


def carregar_corpus(s3, bucket):
    global df_docs, df_chunks, matriz_chunks, vetorizador
    df_docs = pd.read_csv(io.StringIO(_ler_s3(s3, bucket, CHAVE_METADADOS)))
    textos = [_ler_s3(s3, bucket, PREFIXO_RAW + arq) for arq in df_docs["arquivo"]]
    df_docs["texto"] = textos
    registros_chunks = []
    for _, linha in df_docs.iterrows():
        for nome_secao, texto_secao in dividir_em_chunks(linha["texto"]):
            registros_chunks.append({
                "doc_id": linha["doc_id"],
                "titulo": linha["titulo"],
                "secao": nome_secao,
                "status": linha["status"],
                "texto": texto_secao,
            })
    df_chunks = pd.DataFrame(registros_chunks)
    vetorizador = TfidfVectorizer(lowercase=True)
    matriz_chunks = vetorizador.fit_transform(df_chunks["texto"])


# ------------------------------------------------- buscar(): SEM ALTERACAO
def buscar(pergunta: str, k: int = 3):
    validar_chunks = df_chunks[df_chunks["status"] == "vigente"]
    validar_vetores = matriz_chunks[validar_chunks.index]

    vetor_questao = vetorizador.transform([pergunta])
    similar = cosine_similarity(vetor_questao, validar_vetores)
    scores = similar[0]

    top_k_indices = np.argsort(scores)[::-1][:k]

    result = validar_chunks.iloc[top_k_indices].copy()
    result["score"] = scores[top_k_indices]

    return result
# ------------------------------------------------- fim de buscar()


def formatar_saida(pergunta, resposta, fonte, score, status):
    return (
        f"PERGUNTA: {pergunta}\n"
        f"RESPOSTA: {resposta}\n"
        f"FONTE: {fonte}\n"
        f"SCORE: {score:.2f}\n"
        f"STATUS: {status}"
    )


def _recuperar(pergunta):
    melhor = buscar(pergunta, k=3).iloc[0]
    if melhor["score"] < LIMIAR_SCORE:
        return melhor, "nenhuma", "nao_encontrado"
    return melhor, f"{melhor['doc_id']} | {melhor['titulo']} | Seção: {melhor['secao']}", "encontrado"


def responder_extrativo(pergunta: str):
    """Versao do Bootcamp: a RESPOSTA e o texto do chunk, sem alteracao."""
    t0 = time.perf_counter()
    melhor, fonte, status = _recuperar(pergunta)
    resposta = melhor["texto"] if status == "encontrado" else MENSAGEM_NAO_ENCONTRADO
    return {
        "saida": formatar_saida(pergunta, resposta, fonte, melhor["score"], status),
        "resposta": resposta, "status": status, "score": float(melhor["score"]),
        "doc_id": melhor["doc_id"], "trecho": melhor["texto"],
        "tokens_entrada": 0, "tokens_saida": 0, "latencia_s": time.perf_counter() - t0,
    }


def gerar_com_bedrock(pergunta, trecho, fonte):
    mensagens = [{"role": "user", "content": [{"text": f"Trecho (fonte: {fonte}):\n{trecho}\n\nPergunta: {pergunta}"}]}]
    argumentos = dict(
        modelId=CONFIG["modelo"],
        messages=mensagens,
        system=[{"text": PROMPT_SISTEMA}],
        inferenceConfig={"maxTokens": MAX_TOKENS_GERACAO, "temperature": 0},
    )
    try:
        resp = CONFIG["bedrock"].converse(**argumentos)
    except ClientError as erro:
        if "temperature" not in str(erro).lower():
            raise
        argumentos["inferenceConfig"] = {"maxTokens": MAX_TOKENS_GERACAO}  # modelo que nao aceita temperature
        resp = CONFIG["bedrock"].converse(**argumentos)
    blocos = resp["output"]["message"]["content"]
    texto = "".join(b.get("text", "") for b in blocos).strip()
    uso = resp.get("usage", {})
    return texto, uso.get("inputTokens", 0), uso.get("outputTokens", 0), resp.get("stopReason")


def responder(pergunta: str):
    """Versao gerada: o modelo escreve a RESPOSTA a partir do chunk recuperado.
    Abaixo do threshold o modelo nao e chamado (sem custo de tokens)."""
    t0 = time.perf_counter()
    melhor, fonte, status = _recuperar(pergunta)
    tokens_entrada = tokens_saida = 0
    alerta = "modelo não chamado"
    if status == "encontrado":
        resposta, tokens_entrada, tokens_saida, parada = gerar_com_bedrock(pergunta, melhor["texto"], fonte)
        alerta = "resposta vazia" if not resposta else ("cortada por maxTokens" if parada == "max_tokens" else "nenhum")
    else:
        resposta = MENSAGEM_NAO_ENCONTRADO
    return {
        "saida": formatar_saida(pergunta, resposta, fonte, melhor["score"], status),
        "resposta": resposta, "status": status, "score": float(melhor["score"]),
        "doc_id": melhor["doc_id"], "trecho": melhor["texto"],
        "tokens_entrada": tokens_entrada, "tokens_saida": tokens_saida, "alerta": alerta,
        "latencia_s": time.perf_counter() - t0,
    }


# ------------------------------------------------------------ avaliacao
def custo_usd(tokens_entrada, tokens_saida):
    if CONFIG["preco_entrada"] is None or CONFIG["preco_saida"] is None:
        return None
    return (tokens_entrada * CONFIG["preco_entrada"] + tokens_saida * CONFIG["preco_saida"]) / 1_000_000


def _numeros(texto):
    return {n.replace(".", "") for n in re.findall(r"\d[\d.]*\d|\d", texto)}


def _fatos_esperados(resposta_esperada):
    return _numeros(re.sub(r"POL-\d+", "", resposta_esperada))


def avaliar(gabarito, caminho_saida):
    linhas, tabela = [], []
    for _, g in gabarito.iterrows():
        ext, ger = responder_extrativo(g["pergunta"]), responder(g["pergunta"])
        esperados = _fatos_esperados(g["resposta_esperada"]) if g["doc_esperado"] != "nao_encontrado" else set()
        if ger["status"] == "encontrado":
            fora = sorted(_numeros(ger["resposta"]) - _numeros(ger["trecho"]))
            presentes = ("sim" if esperados <= _numeros(ger["resposta"]) else "nao") if esperados else "n.a."
        else:
            fora, presentes = [], "n.a."
        c = custo_usd(ger["tokens_entrada"], ger["tokens_saida"])
        linhas += [f"### {g['pergunta_id']}", "", "Versão extrativa:", "", "```", ext["saida"], "```", "",
                   "Versão gerada:", "", "```", ger["saida"], "```", ""]
        tabela.append({
            "id": g["pergunta_id"], "esperado": g["doc_esperado"], "retornado": ger["doc_id"],
            "score": f"{ger['score']:.3f}", "st_ext": ext["status"], "st_ger": ger["status"],
            "fora": ", ".join(fora) if fora else "nenhum", "fatos": presentes, "alerta": ger["alerta"],
            "tok": f"{ger['tokens_entrada']}/{ger['tokens_saida']}",
            "custo": "n/d" if c is None else f"{c:.6f}",
            "lat_ext_ms": f"{ext['latencia_s'] * 1000:.1f}", "lat_ger_s": f"{ger['latencia_s']:.2f}",
            "_tok_in": ger["tokens_entrada"], "_tok_out": ger["tokens_saida"], "_c": c,
            "_lat_ger": ger["latencia_s"], "_lat_ext": ext["latencia_s"], "_chamou": ger["status"] == "encontrado",
        })
    cab = ["| Pergunta | Doc esperado | Doc retornado | Score | STATUS extrativa | STATUS gerada | Números fora do trecho | Fatos esperados na resposta | Alerta do modelo | Tokens entrada/saída | Custo (US$) | Latência extrativa (ms) | Latência gerada (s) |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    corpo = [f"| {t['id']} | {t['esperado']} | {t['retornado']} | {t['score']} | {t['st_ext']} | {t['st_ger']} | {t['fora']} | {t['fatos']} | {t['alerta']} | {t['tok']} | {t['custo']} | {t['lat_ext_ms']} | {t['lat_ger_s']} |" for t in tabela]
    chamadas = [t for t in tabela if t["_chamou"]]
    custos = [t["_c"] for t in tabela if t["_c"] is not None]
    resumo = [
        "", f"Chamadas ao modelo: {len(chamadas)} de {len(tabela)} perguntas (as demais ficaram abaixo do threshold).",
        f"Tokens de entrada (total): {sum(t['_tok_in'] for t in tabela)}. Tokens de saída (total): {sum(t['_tok_out'] for t in tabela)}.",
        "Custo total (US$): " + (f"{sum(custos):.6f}" if custos else "n/d (preços não informados)") + ".",
        f"Latência média extrativa: {1000 * sum(t['_lat_ext'] for t in tabela) / len(tabela):.1f} ms.",
        "Latência média gerada, só nas perguntas com chamada ao modelo: "
        + (f"{sum(t['_lat_ger'] for t in chamadas) / len(chamadas):.2f} s." if chamadas else "n/d."),
    ]
    texto = "\n".join(["# Resultados da Parte 4", f"Modelo: {CONFIG['modelo']}", f"Threshold: {LIMIAR_SCORE}", "",
                       "## Saída das perguntas nas duas versões", ""] + linhas +
                      ["## Tabela comparativa", ""] + cab + corpo + resumo + [""])
    with open(caminho_saida, "w", encoding="utf-8") as f:
        f.write(texto)
    print(texto)
    print(f"\nArquivo gravado: {caminho_saida}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--modelo", required=True, help="ID do modelo ou do perfil de inferência liberado na conta")
    ap.add_argument("--regiao", default="us-east-1")
    ap.add_argument("--gabarito", default="perguntas_gabarito.csv")
    ap.add_argument("--saida", default="resultados_parte4.md")
    ap.add_argument("--preco-entrada", type=float, help="US$ por 1 milhão de tokens de entrada")
    ap.add_argument("--preco-saida", type=float, help="US$ por 1 milhão de tokens de saída")
    ap.add_argument("comando", choices=["testar", "perguntar", "avaliar"])
    ap.add_argument("texto", nargs="?")
    args = ap.parse_args()

    CONFIG.update(
        bedrock=boto3.client("bedrock-runtime", region_name=args.regiao), modelo=args.modelo,
        preco_entrada=args.preco_entrada, preco_saida=args.preco_saida,
    )
    if args.comando == "testar":
        t0 = time.perf_counter()
        resp = CONFIG["bedrock"].converse(
            modelId=args.modelo,
            messages=[{"role": "user", "content": [{"text": "Responda apenas com a palavra: ok"}]}],
            inferenceConfig={"maxTokens": 200},
        )
        blocos = resp["output"]["message"]["content"]
        texto = "".join(b.get("text", "") for b in blocos).strip()
        print(f"Modelo {args.modelo} respondeu: {texto!r}")
        print(f"Blocos devolvidos: {[list(b) for b in blocos]}  Parada: {resp.get('stopReason')}")
        print(f"Tokens: {resp.get('usage')}  Latência: {time.perf_counter() - t0:.2f} s")
        return
    carregar_corpus(boto3.client("s3"), args.bucket)
    print(f"Corpus lido do S3: {len(df_docs)} documentos, {len(df_chunks)} chunks.")
    if args.comando == "perguntar":
        print(responder(args.texto)["saida"])
    else:
        avaliar(pd.read_csv(args.gabarito), args.saida)


if __name__ == "__main__":
    main()
