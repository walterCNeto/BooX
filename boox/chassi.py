# -*- coding: utf-8 -*-
"""Diagnostico de chassi.

Avalia a qualidade da hierarquia de processos (B1, niveis P0 a P4) de uma
instituicao em cinco dimensoes:

  1. Estrutura   — integridade da arvore (orfaos, ciclos, saltos de nivel,
                   filhos unicos, excesso de filhos, nomes repetidos).
  1b. Profundidade — as folhas chegam ao nivel alvo? (ramos rasos)
  2. Gradiente   — cada nivel deve acrescentar informacao ao anterior
                   (bits de auto-informacao dos termos, com corpus formado
                   pelo proprio B1 e, opcionalmente, pelos testes canonicos).
  3. Forma       — o nome de cada no tem a forma textual esperada para o
                   seu nivel (substantivo, acao nominal, verbo no infinitivo,
                   detalhe operacional).
  4. Cobertura   — fase 3 (boox/chassi_cobertura.py): fracao dos testes
                   canonicos aplicaveis que caem em subprocessos (P2) do
                   chassi de referencia com no correspondente no B1
                   (casamento lexical TF-IDF).

Tudo o que sai daqui e SUGESTAO: as acoes exigem aprovacao humana, e o indice
mede a qualidade da descricao e a coerencia da hierarquia — nao a existencia
nem a eficacia dos processos.

Roda apenas com a biblioteca padrao. openpyxl e opcional (gera o .xlsx).

Uso:
    boox-chassi <pasta_ou_B1.csv> --out <dir> [--nivel-alvo N] [--sem-corpus]
                [--tipo <tipo>] [--atividades "a|b"] [--tipos-fundo "a|b"]
    python -m boox.chassi <pasta_ou_B1.csv> --out <dir>
"""
import argparse
import csv
import datetime
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

# ---------------------------------------------------------------------------
# Constantes do indice
# ---------------------------------------------------------------------------
PESO_ESTRUTURA = 0.25
PESO_PROFUNDIDADE = 0.10
PESO_GRADIENTE = 0.25
PESO_FORMA = 0.15
PESO_COBERTURA = 0.25
PESOS = {"estrutura": PESO_ESTRUTURA, "profundidade": PESO_PROFUNDIDADE,
         "gradiente": PESO_GRADIENTE, "forma": PESO_FORMA, "cobertura": PESO_COBERTURA}

MAX_FILHOS = 12            # acima disso, sugerir quebrar o no
LIMIAR_GRADIENTE_FRACO = 0.60   # score_gradiente abaixo disso = gradiente fraco
LIMIAR_INFO_NULA = 0.50         # fracao de nos com informacao nula que gera alerta textual
N_PIORES_RAMOS = 10

STOPWORDS = frozenset("""
a o as os um uma uns umas de da do das dos em no na nos nas ao aos à às
e ou mas nem que se para por pelo pela pelos pelas com sem sob sobre entre ate
apos ante contra desde perante durante mediante conforme via
qual quais quando onde como porque pois assim entao porem contudo todavia
seu sua seus suas meu minha nosso nossa nossos nossas dele dela deles delas
este esta estes estas isto esse essa esses essas isso aquele aquela aqueles
aquelas aquilo ele ela eles elas lhe lhes
ser estar ter haver sao foi era sera seja sejam esta estao tem ha deve devem
pode podem fica ficam faz fazem
mais menos muito muita muitos muitas pouco pouca todo toda todos todas
cada outro outra outros outras mesmo mesma mesmos mesmas demais qualquer
quaisquer algum alguma alguns algumas nenhum nenhuma tal tais
tambem ja ainda apenas so bem nao sim etc caso tanto quanto onde
""".split())

# Palavras terminadas em -ar/-er/-ir que NAO sao verbos no infinitivo.
EXCECOES_VERBO = frozenset("""
lugar militar particular titular familiar similar popular regular auxiliar
escolar singular nuclear celular polar modular solar milhar linear angular
molecular secular vulgar pilar exemplar complementar preliminar elementar
parlamentar regulamentar disciplinar
poder dever prazer lazer mulher colher carater cadaver mister
dealer trader broker partner provider customer ledger server cluster
container player manager banker leader order master user
elixir nadir
""".split())

NOMINAIS = frozenset("""
gestao analise controle concessao cobranca abertura validacao monitoramento
consulta coleta captura compra venda oferta troca guarda custodia entrega
revisao emissao supervisao decisao inclusao exclusao admissao transmissao
conversao suspensao extensao expansao bloqueio registro envio suporte
apuracao conciliacao liquidacao formalizacao contratacao renovacao
""".split())

SUFIXOS_NOMINAIS = ("cao", "coes", "mento", "agem", "ncia", "ise")

MARCADORES_DETALHE_TOKENS = frozenset(
    "sistema planilha relatorio diario diaria semanal mensal trimestral sla prazo".split())
MARCADORES_DETALHE_FRASES = ("a cada", "dias uteis")

NAO_PROCESSO = {
    "sistema": "sistema",
    "diretoria": "unidade organizacional",
    "area": "unidade organizacional",
    "departamento": "unidade organizacional",
    "gerencia": "unidade organizacional",
    "superintendencia": "unidade organizacional",
    "comite": "orgao colegiado",
    "produto": "produto",
    "politica": "documento normativo",
    "norma": "documento normativo",
    "relatorio": "artefato",
    "planilha": "artefato",
}

