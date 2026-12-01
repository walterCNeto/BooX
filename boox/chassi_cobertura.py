# -*- coding: utf-8 -*-
"""Diagnostico de chassi — fase 3: cobertura regulatoria.

Compara o B1 da instituicao com o chassi de referencia do canonico
(canonico/B_CHASSI_referencia.csv, niveis P0-P2) e mede quanto dos testes
canonicos aplicaveis cai em subprocessos (P2) de referencia que tem um no
correspondente no B1.

Casamento LEXICAL (TF-IDF + cosseno), sem semantica: um no do banco com
nome parecido "cobre" o P2 de referencia mesmo que o processo seja outro, e
um processo existente com vocabulario diferente fica "ausente". O chassi de
referencia traz o status de validacao de cada no (proposto ou ativo), refletido
no aviso do relatorio. Tudo e sugestao.

Apenas biblioteca padrao.
"""
import csv
import math
import os
import re
from collections import Counter, defaultdict

from boox.chassi import STOPWORDS, normalizar

# ---------------------------------------------------------------------------
# Constantes (editaveis)
# ---------------------------------------------------------------------------
TRUNCAR = 6                      # tokens truncados nos 6 primeiros caracteres
MIN_TOKEN = 3                    # tamanho minimo do token (antes de truncar)

LIMIAR_COBERTO = 0.20            # sim >= 0,20 e no do banco em P1+  -> coberto
LIMIAR_PARCIAL = 0.12            # sim >= 0,12 (ou >= 0,20 em P0)    -> parcial
LIMIAR_CONF_ALTA = 0.30
LIMIAR_CONF_MEDIA = 0.20

DOMINIO_MAX_P0 = 3               # ate 3 P0 de referencia por P0 do banco
DOMINIO_FRACAO_MAX = 0.6         # ... com score >= 0,6 x o maior
LIMIAR_DOMINIO_P1 = 0.25         # via P1: algum P1 do banco com sim >= 0,25 com algum P1 do dominio
                                 # (0,20 aceitava CH.RIS/CH.AUD por termos genericos; ver docs/chassi.md)
LIMIAR_PAI = 0.12                # pai sugerido abaixo do P0 exige sim >= 0,12 com o P1 de referencia
PESO_PARCIAL = 0.5               # peso de um teste em P2 parcial no score

# Sigla -> tokens acrescentados (ja na forma truncada).
SIGLAS = {
    "kyc": "conhec cliente identi qualif",
    "pld": "lavage dinhei",
    "ft": "terror",
    "lgpd": "privac dados pessoa",
    "si": "seguran inform",
    "ti": "tecnol",
    "alm": "liquid ativos passiv",
    "pcn": "contin negoci",
    "bia": "impact negoci",
    "coaf": "comuni suspei",
    "pep": "pessoa expost polit",
    "cyber": "cibern",
    "compliance": "confor",
}

OBS_SEM_CORRESPONDENCIA = "sem correspondencia no chassi de referencia"

_AVISO_LEXICAL = (
    "O casamento entre o B1 e a referencia e **lexical** (TF-IDF e "
    "cosseno sobre termos truncados): nomes parecidos podem casar processos diferentes e "
    "processos existentes descritos com outro vocabulario podem aparecer como ausentes. "
    "Lacunas e novos nos sugeridos exigem analise e aprovacao humana.")


def aviso_cobertura(status_ref):
    """Aviso do relatorio conforme o status dos nos do chassi de referencia."""
    st = set(status_ref or [])
    if st and st <= {"ativo"}:
        base = ("> **Aviso.** O chassi de referencia (canonico/B_CHASSI_referencia.csv) esta "
                "com status **ativo** (validado pelo responsavel). ")
    else:
        base = ("> **Aviso.** O chassi de referencia (canonico/B_CHASSI_referencia.csv) tem nos "
                "com status **proposto**, ainda nao validados. ")
    return base + _AVISO_LEXICAL


AVISO_COBERTURA = aviso_cobertura(["proposto"])  # compatibilidade


# ---------------------------------------------------------------------------
# Texto e vetores
# ---------------------------------------------------------------------------
def tokenizar(texto):
    out = []
    for t in re.findall(r"[a-z0-9]+", normalizar(texto)):
        if len(t) >= MIN_TOKEN and t not in STOPWORDS:
            out.append(t[:TRUNCAR])
        if t in SIGLAS:
            out.extend(x[:TRUNCAR] for x in SIGLAS[t].split())
    return out