DICA_NIVEL = {
    0: "P0 macroprocesso: substantivo amplo, sem detalhe operacional (ex.: 'Credito').",
    1: "P1 processo: substantivo ou acao nominal (ex.: 'Concessao de credito').",
    2: "P2 subprocesso: acao nominal com 2+ termos (ex.: 'Analise de credito PF').",
    3: "P3 atividade: acao nominal ou verbo no infinitivo, com 2+ termos (ex.: 'Analise de renda do proponente').",
    4: "P4 tarefa: verbo no infinitivo, 3+ termos, com detalhe operacional (sistema, prazo, frequencia) "
       "ou entrada/saida preenchidas (ex.: 'Conferir comprovante de renda no sistema em 2 dias uteis').",
}

FORMA_ESPERADA = {
    0: "substantivo sem detalhe",
    1: "substantivo ou acao_nominal",
    2: "acao_nominal (2+ termos)",
    3: "acao_nominal ou acao_verbal (2+ termos)",
    4: "acao_verbal (3+ termos) com detalhe ou entrada/saida",
}

ROTULO_PROBLEMA = {
    "id_duplicado": "id duplicado",
    "nivel_invalido": "nivel invalido ou ausente",
    "orfao": "parent_id inexistente (orfao)",
    "ciclo": "ciclo na hierarquia",
    "p0_com_pai": "P0 com pai",
    "sem_pai": "no P1-P4 sem pai",
    "salto_nivel": "salto de nivel (nivel do filho != nivel do pai + 1)",
    "filho_unico": "no com um unico filho (nivel possivelmente redundante)",
    "excesso_filhos": f"no com mais de {MAX_FILHOS} filhos (quebrar)",
    "ramo_raso": "folha acima do nivel alvo (ramo raso)",
    "nome_igual_pai": "nome identico ao do pai",
    "nome_duplicado_irmaos": "nome duplicado entre irmaos",
}

# Qual acao cada problema sugere; a primeira na ordem de prioridade vence.
PRIORIDADE_ACAO = ["revisar_tipo", "revisar_estrutura", "detalhar", "renomear", "ok"]
ACAO_ESTRUTURA = {
    "ramo_raso": "detalhar",
}
# Problemas que entram no score de estrutura. "ramo_raso" fica de fora (e medido
# pela dimensao Profundidade).
PROBLEMAS_SCORE_ESTRUTURA = frozenset({
    "orfao", "ciclo", "salto_nivel", "id_duplicado", "nivel_invalido", "p0_com_pai", "sem_pai",
    "filho_unico", "excesso_filhos", "nome_igual_pai", "nome_duplicado_irmaos",
})

# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------
def normalizar(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def tokens_brutos(s):
    return re.findall(r"[a-z0-9]+", normalizar(s))


def tokens_conteudo(s):
    return [t for t in tokens_brutos(s) if len(t) >= 3 and t not in STOPWORDS]


def termos(s):
    return set(tokens_conteudo(s))


def _preenchido(v):
    return v is not None and str(v).strip() != ""


def _texto_no(r):
    return " ".join(str(r.get(c) or "") for c in ("nome", "descricao", "entrada", "saida"))


def classificar_palavra(p):
    if p in NOMINAIS or p.endswith(SUFIXOS_NOMINAIS):
        return "acao_nominal"
    if p not in EXCECOES_VERBO and len(p) >= 4 and p.endswith(("ar", "er", "ir")):
        return "acao_verbal"
    return "substantivo"


def tem_detalhe(texto):
    norm = " ".join(tokens_brutos(texto))
    if MARCADORES_DETALHE_TOKENS & set(norm.split()):
        return True
    return any(re.search(r"\b" + f + r"\b", norm) for f in MARCADORES_DETALHE_FRASES)


def forma_compativel(nivel, forma, n_termos, detalhe, tem_es):
    if nivel == 0:
        return forma == "substantivo" and not detalhe
    if nivel == 1:
        return forma in ("substantivo", "acao_nominal")
    if nivel == 2:
        return forma == "acao_nominal" and n_termos >= 2
    if nivel == 3:
        return forma in ("acao_nominal", "acao_verbal") and n_termos >= 2
    return forma == "acao_verbal" and n_termos >= 3 and (detalhe or tem_es)


def _fmt(x, casas=3):
    return "n/a" if x is None else f"{x:.{casas}f}".replace(".", ",")


def _r(x):
    return None if x is None else round(x, 3)


def indice_ponderado(notas, pesos=None):
    """Media ponderada das notas; dimensoes n/a (None) saem e seu peso e
    redistribuido proporcionalmente entre as demais."""
    pesos = PESOS if pesos is None else pesos
    validas = {k: v for k, v in notas.items() if v is not None and k in pesos}
    soma_pesos = sum(pesos[k] for k in validas)
    if not soma_pesos:
        return None
    return sum(pesos[k] * v for k, v in validas.items()) / soma_pesos


def _mediana(v):
    v = sorted(v)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------
def _resolver_b1(caminho):
    if os.path.isdir(caminho):
        cand = os.path.join(caminho, "B1_processos.csv")
        if not os.path.exists(cand):
            raise FileNotFoundError(f"B1_processos.csv nao encontrado em {caminho}")
        return cand
    if not os.path.exists(caminho):
        raise FileNotFoundError(caminho)
    return caminho


def ler_b1(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f, delimiter=";")
        colunas = list(leitor.fieldnames or [])
        linhas = [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in leitor]
    for r in linhas:
        if not r.get("area_responsavel") and r.get("owner_area"):
            r["area_responsavel"] = r["owner_area"]
    return colunas, linhas


def _parse_nivel(v):
    m = re.fullmatch(r"[pP]?\s*(\d+)", str(v or "").strip())
    return int(m.group(1)) if m else None


def _textos_canonicos(pasta_b1):
    from boox.gap_regulatorio import _canonico_dir
    canon = _canonico_dir(pasta_b1)
    if not canon:
        return [], None
    arq = os.path.join(canon, "B_TESTES_canonico.csv")
    if not os.path.exists(arq):
        return [], None
    with open(arq, encoding="utf-8") as f:
        textos = [(t.get("titulo") or "") + " " + (t.get("descricao") or "")
                  for t in csv.DictReader(f, delimiter=";")]
    versao = None
    vf = os.path.join(canon, "VERSION")
    if os.path.exists(vf):
        with open(vf, encoding="utf-8") as f:
            versao = f.read().strip()
    return textos, versao

# ---------------------------------------------------------------------------
# Analise
# ---------------------------------------------------------------------------
def analisar_chassi(caminho_b1, nivel_alvo=4, usar_corpus_canonico=True,
                    tipo_instituicao=None, atividades=None, tipos_fundo=None):
    """tipo_instituicao/atividades/tipos_fundo filtram os testes aplicaveis da
    dimensao de cobertura (None = sem filtro; sem tipo = todos os testes)."""
    arq = _resolver_b1(caminho_b1)
    colunas, linhas = ler_b1(arq)
    total = len(linhas)

    # ---- indices basicos ---------------------------------------------------
    ids = [r.get("id", "") for r in linhas]
    cont_ids = Counter(ids)
    por_id = {}
    for i, r in enumerate(linhas):
        por_id.setdefault(r.get("id", ""), i)   # primeira ocorrencia vale
    niveis = [_parse_nivel(r.get("nivel")) for r in linhas]
    pai_idx = []
    for r in linhas:
        p = r.get("parent_id", "")
        pai_idx.append(por_id.get(p) if p else None)
    filhos = defaultdict(list)
    for i, p in enumerate(pai_idx):
        if p is not None and por_id.get(ids[i]) == i:
            filhos[p].append(i)

    # ---- ciclos -------------------------------------------------------------
    em_ciclo = set()
    for i in range(total):
        vistos = []
        j = i
        while j is not None and j not in vistos:
            vistos.append(j)
            j = pai_idx[j]
        if j is not None and j == i:
            em_ciclo.add(i)

    def ancestrais(i):
        out, j, vistos = [], pai_idx[i], {i}
        while j is not None and j not in vistos:
            out.append(j)
            vistos.add(j)
            j = pai_idx[j]
        return out

    # ---- dimensao 1: estrutura ---------------------------------------------
    probs = [[] for _ in range(total)]
    for i, r in enumerate(linhas):
        nv = niveis[i]
        p_raw = r.get("parent_id", "")
        if cont_ids[ids[i]] > 1:
            probs[i].append("id_duplicado")
        if nv is None:
            probs[i].append("nivel_invalido")
        if p_raw and p_raw not in por_id:
            probs[i].append("orfao")
        if i in em_ciclo:
            probs[i].append("ciclo")
        if nv == 0 and p_raw:
            probs[i].append("p0_com_pai")
        if nv is not None and nv >= 1 and not p_raw:
            probs[i].append("sem_pai")
        p = pai_idx[i]
        if p is not None and nv is not None and niveis[p] is not None and nv != niveis[p] + 1:
            probs[i].append("salto_nivel")
        nf = len(filhos.get(i, []))
        if nf == 1:
            probs[i].append("filho_unico")
        if nf > MAX_FILHOS:
            probs[i].append("excesso_filhos")
        if nf == 0 and nv is not None and nv < nivel_alvo:
            probs[i].append("ramo_raso")
        if p is not None and normalizar(r.get("nome")).strip() == normalizar(linhas[p].get("nome")).strip():
            probs[i].append("nome_igual_pai")
    irmaos = defaultdict(list)
    for i in range(total):
        chave = linhas[i].get("parent_id", "")
        irmaos[(chave, " ".join(tokens_brutos(linhas[i].get("nome"))))].append(i)
    for (_, nome), grupo in irmaos.items():
        if nome and len(grupo) > 1:
            for i in grupo:
                probs[i].append("nome_duplicado_irmaos")

    # ---- dimensao 2: gradiente ---------------------------------------------
    termos_no = [termos(_texto_no(r)) for r in linhas]
    docs = list(termos_no)
    canon_versao = None
    n_canon = 0
    if usar_corpus_canonico:
        textos_c, canon_versao = _textos_canonicos(os.path.dirname(os.path.abspath(arq)))
        n_canon = len(textos_c)
        docs.extend(termos(t) for t in textos_c)
    n_docs = len(docs)
    df = Counter()
    for d in docs:
        df.update(d)

    def info(t):
        return -math.log2((df[t] + 1) / (n_docs + 2))

    bits = [sum(info(t) for t in termos_no[i]) for i in range(total)]
    ganho = []
    for i in range(total):
        vistos = set()
        for a in ancestrais(i):
            vistos |= termos_no[a]
        ganho.append(sum(info(t) for t in termos_no[i] - vistos))

    info_nula = []
    for r in linhas:
        d = normalizar(r.get("descricao")).strip()
        info_nula.append(not d or " ".join(tokens_brutos(d)) == " ".join(tokens_brutos(r.get("nome"))))

    arestas = []
    aresta_ok_filho = {}
    for i in range(total):
        p = pai_idx[i]
        if p is None or i in em_ciclo or por_id.get(ids[i]) != i:
            continue
        ok = bits[i] >= bits[p] and ganho[i] > 0
        motivos = []
        if bits[i] < bits[p]:
            motivos.append("filho com menos bits que o pai")
        if ganho[i] <= 0:
            motivos.append("sem termos novos em relacao aos ancestrais")
        arestas.append({"pai": ids[p], "filho": ids[i], "bits_pai": _r(bits[p]),
                        "bits_filho": _r(bits[i]), "ganho_bits": _r(ganho[i]),
                        "ok": ok, "motivo": "; ".join(motivos)})
        aresta_ok_filho[i] = ok

    bits_por_nivel = defaultdict(list)
    for i in range(total):
        if niveis[i] is not None:
            bits_por_nivel[niveis[i]].append(bits[i])
    curva = [{"nivel": nv, "nos": len(v), "media_bits": _r(sum(v) / len(v)),
              "mediana_bits": _r(_mediana(v))} for nv, v in sorted(bits_por_nivel.items())]
    curva_crescente = all(curva[k + 1]["media_bits"] > curva[k]["media_bits"] for k in range(len(curva) - 1))
    niveis_presentes = [c["nivel"] for c in curva]
    niveis_faltando = [n for n in range(0, (max(niveis_presentes) if niveis_presentes else -1) + 1)
                       if n not in niveis_presentes]

    # ---- dimensao 3: forma --------------------------------------------------
    formas = []
    for i, r in enumerate(linhas):
        conteudo = tokens_conteudo(r.get("nome"))
        brutos = tokens_brutos(r.get("nome"))
        primeira = conteudo[0] if conteudo else ""
        forma = classificar_palavra(primeira) if primeira else "substantivo"
        n_termos = len(set(conteudo))
        detalhe = tem_detalhe(_texto_no(r))
        tem_es = _preenchido(r.get("entrada")) or _preenchido(r.get("saida"))
        nv = niveis[i]
        tipo_np = NAO_PROCESSO.get(brutos[0]) if brutos else None
        compat = (nv is not None and tipo_np is None
                  and forma_compativel(min(nv, 4), forma, n_termos, detalhe, tem_es))
        formas.append({"forma": forma, "primeira_palavra": primeira, "n_termos": n_termos,
                       "detalhe": detalhe, "entrada_saida": tem_es, "compativel": compat,
                       "nao_processo": tipo_np})

    # ---- consolidacao por no ------------------------------------------------
    nos = []
    for i, r in enumerate(linhas):
        nv = niveis[i]
        motivos, acoes = [], set()
        if formas[i]["nao_processo"]:
            acoes.add("revisar_tipo")
            motivos.append(f"possivel nao-processo ({formas[i]['nao_processo']})")
        for pr in probs[i]:
            acoes.add(ACAO_ESTRUTURA.get(pr, "revisar_estrutura"))
            motivos.append(ROTULO_PROBLEMA[pr])
        if aresta_ok_filho.get(i) is False:
            acoes.add("detalhar")
            motivos.append("nao acrescenta informacao ao pai (gradiente)")
        if info_nula[i]:
            acoes.add("detalhar")
            motivos.append("informacao nula (descricao vazia ou igual ao nome)")
        if not formas[i]["compativel"] and not formas[i]["nao_processo"]:
            acoes.add("renomear")
            motivos.append(f"forma '{formas[i]['forma']}' incompativel com o nivel")
        acao = next(a for a in PRIORIDADE_ACAO if a in acoes or a == "ok")
        nos.append({
            "idx": i, "id": ids[i], "nome": r.get("nome", ""), "nivel": nv,
            "parent_id": r.get("parent_id", ""), "nucleo": r.get("nucleo", ""),
            "problemas_estrutura": probs[i], "bits": _r(bits[i]), "ganho_bits": _r(ganho[i]),
            "aresta_ok": aresta_ok_filho.get(i), "informacao_nula": info_nula[i],
            "forma_detectada": formas[i]["forma"],
            "forma_esperada": FORMA_ESPERADA.get(min(nv, 4)) if nv is not None else "",
            "forma_compativel": formas[i]["compativel"], "nao_processo": formas[i]["nao_processo"],
            "detalhe_operacional": formas[i]["detalhe"],
            "acao": acao, "motivo": " | ".join(motivos),
            "dica_nivel": DICA_NIVEL.get(min(nv, 4), "") if nv is not None else "",
        })

    # ---- scores -------------------------------------------------------------
    def scores(conj, cobertura=None):
        conj = sorted(conj)
        n = len(conj)
        if not n:
            return None
        notas = {}
        notas["estrutura"] = 1 - sum(1 for i in conj if PROBLEMAS_SCORE_ESTRUTURA & set(probs[i])) / n
        folhas = [i for i in conj if not filhos.get(i) and niveis[i] is not None]
        notas["profundidade"] = (sum(min(niveis[i] / nivel_alvo, 1.0) for i in folhas) / len(folhas)
                                 if folhas and nivel_alvo > 0 else None)
        ars = [aresta_ok_filho[i] for i in conj if i in aresta_ok_filho]
        notas["gradiente"] = (0.5 * sum(ars) / len(ars)
                              + 0.5 * (1 - sum(1 for i in conj if info_nula[i]) / n)) if ars else None
        notas["forma"] = sum(1 for i in conj if formas[i]["compativel"]) / n
        if cobertura is not None:
            notas["cobertura"] = cobertura
        return {"nos": n, "arestas": len(ars), "folhas": len(folhas),
                **{k: _r(v) for k, v in notas.items()}, "indice": _r(indice_ponderado(notas))}

    # ---- dimensao 4: cobertura regulatoria (fase 3) --------------------------
    from boox.chassi_cobertura import analisar_cobertura
    from boox.gap_regulatorio import _canonico_dir
    cobertura = analisar_cobertura(linhas, niveis, _canonico_dir(os.path.dirname(os.path.abspath(arq))),
                                   tipo_instituicao=tipo_instituicao, atividades=atividades,
                                   tipos_fundo=tipos_fundo, nivel_alvo=nivel_alvo)
    score_cob = cobertura.pop("_score_bruto") if cobertura else None

    geral = scores(range(total), cobertura=score_cob) or {"nos": 0, "arestas": 0, "folhas": 0, "estrutura": None,
                                     "profundidade": None, "gradiente": None, "forma": None,
                                     "indice": None}
    geral["cobertura"] = _r(score_cob)

    def raiz(i):
        anc = ancestrais(i)
        return anc[-1] if anc else i

    grupos_p0 = defaultdict(list)
    for i in range(total):
        rz = raiz(i)
        chave = ids[rz] if (niveis[rz] == 0 and rz not in em_ciclo) else "(sem raiz P0)"
        grupos_p0[chave].append(i)
    por_p0 = []
    for chave in sorted(grupos_p0, key=lambda k: (k == "(sem raiz P0)", k)):
        s = scores(grupos_p0[chave])
        nome = linhas[por_id[chave]].get("nome", "") if chave in por_id else ""
        por_p0.append({"p0": chave, "nome": nome, **s})

    ramos = []
    for i in range(total):
        if niveis[i] == 1 and por_id.get(ids[i]) == i:
            sub = [i] + [j for j in range(total) if i in ancestrais(j)]
            s = scores(sub)
            ramos.append({"p1": ids[i], "nome": linhas[i].get("nome", ""), **s})
    ramos.sort(key=lambda x: (x["indice"], x["p1"]))

    n_info_nula = sum(info_nula)
    frac_info_nula = n_info_nula / total if total else 0.0
    gradiente_fraco = ((geral["gradiente"] is not None and geral["gradiente"] < LIMIAR_GRADIENTE_FRACO)
                       or not curva_crescente)
    alertas_gradiente = []
    if geral["gradiente"] is None:
        alertas_gradiente.append("gradiente n/a: nao ha arestas pai-filho para medir")
    elif geral["gradiente"] < LIMIAR_GRADIENTE_FRACO:
        alertas_gradiente.append(f"score de gradiente abaixo de {_fmt(LIMIAR_GRADIENTE_FRACO)}")
    if frac_info_nula >= LIMIAR_INFO_NULA:
        alertas_gradiente.append(f"{n_info_nula} de {total} nos com informacao nula (descricao vazia ou igual ao nome)")
    if not curva_crescente:
        alertas_gradiente.append("media de bits por nivel nao e estritamente crescente")
    if niveis_faltando:
        alertas_gradiente.append("niveis ausentes na curva: " + ", ".join(f"P{n}" for n in niveis_faltando))
    p0_info_nula = [n["id"] for n in nos if n["nivel"] == 0 and n["informacao_nula"]]
    if p0_info_nula:
        alertas_gradiente.append(f"P0 com informacao nula: {len(p0_info_nula)}")

    cont_probs = Counter(p for ps in probs for p in ps)
    cont_acoes = Counter(n["acao"] for n in nos)

    return {
        "arquivo": os.path.abspath(arq),
        "colunas_originais": colunas,
        "data_referencia": datetime.date.today().isoformat(),
        "nivel_alvo": nivel_alvo,
        "pesos": dict(PESOS),
        "corpus": {"docs": n_docs, "docs_b1": total, "docs_canonico": n_canon,
                   "usar_corpus_canonico": usar_corpus_canonico, "canonico_versao": canon_versao},
        "total_nos": total,
        "total_arestas": len(arestas),
        "total_folhas": geral["folhas"],
        "indice": geral["indice"],
        "score_estrutura": geral["estrutura"],
        "score_profundidade": geral["profundidade"],
        "score_gradiente": geral["gradiente"],
        "score_forma": geral["forma"],
        "score_cobertura": geral["cobertura"],
        "cobertura": cobertura,
        "por_p0": por_p0,
        "piores_ramos": ramos[:N_PIORES_RAMOS],
        "curva_bits": curva,
        "curva_crescente": curva_crescente,
        "niveis_faltando": niveis_faltando,
        "gradiente_fraco": gradiente_fraco,
        "alertas_gradiente": alertas_gradiente,
        "informacao_nula": [n["id"] for n in nos if n["informacao_nula"]],
        "arestas": arestas,
        "arestas_fracas": [a for a in arestas if not a["ok"]],
        "contagem_problemas": dict(sorted(cont_probs.items())),
        "contagem_acoes": {a: cont_acoes.get(a, 0) for a in PRIORIDADE_ACAO},
        "nao_processos": [{"id": n["id"], "nome": n["nome"], "tipo": n["nao_processo"]}
                          for n in nos if n["nao_processo"]],
        "nos": nos,
        "_linhas": linhas,
    }

# ---------------------------------------------------------------------------
# Saidas
# ---------------------------------------------------------------------------
AVISO = ("> **Aviso.** Este diagnostico e uma SUGESTAO automatizada. Toda acao listada "
         "(revisar estrutura, detalhar, renomear, revisar tipo) exige analise e aprovacao humana "
         "antes de alterar o B1. O indice mede a qualidade da descricao e a coerencia da hierarquia "
         "de processos — nao mede a existencia, a execucao nem a eficacia dos processos.")


def render_md(rel):
    L = []
    a = L.append
    a("# Diagnostico de chassi (B1)")
    a("")
    a(AVISO)
    a("")
    a(f"- Arquivo: `{os.path.basename(rel['arquivo'])}`")
    a(f"- Data de referencia: {rel['data_referencia']}")
    a(f"- Nos: {rel['total_nos']} · arestas pai-filho: {rel['total_arestas']} · folhas: {rel['total_folhas']} "
      f"· nivel alvo: P{rel['nivel_alvo']}")
    c = rel["corpus"]
    canon = (f"{c['docs_canonico']} testes canonicos (v{c['canonico_versao']})"
             if c["usar_corpus_canonico"] and c["docs_canonico"] else "sem corpus canonico")
    a(f"- Corpus de informacao: {c['docs']} documentos ({c['docs_b1']} nos do B1 + {canon})")
    a("")
    a(f"## Indice de qualidade do chassi: **{_fmt(rel['indice'])}**")
    a("")
    p = rel["pesos"]
    a("| Dimensao | Nota | Peso |")
    a("|---|---:|---:|")
    a(f"| Estrutura | {_fmt(rel['score_estrutura'])} | {_fmt(p['estrutura'], 2)} |")
    a(f"| Profundidade | {_fmt(rel['score_profundidade'])} | {_fmt(p['profundidade'], 2)} |")
    a(f"| Gradiente de informacao | {_fmt(rel['score_gradiente'])} | {_fmt(p['gradiente'], 2)} |")
    a(f"| Forma do texto por nivel | {_fmt(rel['score_forma'])} | {_fmt(p['forma'], 2)} |")
    a(f"| Cobertura regulatoria | {_fmt(rel['score_cobertura'])} | {_fmt(p['cobertura'], 2)} |")
    a("")
    a("Dimensoes n/a (sem objeto de medida) saem do indice e seu peso e redistribuido "
      "proporcionalmente entre as demais.")
    a("")
    a("O detalhamento por P0 e por ramo usa as quatro primeiras dimensoes (a cobertura e "
      "medida sobre a instituicao inteira).")
    a("")
    a("### Detalhamento por P0")
    a("")
    a("| P0 | Nome | Nos | Estrutura | Profundidade | Gradiente | Forma | Indice |")
    a("|---|---|---:|---:|---:|---:|---:|---:|")
    for x in rel["por_p0"]:
        a(f"| {x['p0']} | {x['nome']} | {x['nos']} | {_fmt(x['estrutura'])} | {_fmt(x['profundidade'])} | {_fmt(x['gradiente'])} | "
          f"{_fmt(x['forma'])} | {_fmt(x['indice'])} |")
    a("")
    from boox.chassi_cobertura import render_md_cobertura
    L.extend(render_md_cobertura(rel["cobertura"]))
    a("## Curva de bits por nivel")
    a("")
    a("| Nivel | Nos | Media de bits | Mediana de bits |")
    a("|---|---:|---:|---:|")
    for x in rel["curva_bits"]:
        a(f"| P{x['nivel']} | {x['nos']} | {_fmt(x['media_bits'])} | {_fmt(x['mediana_bits'])} |")
    a("")
    a("Curva estritamente crescente: **" + ("sim" if rel["curva_crescente"] else "NAO") + "**.")
    a("")
    a("Gradiente fraco (nota < " + _fmt(LIMIAR_GRADIENTE_FRACO, 2) + " ou curva nao crescente): **"
      + ("sim" if rel["gradiente_fraco"] else "nao") + "**.")
    if rel["alertas_gradiente"]:
        a("")
        a("Alertas de gradiente:")
        for x in rel["alertas_gradiente"]:
            a(f"- {x}")
    a("")
    a("## Piores ramos (P1)")
    a("")
    if rel["piores_ramos"]:
        a("| P1 | Nome | Nos | Estrutura | Profundidade | Gradiente | Forma | Indice |")
        a("|---|---|---:|---:|---:|---:|---:|---:|")
        for x in rel["piores_ramos"]:
            a(f"| {x['p1']} | {x['nome']} | {x['nos']} | {_fmt(x['estrutura'])} | {_fmt(x['profundidade'])} | {_fmt(x['gradiente'])} | "
              f"{_fmt(x['forma'])} | {_fmt(x['indice'])} |")
    else:
        a("_Nenhum P1 encontrado._")
    a("")
    a("## Acoes sugeridas")
    a("")
    a("| Acao | Nos |")
    a("|---|---:|")
    for k, v in rel["contagem_acoes"].items():
        a(f"| {k} | {v} |")
    a("")
    a("## Problemas")
    a("")
    a("### Estrutura")
    a("")
    algum = False
    for cod, rot in ROTULO_PROBLEMA.items():
        afetados = [n for n in rel["nos"] if cod in n["problemas_estrutura"]]
        if not afetados:
            continue
        algum = True
        a(f"- **{rot}** ({len(afetados)}): " + ", ".join(f"`{n['id']}`" for n in afetados))
    if not algum:
        a("_Nenhum._")
    a("")
    a("### Gradiente de informacao")
    a("")
    if rel["arestas_fracas"]:
        a("| Pai | Filho | Bits pai | Bits filho | Ganho | Motivo |")
        a("|---|---|---:|---:|---:|---|")
        for x in rel["arestas_fracas"]:
            a(f"| {x['pai']} | {x['filho']} | {_fmt(x['bits_pai'])} | {_fmt(x['bits_filho'])} | "
              f"{_fmt(x['ganho_bits'])} | {x['motivo']} |")
    else:
        a("_Todas as arestas acrescentam informacao._")
    a("")
    if rel["informacao_nula"]:
        a(f"Informacao nula (descricao vazia ou igual ao nome) em {len(rel['informacao_nula'])} no(s): "
          + ", ".join(f"`{x}`" for x in rel["informacao_nula"]))
        a("")
    a("### Forma do texto")
    a("")
    if rel["nao_processos"]:
        a("Possiveis nao-processos (revisar tipo):")
        for x in rel["nao_processos"]:
            a(f"- `{x['id']}` {x['nome']} — tipo indicado: {x['tipo']}")
        a("")
    inc = [n for n in rel["nos"] if not n["forma_compativel"] and not n["nao_processo"]]
    if inc:
        a("| Id | Nivel | Nome | Forma detectada | Forma esperada |")
        a("|---|---|---|---|---|")
        for n in inc:
            nv = "?" if n["nivel"] is None else f"P{n['nivel']}"
            a(f"| {n['id']} | {nv} | {n['nome']} | {n['forma_detectada']} | {n['forma_esperada']} |")
    else:
        a("_Todos os nomes tem a forma esperada para o nivel._")
    a("")
    a("---")
    a("_Gerado pelo diagnostico de chassi do BooX. Formulas em docs/chassi.md._")
    return "\n".join(L) + "\n"


COLUNAS_SUGESTAO = ["acao", "motivo", "bits", "ganho_bits", "forma_detectada", "forma_esperada", "dica_nivel"]
COLUNAS_COBERTURA = ["observacao", "pai_sugerido", "base_normativa", "n_testes", "n_alta",
                     "confianca", "chassi_ref_id"]


def linhas_sugeridas(rel):
    """Linhas do B1 com a acao sugerida + (fase 3) linhas acao=novo para os P2 de
    referencia ausentes ou parciais."""
    base = [c for c in rel["colunas_originais"] if c not in COLUNAS_SUGESTAO + COLUNAS_COBERTURA]
    for c in ("id", "nome", "nivel", "parent_id", "descricao"):
        if c not in base:
            base.append(c)
    cols = base + COLUNAS_SUGESTAO + COLUNAS_COBERTURA
    cob = rel.get("cobertura")
    sem_corr = set(cob["sem_correspondencia"]) if cob else set()
    from boox.chassi_cobertura import OBS_SEM_CORRESPONDENCIA
    out = []
    for n, r in zip(rel["nos"], rel["_linhas"]):
        linha = {c: r.get(c, "") for c in cols}
        linha.update({"acao": n["acao"], "motivo": n["motivo"],
                      "bits": f"{n['bits']:.3f}", "ganho_bits": f"{n['ganho_bits']:.3f}",
                      "forma_detectada": n["forma_detectada"], "forma_esperada": n["forma_esperada"],
                      "dica_nivel": n["dica_nivel"],
                      "observacao": OBS_SEM_CORRESPONDENCIA if n["id"] in sem_corr else ""})
        out.append(linha)
    for s in (cob["lacunas"] if cob else []):
        linha = {c: "" for c in cols}
        linha.update({"nome": s["nome"], "descricao": s["descricao"], "parent_id": s["parent_id"],
                      "nivel": "" if s["nivel"] is None else str(s["nivel"]),
                      "acao": "novo",
                      "motivo": f"P2 de referencia {s['status_ref']} (sim {s['sim']:.3f})",
                      "dica_nivel": DICA_NIVEL.get(min(s["nivel"], 4), "") if s["nivel"] is not None else "",
                      "pai_sugerido": s["pai_sugerido"], "base_normativa": s["base_normativa"],
                      "n_testes": str(s["n_testes"]), "n_alta": str(s["n_alta"]),
                      "confianca": s["confianca"], "chassi_ref_id": s["chassi_ref_id"]})
        out.append(linha)
    return cols, out


def csv_sugerido(rel):
    import io
    cols, out = linhas_sugeridas(rel)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, delimiter=";", lineterminator="\n")
    w.writeheader()
    w.writerows(out)
    return buf.getvalue()