def _idf(docs):
    """docs: lista de listas de tokens -> idf ln((N+1)/(df+1))."""
    n = len(docs)
    df = Counter()
    for d in docs:
        df.update(set(d))
    return {t: math.log((n + 1) / (c + 1)) for t, c in df.items()}, n


def vetor(tokens, idf, n_docs):
    tf = Counter(tokens)
    padrao = math.log(n_docs + 1)          # termo fora do corpus: df = 0
    v = {t: (1 + math.log(c)) * idf.get(t, padrao) for t, c in tf.items()}
    v = {t: x for t, x in v.items() if x > 0}
    norma = math.sqrt(sum(x * x for x in v.values()))
    return {t: x / norma for t, x in v.items()} if norma else {}


def cosseno(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def confianca(sim):
    if sim >= LIMIAR_CONF_ALTA:
        return "alta"
    if sim >= LIMIAR_CONF_MEDIA:
        return "media"
    return "baixa"


def status_p2(sim, nivel_banco):
    if sim >= LIMIAR_COBERTO and nivel_banco is not None and nivel_banco >= 1:
        return "coberto"
    if sim >= LIMIAR_COBERTO or (sim >= LIMIAR_PARCIAL and nivel_banco != 0):
        return "parcial"
    return "ausente"


# ---------------------------------------------------------------------------
# Leitura do canonico
# ---------------------------------------------------------------------------
def _ler(caminho):
    if not os.path.exists(caminho):
        return []
    with open(caminho, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=";"))


def carregar_referencia(canon_dir):
    """(nos_referencia, vinculo teste->chassi_id, testes) ou None se ausente."""
    if not canon_dir:
        return None
    ref = _ler(os.path.join(canon_dir, "B_CHASSI_referencia.csv"))
    if not ref:
        return None
    vinc = _ler(os.path.join(canon_dir, "B_CHASSI_vinculo_teste.csv"))
    testes = _ler(os.path.join(canon_dir, "B_TESTES_canonico.csv"))
    ref = [r for r in ref if r.get("status", "") != "deprecado"]
    return ref, vinc, testes


# ---------------------------------------------------------------------------
# Analise
# ---------------------------------------------------------------------------
def _arvore(itens, chave_id, chave_pai):
    """indices de pai, filhos, ancestrais e raiz para uma lista de dicts."""
    por_id = {}
    for i, r in enumerate(itens):
        por_id.setdefault(r[chave_id], i)
    pai = [por_id.get(r[chave_pai]) if r[chave_pai] else None for r in itens]
    filhos = defaultdict(list)
    for i, p in enumerate(pai):
        if p is not None:
            filhos[p].append(i)

    def ancestrais(i):
        out, j, vistos = [], pai[i], {i}
        while j is not None and j not in vistos:
            out.append(j)
            vistos.add(j)
            j = pai[j]
        return out
    anc = [ancestrais(i) for i in range(len(itens))]
    return por_id, pai, filhos, anc