def xlsx_sugerido(rel):
    """Bytes do B1_sugerido.xlsx, ou None se openpyxl nao estiver instalado."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        return None
    import io
    cols, out = linhas_sugeridas(rel)
    wb = Workbook()
    ws = wb.active
    ws.title = "B1_sugerido"
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for linha in out:
        ws.append([linha.get(c, "") for c in cols])
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def json_relatorio(rel):
    limpo = {k: v for k, v in rel.items() if not k.startswith("_")}
    limpo["nos"] = [{k: v for k, v in n.items() if k != "idx"} for n in rel["nos"]]
    return json.dumps(limpo, ensure_ascii=False, indent=2)


def gravar_saidas(rel, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    arquivos = {}
    for nome, conteudo in (("chassi_diagnostico.md", render_md(rel)),
                           ("chassi_diagnostico.json", json_relatorio(rel)),
                           ("B1_sugerido.csv", csv_sugerido(rel))):
        caminho = os.path.join(out_dir, nome)
        with open(caminho, "w", encoding="utf-8", newline="") as f:
            f.write(conteudo)
        arquivos[nome] = caminho
    x = xlsx_sugerido(rel)
    if x is not None:
        caminho = os.path.join(out_dir, "B1_sugerido.xlsx")
        with open(caminho, "wb") as f:
            f.write(x)
        arquivos["B1_sugerido.xlsx"] = caminho
    return arquivos


def main(argv=None):
    ap = argparse.ArgumentParser(prog="boox-chassi",
                                 description="Diagnostico de qualidade da hierarquia de processos (B1).")
    ap.add_argument("entrada", help="pasta da instancia ou caminho do B1_processos.csv")
    ap.add_argument("--out", required=True, help="pasta de saida")
    ap.add_argument("--nivel-alvo", type=int, default=4, help="nivel minimo esperado das folhas (padrao: 4)")
    ap.add_argument("--sem-corpus", action="store_true", help="nao usar os testes canonicos no corpus de informacao")
    ap.add_argument("--tipo", default=None, help="tipo de instituicao (filtra os testes da cobertura; padrao: todos)")
    ap.add_argument("--atividades", default=None, help='atividades exercidas, separadas por "|" (padrao: todas)')
    ap.add_argument("--tipos-fundo", default=None, help='tipos de fundo, separados por "|" (padrao: todos)')
    args = ap.parse_args(argv)

    def _lista(v):
        return None if v is None else [x for x in v.split("|") if x]
    try:
        rel = analisar_chassi(args.entrada, nivel_alvo=args.nivel_alvo,
                              usar_corpus_canonico=not args.sem_corpus,
                              tipo_instituicao=args.tipo, atividades=_lista(args.atividades),
                              tipos_fundo=_lista(args.tipos_fundo))
    except FileNotFoundError as e:
        print(f"ERRO: arquivo nao encontrado: {e}", file=sys.stderr)
        return 1
    arquivos = gravar_saidas(rel, args.out)
    print(f"Diagnostico de chassi gerado em: {args.out}")
    print(f"  Nos: {rel['total_nos']}  |  Arestas: {rel['total_arestas']}")
    def f3(x):
        return "n/a" if x is None else f"{x:.3f}"
    print(f"  Indice de qualidade do chassi: {f3(rel['indice'])}")
    print(f"    Estrutura: {f3(rel['score_estrutura'])}  Profundidade: {f3(rel['score_profundidade'])}  "
          f"Gradiente: {f3(rel['score_gradiente'])}  Forma: {f3(rel['score_forma'])}  "
          f"Cobertura: {f3(rel['score_cobertura'])}")
    cob = rel["cobertura"]
    if cob:
        cs = cob["contagem_status"]
        print(f"  Cobertura regulatoria: {cob['testes_aplicaveis']} testes aplicaveis | P2 cobertos {cs['coberto']}, "
              f"parciais {cs['parcial']}, ausentes {cs['ausente']} | lacunas {len(cob['lacunas'])}")
    for x in rel["por_p0"]:
        print(f"    {x['p0']:<16} indice {f3(x['indice'])}")
    print("  Acoes: " + ", ".join(f"{k}={v}" for k, v in rel["contagem_acoes"].items()))
    print("  Arquivos: " + ", ".join(sorted(arquivos)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