def analisar_cobertura(linhas_b1, niveis_b1, canon_dir, tipo_instituicao=None,
                       atividades=None, tipos_fundo=None, hoje=None, nivel_alvo=4):
    """Retorna o dicionario de cobertura, ou None se o chassi de referencia nao existir.

    linhas_b1: linhas do B1 (dicts); niveis_b1: nivel inteiro (ou None) de cada linha.
    nivel_alvo: o pai sugerido de uma lacuna nunca tem nivel >= nivel_alvo."""
    carregado = carregar_referencia(canon_dir)
    if carregado is None:
        return None
    ref, vinc, testes = carregado
    from boox.gap_regulatorio import filtrar_aplicaveis

    # ---- testes aplicaveis ---------------------------------------------------
    filt = filtrar_aplicaveis(testes, tipo_instituicao, hoje, atividades, tipos_fundo)
    aplic = filt["aplicaveis"]
    chassi_do_teste = {}
    for v in vinc:
        chassi_do_teste.setdefault(v.get("teste_id", ""), v.get("chassi_id", ""))
    titulo_teste = {t["id"]: t.get("titulo", "") for t in testes}
    testes_do_no = defaultdict(list)            # todos os vinculados (texto)
    for v in vinc:
        testes_do_no[v.get("chassi_id", "")].append(v.get("teste_id", ""))
    aplic_do_no = defaultdict(list)             # so os aplicaveis (contagem)
    sem_vinculo = []
    for t in aplic:
        cid = chassi_do_teste.get(t["id"])
        if cid:
            aplic_do_no[cid].append(t)
        else:
            sem_vinculo.append(t["id"])

    # ---- arvores ---------------------------------------------------------------
    for r in ref:
        r["_nivel"] = int(r["nivel"]) if str(r.get("nivel", "")).strip().isdigit() else None
    r_por_id, r_pai, r_filhos, r_anc = _arvore(ref, "id", "parent_id")
    b_itens = [{"id": r.get("id", ""), "parent_id": r.get("parent_id", "")} for r in linhas_b1]
    b_por_id, b_pai, b_filhos, b_anc = _arvore(b_itens, "id", "parent_id")
    nb = len(linhas_b1)

    def r_proprio(i):
        r = ref[i]
        tits = " ".join(titulo_teste.get(t, "") for t in sorted(testes_do_no.get(r["id"], [])))
        return " ".join([r.get("nome", "")] * 2 + [r.get("descricao", ""),
                         r.get("termos_chave", "").replace("|", " "), tits])

    def b_proprio(i):
        r = linhas_b1[i]
        return " ".join([r.get("nome", "")] * 2 + [r.get("descricao", "")])

    r_tok = [tokenizar(r_proprio(i) + " " + " ".join(ref[a].get("nome", "") for a in r_anc[i]))
             for i in range(len(ref))]
    b_tok = [tokenizar(b_proprio(i) + " " + " ".join(linhas_b1[a].get("nome", "") for a in b_anc[i]))
             for i in range(nb)]

    def descendentes(filhos, i):
        out, pilha, vistos = [], [i], set()
        while pilha:
            j = pilha.pop()
            if j in vistos:
                continue
            vistos.add(j)
            out.append(j)
            pilha.extend(filhos.get(j, []))
        return sorted(out)

    r_p0 = [i for i in range(len(ref)) if ref[i]["_nivel"] == 0]
    b_p0 = [i for i in range(nb) if niveis_b1[i] == 0 and b_pai[i] is None]
    r_arv_tok = {i: tokenizar(" ".join(r_proprio(j) for j in descendentes(r_filhos, i))) for i in r_p0}
    b_arv_tok = {i: tokenizar(" ".join(b_proprio(j) for j in descendentes(b_filhos, i))) for i in b_p0}

    corpus = r_tok + b_tok + list(r_arv_tok.values()) + list(b_arv_tok.values())
    idf, n_docs = _idf(corpus)
    r_vec = [vetor(t, idf, n_docs) for t in r_tok]
    b_vec = [vetor(t, idf, n_docs) for t in b_tok]
    r_arv = {i: vetor(t, idf, n_docs) for i, t in r_arv_tok.items()}
    b_arv = {i: vetor(t, idf, n_docs) for i, t in b_arv_tok.items()}

    def raiz_ref(i):
        return r_anc[i][-1] if r_anc[i] else i

    def raiz_banco(i):
        return b_anc[i][-1] if b_anc[i] else i

    # ---- dominio: P0 do banco -> P0 de referencia aceitos -----------------------
    # via "arvore": ate DOMINIO_MAX_P0 com sim de arvore >= DOMINIO_FRACAO_MAX x o maior
    # via "p1": algum P1 descendente do P0 do banco com sim >= LIMIAR_DOMINIO_P1 com
    #           algum P1 de referencia do dominio
    r_p1_por_p0 = defaultdict(list)
    for i in range(len(ref)):
        if ref[i]["_nivel"] == 1 and r_pai[i] is not None:
            r_p1_por_p0[raiz_ref(i)].append(i)
    b_p1_por_p0 = defaultdict(list)
    for j in range(nb):
        if niveis_b1[j] == 1 and b_anc[j]:
            b_p1_por_p0[raiz_banco(j)].append(j)

    dominio = {}
    dominio_com_p1 = set()       # (P0 do banco, P0 de referencia) aceitos com evidencia P1
    dominios_out = []
    for bi in b_p0:
        sims = sorted(((cosseno(b_arv[bi], r_arv[ri]), ref[ri]["id"], ri) for ri in r_p0),
                      key=lambda x: (-x[0], x[1]))
        maior = sims[0][0] if sims else 0.0
        via_arvore = {x[2] for x in sims[:DOMINIO_MAX_P0] if maior > 0 and x[0] >= DOMINIO_FRACAO_MAX * maior}
        sim_arvore = {x[2]: x[0] for x in sims}
        via_p1 = {}
        for ri in r_p0:
            melhor = None
            for bj in b_p1_por_p0.get(bi, []):
                for rk in r_p1_por_p0.get(ri, []):
                    sp = cosseno(b_vec[bj], r_vec[rk])
                    chave = (-sp, linhas_b1[bj].get("id", ""), ref[rk]["id"])
                    if sp >= LIMIAR_DOMINIO_P1 and (melhor is None or chave < melhor[0]):
                        melhor = (chave, sp, bj, rk)
            if melhor:
                via_p1[ri] = melhor
        aceitos = sorted(via_arvore | set(via_p1), key=lambda ri: (-sim_arvore[ri], ref[ri]["id"]))
        dominio[bi] = set(aceitos)
        dominio_com_p1.update((bi, ri) for ri in via_p1)
        refs = []
        for ri in aceitos:
            vias = [v for v, ok in (("arvore", ri in via_arvore), ("p1", ri in via_p1)) if ok]
            item = {"p0_ref": ref[ri]["id"], "nome": ref[ri].get("nome", ""),
                    "sim": round(sim_arvore[ri], 3), "via": "+".join(vias)}
            if ri in via_p1:
                _, sp, bj, rk = via_p1[ri]
                item.update({"p1_banco": linhas_b1[bj].get("id", ""), "p1_ref": ref[rk]["id"],
                             "sim_p1": round(sp, 3)})
            refs.append(item)
        dominios_out.append({"p0_banco": linhas_b1[bi].get("id", ""),
                             "nome": linhas_b1[bi].get("nome", ""), "referencia": refs})

    # P0 de referencia -> nos do banco candidatos (cujo P0 aceita esse dominio)
    candidatos_por_rp0 = defaultdict(list)
    for j in range(nb):
        rz = raiz_banco(j)
        for ri in dominio.get(rz, ()):
            candidatos_por_rp0[ri].append(j)

    def melhor_no(vec, rp0):
        """(sim, idx) do no do banco mais similar entre os candidatos do dominio.
        Desempate: maior sim, nivel mais profundo, menor id."""
        cands = candidatos_por_rp0.get(rp0, [])
        if not cands:
            return 0.0, None
        sims = [(cosseno(vec, b_vec[j]), j) for j in cands]
        s, j = min(sims, key=lambda x: (-round(x[0], 12),
                                        -(niveis_b1[x[1]] if niveis_b1[x[1]] is not None else -1),
                                        linhas_b1[x[1]].get("id", "")))
        return s, j

    # ---- P2 de referencia ----------------------------------------------------------
    p2s = []
    for i in range(len(ref)):
        if ref[i]["_nivel"] != 2:
            continue
        ts = aplic_do_no.get(ref[i]["id"], [])
        if not ts:
            continue
        s, j = melhor_no(r_vec[i], raiz_ref(i))
        nv = niveis_b1[j] if j is not None else None
        st = status_p2(s, nv) if j is not None else "ausente"
        p1 = r_pai[i]
        p0 = raiz_ref(i)
        regs = Counter(t.get("regulador", "") or "?" for t in ts)
        p2s.append({
            "chassi_ref_id": ref[i]["id"], "nome": ref[i].get("nome", ""),
            "descricao": ref[i].get("descricao", ""),
            "p1_ref": ref[p1]["id"] if p1 is not None else "",
            "p1_nome": ref[p1].get("nome", "") if p1 is not None else "",
            "p0_ref": ref[p0]["id"], "p0_nome": ref[p0].get("nome", ""),
            "status": st, "sim": round(s, 3), "confianca": confianca(s),
            "no_banco": linhas_b1[j].get("id", "") if j is not None else "",
            "no_banco_nome": linhas_b1[j].get("nome", "") if j is not None else "",
            "no_banco_nivel": nv,
            "n_testes": len(ts),
            "n_alta": sum(1 for t in ts if t.get("criticidade") == "alta"),
            "reguladores": dict(sorted(regs.items())),
            "base_normativa": sorted({t.get("norma_id", "") for t in ts if t.get("norma_id")}),
            "_testes": ts, "_idx": i,
        })

    # ---- scores ----------------------------------------------------------------------
    peso_status = {"coberto": 1.0, "parcial": PESO_PARCIAL, "ausente": 0.0}
    n_aplic = len(aplic)
    soma = sum(peso_status[p["status"]] * p["n_testes"] for p in p2s)
    score = soma / n_aplic if n_aplic else None

    por_reg = defaultdict(lambda: {"total": 0, "coberto": 0, "parcial": 0, "ausente": 0})
    for p in p2s:
        for t in p["_testes"]:
            b = por_reg[t.get("regulador", "") or "?"]
            b["total"] += 1
            b[p["status"]] += 1
    for t in aplic:
        if t["id"] in sem_vinculo:
            b = por_reg[t.get("regulador", "") or "?"]
            b["total"] += 1
            b["ausente"] += 1
    por_regulador = []
    for reg in sorted(por_reg):
        b = por_reg[reg]
        por_regulador.append({"regulador": reg, **b,
                              "score": round((b["coberto"] + PESO_PARCIAL * b["parcial"]) / b["total"], 3)
                              if b["total"] else None})

    p1_grupo = defaultdict(list)
    for p in p2s:
        p1_grupo[p["p1_ref"]].append(p)
    por_p1 = []
    for p1_id in sorted(p1_grupo):
        g = p1_grupo[p1_id]
        tot = sum(p["n_testes"] for p in g)
        sc = sum(peso_status[p["status"]] * p["n_testes"] for p in g) / tot if tot else None
        por_p1.append({"p1_ref": p1_id, "nome": g[0]["p1_nome"], "p0_ref": g[0]["p0_ref"],
                       "p2": len(g), "n_testes": tot, "score": round(sc, 3) if sc is not None else None,
                       "assunto_ausente": all(p["status"] == "ausente" for p in g)})

    # ---- sugestoes -------------------------------------------------------------------
    sugestoes = []
    for p in p2s:
        if p["status"] == "coberto":
            continue
        i = p["_idx"]
        p1 = r_pai[i]
        alvo = p1 if p1 is not None else i
        rp0 = raiz_ref(i)
        p0_aceitam = [bi for bi in b_p0 if rp0 in dominio[bi]]
        j = None
        s_pai = None
        if p0_aceitam:
            # abaixo do P0: sim >= LIMIAR_PAI e nivel < nivel_alvo (o novo no nao passa do alvo)
            abaixo = [(cosseno(r_vec[alvo], b_vec[k]), k) for k in candidatos_por_rp0.get(rp0, [])
                      if niveis_b1[k] is not None and 1 <= niveis_b1[k] < nivel_alvo]
            abaixo = [x for x in abaixo if x[0] >= LIMIAR_PAI]
            if abaixo:
                s_pai, j = min(abaixo, key=lambda x: (-round(x[0], 12), -niveis_b1[x[1]],
                                                      linhas_b1[x[1]].get("id", "")))
            else:
                # senao: o P0 do banco do dominio com maior similaridade de arvore, entre os
                # que aceitaram o dominio com evidencia P1; dominio so pela arvore -> novo P0
                com_p1 = [bi for bi in p0_aceitam if (bi, rp0) in dominio_com_p1]
                if com_p1:
                    j = min(com_p1, key=lambda bi: (-cosseno(b_arv[bi], r_arv[rp0]),
                                                    linhas_b1[bi].get("id", "")))
                    s_pai = cosseno(r_vec[alvo], b_vec[j])
        if j is not None:
            pai_id = linhas_b1[j].get("id", "")
            pai_sug = pai_id
            nivel = (niveis_b1[j] + 1) if niveis_b1[j] is not None else None
        else:
            pai_id = ""
            pai_sug = f"novo P0: {p['p0_nome']}"
            nivel = 1
        sugestoes.append({
            "acao": "novo", "chassi_ref_id": p["chassi_ref_id"], "status_ref": p["status"],
            "nome": p["nome"], "descricao": p["descricao"], "parent_id": pai_id,
            "pai_sugerido": pai_sug, "nivel": nivel,
            "base_normativa": "|".join(p["base_normativa"]), "n_testes": p["n_testes"],
            "n_alta": p["n_alta"], "confianca": p["confianca"], "sim": p["sim"],
            "sim_pai": round(s_pai, 3) if s_pai is not None else None,
        })
    sugestoes.sort(key=lambda x: (x["status_ref"] != "ausente", -x["n_alta"], -x["n_testes"], x["chassi_ref_id"]))

    # ---- nos do banco sem correspondencia ----------------------------------------
    todos_p2 = [i for i in range(len(ref)) if ref[i]["_nivel"] == 2]
    sem_corresp = []
    for j in range(nb):
        mx = max((cosseno(b_vec[j], r_vec[i]) for i in todos_p2), default=0.0)
        if mx < LIMIAR_PARCIAL:
            sem_corresp.append(linhas_b1[j].get("id", ""))

    cont = Counter(p["status"] for p in p2s)
    conf = Counter(p["confianca"] for p in p2s if p["status"] != "ausente")
    p2_limpos = [{k: v for k, v in p.items() if not k.startswith("_")} for p in p2s]
    return {
        "score_cobertura": round(score, 3) if score is not None else None,
        "_score_bruto": score,
        "tipo_instituicao": tipo_instituicao,
        "atividades": sorted(atividades) if atividades is not None else None,
        "tipos_fundo": sorted(tipos_fundo) if tipos_fundo is not None else None,
        "testes_aplicaveis": n_aplic,
        "testes_sem_vinculo": sem_vinculo,
        "referencia_nos": len(ref),
        "referencia_status": sorted({r.get("status", "") for r in ref}),
        "p2_avaliados": len(p2s),
        "contagem_status": {k: cont.get(k, 0) for k in ("coberto", "parcial", "ausente")},
        "contagem_confianca": {k: conf.get(k, 0) for k in ("alta", "media", "baixa")},
        "testes_por_status": {k: sum(p["n_testes"] for p in p2s if p["status"] == k)
                              for k in ("coberto", "parcial", "ausente")},
        "limiares": {"coberto": LIMIAR_COBERTO, "parcial": LIMIAR_PARCIAL,
                     "conf_alta": LIMIAR_CONF_ALTA, "conf_media": LIMIAR_CONF_MEDIA,
                     "dominio_max_p0": DOMINIO_MAX_P0, "dominio_fracao_max": DOMINIO_FRACAO_MAX,
                     "dominio_p1": LIMIAR_DOMINIO_P1, "pai": LIMIAR_PAI, "nivel_alvo": nivel_alvo},
        "dominios": dominios_out,
        "por_regulador": por_regulador,
        "por_p1": por_p1,
        "assuntos_ausentes": [x for x in por_p1 if x["assunto_ausente"]],
        "p2": p2_limpos,
        "lacunas": sugestoes,
        "sem_correspondencia": sem_corresp,
    }


# ---------------------------------------------------------------------------
# Saida (.md)
# ---------------------------------------------------------------------------
def _f(x, casas=3):
    return "n/a" if x is None else f"{x:.{casas}f}".replace(".", ",")


def render_md_cobertura(cob):
    """Linhas markdown da secao 'Cobertura regulatoria'."""
    L = ["## Cobertura regulatoria", ""]
    if cob is None:
        L += ["_n/a: chassi de referencia (canonico/B_CHASSI_referencia.csv) nao encontrado; "
              "o peso da dimensao foi redistribuido._", ""]
        return L
    L += [aviso_cobertura(cob.get("referencia_status")), ""]
    tipo = cob["tipo_instituicao"] or "(todos os tipos)"
    ats = ", ".join(cob["atividades"]) if cob["atividades"] else "todas"
    tfs = ", ".join(cob["tipos_fundo"]) if cob["tipos_fundo"] else "todos"
    L.append(f"- Tipo de instituicao: **{tipo}** · atividades: {ats} · tipos de fundo: {tfs}")
    L.append(f"- Testes canonicos aplicaveis: {cob['testes_aplicaveis']} · P2 de referencia avaliados "
             f"(com teste aplicavel): {cob['p2_avaliados']}")
    cs, ts = cob["contagem_status"], cob["testes_por_status"]
    L.append(f"- P2 cobertos: {cs['coberto']} ({ts['coberto']} testes) · parciais: {cs['parcial']} "
             f"({ts['parcial']} testes) · ausentes: {cs['ausente']} ({ts['ausente']} testes)")
    cf = cob["contagem_confianca"]
    L.append(f"- Confianca do casamento (P2 cobertos e parciais): alta {cf['alta']} · media {cf['media']} "
             f"· baixa {cf['baixa']}")
    if cob["testes_sem_vinculo"]:
        L.append(f"- Testes aplicaveis sem vinculo no chassi de referencia (contados como ausentes): "
                 f"{len(cob['testes_sem_vinculo'])}")
    L.append("")
    L.append(f"**Nota de cobertura: {_f(cob['score_cobertura'])}** = (testes em P2 cobertos + "
             f"{_f(PESO_PARCIAL, 1)} x testes em P2 parciais) / testes aplicaveis.")
    L.append("")
    L.append("### Por regulador")
    L.append("")
    L.append("| Regulador | Testes | Em P2 coberto | Em P2 parcial | Em P2 ausente | Nota |")
    L.append("|---|---:|---:|---:|---:|---:|")
    for x in cob["por_regulador"]:
        L.append(f"| {x['regulador']} | {x['total']} | {x['coberto']} | {x['parcial']} | {x['ausente']} "
                 f"| {_f(x['score'])} |")
    L.append("")
    L.append("### Dominio (P0 do banco -> P0 de referencia)")
    L.append("")
    for d in cob["dominios"]:
        refs = ", ".join(f"{r['p0_ref']} ({_f(r['sim'])}, via {r['via']}"
                         + (f": {r['p1_banco']} ~ {r['p1_ref']} {_f(r['sim_p1'])}" if "p1_banco" in r else "")
                         + ")" for r in d["referencia"]) or "_nenhum_"
        L.append(f"- `{d['p0_banco']}` {d['nome']}: {refs}")
    L.append("")
    L.append(f"### Assuntos ausentes (P1 de referencia com todos os P2 ausentes) — {len(cob['assuntos_ausentes'])}")
    L.append("")
    if cob["assuntos_ausentes"]:
        L.append("| P1 de referencia | Nome | P2 | Testes |")
        L.append("|---|---|---:|---:|")
        for x in cob["assuntos_ausentes"]:
            L.append(f"| {x['p1_ref']} | {x['nome']} | {x['p2']} | {x['n_testes']} |")
    else:
        L.append("_Nenhum._")
    L.append("")
    altas = sorted((p for p in cob["p2"] if p["status"] == "ausente" and p["n_alta"] > 0),
                   key=lambda p: (-p["n_alta"], -p["n_testes"], p["chassi_ref_id"]))
    L.append(f"### P2 ausentes com testes de criticidade alta — {len(altas)}")
    L.append("")
    if altas:
        L.append("| P2 de referencia | Nome | Testes | Alta | Base normativa |")
        L.append("|---|---|---:|---:|---|")
        for p in altas:
            L.append(f"| {p['chassi_ref_id']} | {p['nome']} | {p['n_testes']} | {p['n_alta']} | "
                     f"{', '.join(p['base_normativa'])} |")
    else:
        L.append("_Nenhum._")
    L.append("")
    L.append("### Casamento por P2 de referencia")
    L.append("")
    L.append("| P2 de referencia | Status | Sim | Confianca | No do banco | Testes |")
    L.append("|---|---|---:|---|---|---:|")
    for p in cob["p2"]:
        no = f"{p['no_banco']} ({p['no_banco_nome']})" if p["no_banco"] else "—"
        L.append(f"| {p['chassi_ref_id']} | {p['status']} | {_f(p['sim'])} | {p['confianca']} | {no} | "
                 f"{p['n_testes']} |")
    L.append("")
    L.append(f"Lacunas (novos nos sugeridos no `B1_sugerido`, `acao=novo`): {len(cob['lacunas'])}.")
    if cob["sem_correspondencia"]:
        L.append("")
        L.append(f"Nos do banco {OBS_SEM_CORRESPONDENCIA} (sim < {_f(LIMIAR_PARCIAL, 2)} com todos os P2): "
                 + ", ".join(f"`{x}`" for x in cob["sem_correspondencia"]))
    L.append("")
    return L
