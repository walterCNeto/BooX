# -*- coding: utf-8 -*-
"""Relatorio em formato de artigo (LaTeX/PDF) do diagnostico de chassi.

Um unico relatorio que se adapta ao que foi carregado e escolhido:

  - modo "chassi": so o B1 (estrutura, profundidade, gradiente, forma);
  - modo "chassi_cobertura": B1 + chassi de referencia do canonico
    (acrescenta a cobertura regulatoria; o perfil regulatorio filtra os testes);
  - modo "integrada": instancia completa (B1, vinculos processo x risco,
    controles e execucoes de testes): acrescenta o mapa 20-box, o gap
    regulatorio e uma conclusao que cruza as tres leituras.

O motor gera o .tex apenas com a biblioteca padrao. O PDF depende de um
compilador LaTeX (pdflatex ou tectonic) no PATH; sem ele, entrega-se o .tex.

Uso:
    boox-relatorio <pasta_ou_B1.csv> --out <dir> [--tipo <tipo>]
                   [--atividades "a|b"] [--tipos-fundo "a|b"]
                   [--instituicao "Nome"] [--nivel-alvo N] [--modo auto|chassi|integrada]
"""
import argparse
import csv
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

from boox import chassi as chassi_mod

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
FAIXAS = [  # (limite inferior, rotulo, leitura)
    (0.850, "robusto", "a hierarquia de processos está bem construída, descrita com informação "
                       "crescente e aderente ao que a regulação aplicável pressupõe"),
    (0.700, "adequado com ressalvas", "a base é utilizável, mas há fragilidades localizadas que "
                                      "convém tratar antes de apoiar decisões de risco"),
    (0.500, "frágil", "o chassi sustenta apenas parcialmente o mapeamento de riscos e controles, "
                      "e as fragilidades afetam a leitura do ambiente de controles"),
    (0.000, "insuficiente", "o chassi ainda não oferece base confiável para o mapeamento de riscos, "
                            "controles e exigências regulatórias"),
]
LIMIAR_DIM_FRACA = 0.600
MAX_LINHAS_APENDICE = 250
BOOKS_INTEGRADA = ("B6_vinculo_processo_risco.csv", "B5_controles.csv", "B_TESTES_execucao.csv")

NOMES_DIM = {
    "estrutura": "Estrutura", "profundidade": "Profundidade", "gradiente": "Gradiente de informação",
    "forma": "Forma do texto", "cobertura": "Cobertura regulatória",
}


# ---------------------------------------------------------------------------
# Utilitarios
# ---------------------------------------------------------------------------
_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
        "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def esc(s):
    """Escapa texto para LaTeX."""
    if s is None:
        return ""
    return "".join(_ESC.get(c, c) for c in str(s))


def num(x, casas=3):
    """Numero com virgula decimal e tres casas (n/a para None)."""
    if x is None:
        return "n/a"
    return f"{x:.{casas}f}".replace(".", ",")


def pct(x, casas=3):
    return "n/a" if x is None else num(100.0 * x, casas) + r"\%"


def faixa(indice):
    for lim, rot, leit in FAIXAS:
        if indice is not None and indice >= lim:
            return rot, leit
    return FAIXAS[-1][1], FAIXAS[-1][2]


def _versao_pacote():
    try:
        from boox import __version__
        return __version__
    except Exception:  # pragma: no cover
        return "?"


def _pasta(caminho):
    return caminho if os.path.isdir(caminho) else os.path.dirname(os.path.abspath(caminho))


def _ler_csv(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def detectar_modo(caminho):
    """'integrada' se a pasta traz os Books do 20-box e do gap; senao 'chassi'."""
    pasta = _pasta(caminho)
    if os.path.isdir(caminho) and all(os.path.exists(os.path.join(pasta, b)) for b in BOOKS_INTEGRADA):
        return "integrada"
    return "chassi"


def descrever_escopo(caminho, tipo_instituicao=None, modo="auto"):
    """Frase curta com o que o relatorio vai conter (para exibir antes do download)."""
    m = detectar_modo(caminho) if modo == "auto" else modo
    partes = ["estrutura, profundidade, gradiente de informação e forma do texto do chassi",
              "cobertura regulatória contra o chassi de referência"
              + (f" (perfil: {tipo_instituicao})" if tipo_instituicao else " (sem perfil: todos os testes)")]
    if m == "integrada":
        partes += ["mapa 20-box do ambiente de controles", "gap regulatório",
                   "conclusão integrada"]
    rotulo = "Avaliação integrada" if m == "integrada" else "Diagnóstico de chassi"
    return rotulo, partes


# ---------------------------------------------------------------------------
# Contexto
# ---------------------------------------------------------------------------
def montar_contexto(caminho, tipo_instituicao=None, atividades=None, tipos_fundo=None,
                    nivel_alvo=4, instituicao=None, modo="auto", hoje=None):
    """Roda as analises necessarias e devolve o contexto do relatorio."""
    hoje = hoje or datetime.date.today().isoformat()
    rel = chassi_mod.analisar_chassi(caminho, nivel_alvo=nivel_alvo, usar_corpus_canonico=True,
                                     tipo_instituicao=tipo_instituicao, atividades=atividades,
                                     tipos_fundo=tipos_fundo)
    m = detectar_modo(caminho) if modo == "auto" else modo
    if m == "integrada" and detectar_modo(caminho) != "integrada":
        m = "chassi"  # nao ha Books para integrar
    if m == "chassi" and rel.get("cobertura"):
        m = "chassi_cobertura"
    ctx = {"modo": m, "chassi": rel, "tipo_instituicao": tipo_instituicao,
           "atividades": atividades, "tipos_fundo": tipos_fundo, "hoje": hoje,
           "instituicao": instituicao or _nome_instituicao(caminho),
           "versao_pacote": _versao_pacote(), "nivel_alvo": nivel_alvo,
           "gap": None, "pares": None, "alertas": None, "cruzamento": None}
    if m == "integrada":
        from boox import gap_regulatorio
        from boox.compute import carregar
        pasta = _pasta(caminho)
        inst = carregar(pasta)
        ctx["pares"] = inst.computar()
        ctx["alertas"] = inst.alertas_descobertura()
        ctx["gap"] = gap_regulatorio.analisar(pasta, tipo_instituicao, hoje,
                                              atividades=atividades, tipos_fundo=tipos_fundo)
        ctx["cruzamento"] = _cruzar(rel, ctx["gap"], pasta)
    return ctx


def _nome_instituicao(caminho):
    pasta = _pasta(caminho)
    readme = os.path.join(pasta, "README.md")
    if os.path.exists(readme):  # "# Nome da Instituicao — ..." na primeira linha
        with open(readme, encoding="utf-8") as f:
            l1 = f.readline().strip()
        if l1.startswith("#"):
            nome = l1.lstrip("#").split("—")[0].split(" - ")[0].strip()
            if nome:
                return nome
    nome = os.path.basename(os.path.normpath(pasta)).replace("_", " ").strip()
    return nome.title() if nome else "Instituicao"


def _vinculo_teste_p2(pasta):
    from boox import gap_regulatorio
    p = os.path.join(gap_regulatorio._canonico_dir(pasta), "B_CHASSI_vinculo_teste.csv")
    if not os.path.exists(p):
        return {}
    return {r["teste_id"]: r["chassi_id"] for r in _ler_csv(p)}


def _cruzar(rel, gap, pasta):
    """Cruza o status dos P2 de referencia (chassi) com o estado dos testes (gap)."""
    cob = rel.get("cobertura")
    if not cob:
        return None
    st_p2 = {p["chassi_ref_id"]: p["status"] for p in cob["p2"]}
    t2p = _vinculo_teste_p2(pasta)
    sem_exec = [r for r in gap["requisitos_nao_atendidos"] if r["estado"] == "sem_execucao"]
    c = Counter()
    alta = Counter()
    for r in sem_exec:
        s = st_p2.get(t2p.get(r["teste_id"]), "sem_referencia")
        c[s] += 1
        if r.get("criticidade") == "alta":
            alta[s] += 1
    nc = [r for r in gap["requisitos_nao_atendidos"] if r["estado"] in ("nao_conforme", "parcial")]
    c_nc = Counter(st_p2.get(t2p.get(r["teste_id"]), "sem_referencia") for r in nc)
    return {"sem_execucao_total": len(sem_exec), "sem_execucao_por_status_p2": dict(c),
            "sem_execucao_alta_por_status_p2": dict(alta), "falhas_total": len(nc),
            "falhas_por_status_p2": dict(c_nc)}


# ---------------------------------------------------------------------------
# Texto fixo: referencial e metodologia
# ---------------------------------------------------------------------------
PREAMBULO = r"""\documentclass[11pt,a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\IfFileExists{brazil.ldf}{\usepackage[brazil]{babel}}{%
  \renewcommand{\abstractname}{Resumo}\renewcommand{\refname}{Refer\^encias}%
  \renewcommand{\tablename}{Tabela}\renewcommand{\figurename}{Figura}%
  \renewcommand{\contentsname}{Sum\'ario}}
\usepackage{mathptmx}
\usepackage{amsmath}
\usepackage[a4paper,margin=2.5cm]{geometry}
\usepackage{booktabs,longtable,array,float}
\newcolumntype{P}[1]{>{\raggedright\arraybackslash}p{#1}}
\usepackage{microtype}
\usepackage[font=small,labelfont=bf]{caption}
\usepackage{pgfplots}
\pgfplotsset{compat=1.16}
\usepackage[hidelinks]{hyperref}
\setlength{\parskip}{0.4em}
\setlength{\parindent}{0pt}
\renewcommand{\arraystretch}{1.15}
\sloppy
"""

REFERENCIAL = r"""
\section{Referencial te\'orico e regulat\'orio}

\subsection{Arquitetura de processos}
A gest\~ao por processos descreve a organiza\c{c}\~ao como uma hierarquia que parte da cadeia
de valor e desce, n\'ivel a n\'ivel, at\'e as atividades executadas \cite{dumas2018,apqc}. Cada
n\'ivel responde a uma pergunta diferente: o macroprocesso diz \emph{o qu\^e} a institui\c{c}\~ao
entrega, o processo e o subprocesso dizem \emph{como} essa entrega se organiza, e a atividade
diz \emph{quem faz o qu\^e, com qual artefato e quando}. Uma hierarquia bem constru\'ida tem
tr\^es propriedades: integridade estrutural (cada n\'o tem um pai coerente e os n\'iveis
n\~ao saltam), profundidade suficiente para que riscos e controles se liguem a atividades
concretas e descri\c{c}\~oes que se tornam mais espec\'ificas \`a medida que se desce. Neste
relat\'orio, essa hierarquia \'e chamada de \emph{chassi}: \'e nela que se apoiam os riscos,
os controles, os testes e os apontamentos.

\subsection{Informa\c{c}\~ao e especificidade dos termos}
A no\c{c}\~ao de que cada n\'ivel deve ``dizer mais'' que o anterior \'e operacionalizada pela
teoria da informa\c{c}\~ao. A autoinforma\c{c}\~ao de um evento de probabilidade $p$ vale
$-\log_2 p$ bits \cite{shannon1948}: termos raros carregam mais informa\c{c}\~ao que termos
comuns. Na recupera\c{c}\~ao de informa\c{c}\~ao, a mesma ideia fundamenta a especificidade
de termos pela frequ\^encia inversa de documentos \cite{sparckjones1972} e a pondera\c{c}\~ao
TF-IDF \cite{salton1988,manning2008}. Um subprocesso descrito apenas com palavras gen\'ericas
(``gest\~ao'', ``controle'', ``processo'') tem pouca informa\c{c}\~ao; um que nomeia objeto,
sistema e gatilho tem mais.

\subsection{Controles internos e risco operacional}
O arcabou\c{c}o COSO \cite{coso2013} organiza o sistema de controles internos em ambiente de
controle, avalia\c{c}\~ao de riscos, atividades de controle, informa\c{c}\~ao e
comunica\c{c}\~ao e monitoramento. Os princ\'ipios do Comit\^e de Basileia para a gest\~ao do
risco operacional \cite{bcbs2021} pedem que a institui\c{c}\~ao identifique e avalie o risco
operacional inerente a seus produtos, atividades, processos e sistemas, o que pressup\~oe um
invent\'ario de processos confi\'avel. Os princ\'ipios de agrega\c{c}\~ao de dados de risco
\cite{bcbs239} refor\c{c}am a necessidade de taxonomias consistentes entre \'areas.

\subsection{Arcabou\c{c}o regulat\'orio brasileiro}
No Brasil, a Resolu\c{c}\~ao CMN n\textordmasculine{} 4.968/2021 \cite{cmn4968} disciplina os
sistemas de controles internos das institui\c{c}\~oes autorizadas pelo Banco Central, e a
Resolu\c{c}\~ao CMN n\textordmasculine{} 4.557/2017 \cite{cmn4557} a estrutura de gerenciamento de
riscos e de capital, incluindo a base de dados de perdas operacionais. A Resolu\c{c}\~ao CMN
n\textordmasculine{} 4.893/2021 \cite{cmn4893} trata da pol\'itica de seguran\c{c}a cibern\'etica e da
contrata\c{c}\~ao de servi\c{c}os de processamento e armazenamento de dados, e a Circular BCB
n\textordmasculine{} 3.978/2020 \cite{circ3978}, em conjunto com a Lei n\textordmasculine{} 9.613/1998
\cite{lei9613}, dos procedimentos de preven\c{c}\~ao \`a lavagem de dinheiro e ao financiamento
do terrorismo. No mercado de capitais, as resolu\c{c}\~oes da CVM sobre administra\c{c}\~ao de
carteiras \cite{cvm21}, adequa\c{c}\~ao de produtos ao perfil do cliente \cite{cvm30},
cust\'odia \cite{cvm32}, escritura\c{c}\~ao \cite{cvm33}, intermedia\c{c}\~ao \cite{cvm35},
coordena\c{c}\~ao de ofertas \cite{cvm161} e fundos de investimento \cite{cvm175}, assim como a
autorregula\c{c}\~ao da ANBIMA sobre suitability \cite{anbima2019}, definem processos m\'inimos
para cada atividade. Para supervisionadas da SUSEP, a Resolu\c{c}\~ao CNSP n\textordmasculine{}
416/2021 \cite{cnsp416} disciplina controles internos, gest\~ao de riscos e auditoria interna.
Cada uma dessas normas pressup\~oe que a institui\c{c}\~ao saiba \emph{em que processo} a
exig\^encia \'e atendida, e \'e essa liga\c{c}\~ao que o cat\'alogo can\^onico do BooX
explicita: cada teste regulat\'orio est\'a vinculado a um subprocesso de um chassi de
refer\^encia.
"""

BIBLIOGRAFIA = r"""
\begin{thebibliography}{99}\small
\bibitem{anbima2019} ANBIMA. \emph{Regras e Procedimentos de Suitability n\textordmasculine{} 01}. Rio de Janeiro: ANBIMA, 2019.
\bibitem{apqc} APQC. \emph{Process Classification Framework (PCF)}. Houston: American Productivity \& Quality Center.
\bibitem{bcbs239} BASEL COMMITTEE ON BANKING SUPERVISION. \emph{Principles for effective risk data aggregation and risk reporting}. Basileia: BIS, 2013.
\bibitem{bcbs2021} BASEL COMMITTEE ON BANKING SUPERVISION. \emph{Revisions to the principles for the sound management of operational risk}. Basileia: BIS, 2021.
\bibitem{circ3978} BANCO CENTRAL DO BRASIL. Circular n\textordmasculine{} 3.978, de 23 de janeiro de 2020.
\bibitem{lei9613} BRASIL. Lei n\textordmasculine{} 9.613, de 3 de mar\c{c}o de 1998.
\bibitem{cmn4557} CONSELHO MONET\'ARIO NACIONAL. Resolu\c{c}\~ao n\textordmasculine{} 4.557, de 23 de fevereiro de 2017.
\bibitem{cmn4893} CONSELHO MONET\'ARIO NACIONAL. Resolu\c{c}\~ao n\textordmasculine{} 4.893, de 26 de fevereiro de 2021.
\bibitem{cmn4968} CONSELHO MONET\'ARIO NACIONAL. Resolu\c{c}\~ao n\textordmasculine{} 4.968, de 25 de novembro de 2021.
\bibitem{cnsp416} CONSELHO NACIONAL DE SEGUROS PRIVADOS. Resolu\c{c}\~ao n\textordmasculine{} 416, de 20 de julho de 2021.
\bibitem{coso2013} COMMITTEE OF SPONSORING ORGANIZATIONS OF THE TREADWAY COMMISSION. \emph{Internal Control -- Integrated Framework}. COSO, 2013.
\bibitem{cvm21} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 21, de 25 de fevereiro de 2021.
\bibitem{cvm30} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 30, de 11 de maio de 2021.
\bibitem{cvm32} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 32, de 19 de maio de 2021.
\bibitem{cvm33} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 33, de 19 de maio de 2021.
\bibitem{cvm35} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 35, de 26 de maio de 2021.
\bibitem{cvm161} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 161, de 13 de julho de 2022.
\bibitem{cvm175} COMISS\~AO DE VALORES MOBILI\'ARIOS. Resolu\c{c}\~ao CVM n\textordmasculine{} 175, de 23 de dezembro de 2022.
\bibitem{dumas2018} DUMAS, M.; LA ROSA, M.; MENDLING, J.; REIJERS, H. A. \emph{Fundamentals of Business Process Management}. 2.\ ed. Berlim: Springer, 2018.
\bibitem{manning2008} MANNING, C. D.; RAGHAVAN, P.; SCH\"UTZE, H. \emph{Introduction to Information Retrieval}. Cambridge: Cambridge University Press, 2008.
\bibitem{salton1988} SALTON, G.; BUCKLEY, C. Term-weighting approaches in automatic text retrieval. \emph{Information Processing \& Management}, v.\ 24, n.\ 5, p.\ 513--523, 1988.
\bibitem{shannon1948} SHANNON, C. E. A mathematical theory of communication. \emph{Bell System Technical Journal}, v.\ 27, p.\ 379--423, 1948.
\bibitem{sparckjones1972} SP\"ARCK JONES, K. A statistical interpretation of term specificity and its application in retrieval. \emph{Journal of Documentation}, v.\ 28, n.\ 1, p.\ 11--21, 1972.
\end{thebibliography}
"""


def _metodologia(ctx):
    rel = ctx["chassi"]
    p = rel["pesos"]
    cob_txt = ""
    if rel.get("cobertura"):
        lim = rel["cobertura"]["limiares"]
        cob_txt = rf"""
\paragraph{{Cobertura regulat\'oria.}} O B1 \'e comparado ao chassi de refer\^encia do
can\^onico (P0 a P2), no qual cada teste regulat\'orio est\'a vinculado a exatamente um
subprocesso (P2). Os testes aplic\'aveis s\~ao filtrados pelo perfil regulat\'orio (tipo de
institui\c{{c}}\~ao, atividades e tipos de fundo), pela vig\^encia e pelas equival\^encias entre
normas. O casamento entre os n\'os do B1 e os da refer\^encia \'e lexical: vetores TF-IDF
\cite{{salton1988}} sobre termos normalizados e truncados, enriquecidos com os nomes dos
ancestrais e com um dicion\'ario de siglas, comparados pelo cosseno. A busca \'e restrita aos
dom\'inios aceitos para cada P0 do banco (por similaridade da \'arvore ou por evid\^encia no
n\'ivel P1). Um P2 de refer\^encia \'e \emph{{coberto}} se a similaridade for de pelo menos
{num(lim['coberto'])} com um n\'o de n\'ivel P1 ou inferior, \emph{{parcial}} se for de pelo menos
{num(lim['parcial'])}, e \emph{{ausente}} nos demais casos. A nota \'e
\[ S_{{\text{{cob}}}} = \frac{{T_{{\text{{coberto}}}} + 0{{,}}5\,T_{{\text{{parcial}}}}}}{{T_{{\text{{aplic\'aveis}}}}}}, \]
em que $T$ conta os testes aplic\'aveis vinculados aos P2 em cada situa\c{{c}}\~ao. Para cada P2
ausente ou parcial, o relat\'orio sugere um n\'o novo, com o pai mais prov\'avel no B1, a base
normativa e o grau de confian\c{{c}}a do casamento.
"""
    return rf"""
\section{{Metodologia}}
O diagn\'ostico avalia o B1 (hierarquia de processos, n\'iveis P0 a P{rel['nivel_alvo']}) em cinco
dimens\~oes, cada uma com nota entre 0 e 1. O texto de cada n\'o \'e formado por nome,
descri\c{{c}}\~ao, entradas e sa\'idas, normalizado (min\'usculas, sem acentos, sem palavras
vazias).

\paragraph{{Estrutura.}} Verifica \'orf\~aos, ciclos, saltos de n\'ivel, identificadores e
n\'iveis inv\'alidos, n\'os com filho \'unico ou com mais de {chassi_mod.MAX_FILHOS} filhos e nomes repetidos.
$S_{{\text{{est}}}} = 1 - n_{{\text{{problema}}}}/n$.

\paragraph{{Profundidade.}} Mede se as folhas chegam ao n\'ivel alvo $L$:
$S_{{\text{{prof}}}} = \frac{{1}}{{F}}\sum_{{f}} \min(\ell_f / L, 1)$, sobre as $F$ folhas.

\paragraph{{Gradiente de informa\c{{c}}\~ao.}} Com $p(t) = (\mathrm{{df}}(t)+1)/(N+2)$ estimado no
corpus formado pelo B1 e pelos testes can\^onicos, cada termo vale $I(t) = -\log_2 p(t)$ bits
\cite{{shannon1948,sparckjones1972}}. Os bits de um n\'o somam $I(t)$ sobre seus termos, e o
ganho soma apenas os termos ausentes nos ancestrais. Uma aresta pai--filho \'e adequada se
o filho tem pelo menos tantos bits quanto o pai e ganho positivo. Com $a$ a fra\c{{c}}\~ao de
arestas adequadas e $z$ a fra\c{{c}}\~ao de n\'os com informa\c{{c}}\~ao nula (descri\c{{c}}\~ao
vazia ou igual ao nome), $S_{{\text{{grad}}}} = 0{{,}}5\,a + 0{{,}}5\,(1-z)$.

\paragraph{{Forma do texto.}} Classifica a primeira palavra de conte\'udo do nome em
substantivo, a\c{{c}}\~ao nominal ou verbo no infinitivo e verifica a forma esperada por
n\'ivel: substantivo no P0; substantivo ou a\c{{c}}\~ao nominal no P1; a\c{{c}}\~ao nominal com
objeto no P2; a\c{{c}}\~ao nominal ou verbal no P3; verbo, objeto e detalhe operacional (sistema,
artefato ou periodicidade) no P4. Nomes iniciados por termos como ``sistema'', ``diretoria'' ou
``comit\^e'' s\~ao sinalizados como poss\'iveis n\~ao-processos.
{cob_txt}
\paragraph{{\'Indice.}} O \'indice do chassi \'e a m\'edia ponderada das notas, com pesos
{num(p['estrutura'],2)} (estrutura), {num(p['profundidade'],2)} (profundidade), {num(p['gradiente'],2)}
(gradiente), {num(p['forma'],2)} (forma) e {num(p['cobertura'],2)} (cobertura). Uma dimens\~ao sem
objeto de medida \'e tratada como n\~ao aplic\'avel e seu peso \'e redistribu\'ido. O \'indice
\'e classificado em quatro faixas: robusto (a partir de 0,850), adequado com ressalvas (de 0,700
a 0,850), fr\'agil (de 0,500 a 0,700) e insuficiente (abaixo de 0,500).
"""


# ---------------------------------------------------------------------------
# Secoes variaveis
# ---------------------------------------------------------------------------
def _notas(rel):
    d = {"estrutura": rel["score_estrutura"], "profundidade": rel["score_profundidade"],
         "gradiente": rel["score_gradiente"], "forma": rel["score_forma"],
         "cobertura": rel["score_cobertura"]}
    return {k: v for k, v in d.items() if v is not None}


def _diagnostico_dim(rel, dim):
    """Frase explicativa para uma dimensao fraca."""
    if dim == "estrutura":
        cp = {k: v for k, v in rel["contagem_problemas"].items() if k != "ramo_raso"}
        top = ", ".join(f"{esc(k.replace('_', ' '))} ({v})" for k, v in
                        sorted(cp.items(), key=lambda x: -x[1])[:3])
        return f"os problemas estruturais mais frequentes s\\~ao {top}" if top else \
            "h\\'a problemas de constru\\c{c}\\~ao da \\'arvore"
    if dim == "profundidade":
        rasos = rel["contagem_problemas"].get("ramo_raso", 0)
        return (f"{rasos} de {rel['total_folhas']} folhas param antes do n\\'ivel alvo "
                f"P{rel['nivel_alvo']}, o que impede ligar riscos e controles a atividades concretas")
    if dim == "gradiente":
        nulos = len(rel["informacao_nula"])
        return (f"{nulos} de {rel['total_nos']} n\\'os t\\^em informa\\c{{c}}\\~ao nula (descri\\c{{c}}\\~ao "
                f"vazia ou igual ao nome) e {len(rel['arestas_fracas'])} de {rel['total_arestas']} "
                f"arestas n\\~ao acrescentam informa\\c{{c}}\\~ao ao n\\'ivel superior")
    if dim == "forma":
        inc = sum(1 for n in rel["nos"] if not n["forma_compativel"])
        np_ = len(rel["nao_processos"])
        extra = f", dos quais {np_} parecem n\\~ao ser processos" if np_ else ""
        return f"{inc} de {rel['total_nos']} n\\'os n\\~ao t\\^em a forma textual esperada para o n\\'ivel{extra}"
    if dim == "cobertura":
        cob = rel["cobertura"]
        aus = [esc(a["nome"]) for a in cob["assuntos_ausentes"][:4]]
        regs = sorted((r for r in cob["por_regulador"] if r["score"] is not None),
                      key=lambda r: r["score"])
        pior = f"; o regulador com menor cobertura \\'e {esc(regs[0]['regulador'])} ({num(regs[0]['score'])})" if regs else ""
        return (f"{cob['contagem_status']['ausente']} subprocessos exigidos pela regula\\c{{c}}\\~ao "
                f"aplic\\'avel n\\~ao t\\^em correspondente no chassi"
                + (f", entre eles os assuntos {', '.join(aus)}" if aus else "") + pior)
    return ""


def _resumo(ctx):
    rel = ctx["chassi"]
    rot, _ = faixa(rel["indice"])
    notas = _notas(rel)
    fracas = sorted((k for k, v in notas.items() if v < LIMIAR_DIM_FRACA), key=lambda k: notas[k])
    melhor = max(notas, key=notas.get) if notas else None
    partes = [f"Este relat\\'orio avalia o chassi de processos de {esc(ctx['instituicao'])} "
              f"({rel['total_nos']} n\\'os em {len(rel['por_p0'])} macroprocessos). "
              f"O \\'indice do chassi \\'e {num(rel['indice'])}, na faixa \\emph{{{rot}}}."]
    if melhor:
        partes.append(f"A dimens\\~ao mais s\\'olida \\'e {NOMES_DIM[melhor].lower()} ({num(notas[melhor])}).")
    if fracas:
        partes.append("As fragilidades concentram-se em " + ", ".join(
            f"{NOMES_DIM[k].lower()} ({num(notas[k])})" for k in fracas) + ".")
    cob = rel.get("cobertura")
    if cob:
        partes.append(f"Dos {cob['testes_aplicaveis']} testes regulat\\'orios aplic\\'aveis, a cobertura "
                      f"pelo chassi \\'e {num(cob['score_cobertura'])}, com "
                      f"{len(cob['lacunas'])} n\\'os sugeridos para inclus\\~ao.")
    if ctx["modo"] == "integrada":
        g = ctx["gap"]
        nat = len(g["requisitos_nao_atendidos"])
        partes.append(f"Na avalia\\c{{c}}\\~ao integrada, {nat} dos {g['testes_aplicaveis']} requisitos "
                      f"aplic\\'aveis n\\~ao est\\~ao atendidos pela evid\\^encia declarada.")
    return " ".join(partes)


def _introducao(ctx):
    rel = ctx["chassi"]
    rotulos = {"chassi": "diagn\\'ostico de chassi",
               "chassi_cobertura": "diagn\\'ostico de chassi com cobertura regulat\\'oria",
               "integrada": "avalia\\c{c}\\~ao integrada do chassi e do ambiente de controles"}
    perfil = esc(ctx["tipo_instituicao"]) if ctx["tipo_instituicao"] else \
        "n\\~ao informado (todos os testes do cat\\'alogo)"
    ativ = esc(", ".join(ctx["atividades"])) if ctx["atividades"] else "todas"
    fund = esc(", ".join(ctx["tipos_fundo"])) if ctx["tipos_fundo"] else "todos"
    corp = rel["corpus"]
    escopo = ""
    if ctx["modo"] == "integrada":
        escopo = (" Al\\'em do chassi, foram lidos os v\\'inculos entre processos e riscos, os controles "
                  "e as execu\\c{c}\\~oes de testes declaradas, o que permite cruzar a qualidade do chassi "
                  "com o ambiente de controles e com o gap regulat\\'orio.")
    return rf"""
\section{{Introdu\c{{c}}\~ao}}
Este documento apresenta o {rotulos[ctx['modo']]} de {esc(ctx['instituicao'])}, gerado pelo
BooX (pacote {esc(ctx['versao_pacote'])}, can\^onico {esc(corp.get('canonico_versao') or '?')}) em
{esc(ctx['hoje'])}. O objetivo \'e verificar se a hierarquia de processos (o \emph{{chassi}}) est\'a
completa, coerente e descrita com informa\c{{c}}\~ao crescente, e se cont\'em os processos que a
regula\c{{c}}\~ao aplic\'avel pressup\~oe.{escopo}

\begin{{center}}\small
\begin{{tabular}}{{ll}}\toprule
Institui\c{{c}}\~ao & {esc(ctx['instituicao'])} \\
Perfil regulat\'orio (tipo) & {perfil} \\
Atividades & {ativ} \\
Tipos de fundo & {fund} \\
N\'os / arestas / folhas & {rel['total_nos']} / {rel['total_arestas']} / {rel['total_folhas']} \\
N\'ivel alvo das folhas & P{rel['nivel_alvo']} \\
Corpus de informa\c{{c}}\~ao & {corp['docs']} documentos ({corp['docs_b1']} do B1, {corp['docs_canonico']} do can\^onico) \\
\bottomrule\end{{tabular}}
\end{{center}}

As se\c{{c}}\~oes seguintes apresentam o referencial que fundamenta os crit\'erios, a
metodologia, os resultados, a discuss\~ao e as recomenda\c{{c}}\~oes. Todas as a\c{{c}}\~oes sugeridas
exigem an\'alise e aprova\c{{c}}\~ao humana.
"""


def _resultados_chassi(ctx):
    rel = ctx["chassi"]
    notas = _notas(rel)
    linhas = "\n".join(f"{NOMES_DIM[k]} & {num(rel['pesos'][k], 2)} & {num(v)} \\\\" for k, v in notas.items())
    p0 = "\n".join(f"{esc(r['p0'])} & {esc(r['nome'])} & {r['nos']} & {num(r['estrutura'])} & "
                   f"{num(r['profundidade'])} & {num(r['gradiente'])} & {num(r['forma'])} & "
                   f"{num(r['indice'])} \\\\" for r in rel["por_p0"])
    curva = rel["curva_bits"]
    coords = " ".join(f"({c['nivel']},{c['media_bits']:.3f})" for c in curva if c["media_bits"] is not None)
    coords_med = " ".join(f"({c['nivel']},{c['mediana_bits']:.3f})" for c in curva if c["mediana_bits"] is not None)
    tab_curva = "\n".join(f"P{c['nivel']} & {c['nos']} & {num(c['media_bits'])} & {num(c['mediana_bits'])} \\\\"
                          for c in curva)
    crescente = "\\'e estritamente crescente" if rel["curva_crescente"] else "\\textbf{n\\~ao} \\'e estritamente crescente"
    acoes = rel["contagem_acoes"]
    tab_acoes = " & ".join(str(acoes.get(a, 0)) for a in chassi_mod.PRIORIDADE_ACAO)
    cab_acoes = " & ".join(esc(a.replace("_", " ")) for a in chassi_mod.PRIORIDADE_ACAO)
    return rf"""
\section{{Resultados}}

\subsection{{Notas por dimens\~ao}}
\begin{{table}}[H]\centering\small
\caption{{Notas por dimens\~ao e \'indice do chassi}}
\begin{{tabular}}{{lrr}}\toprule
Dimens\~ao & Peso & Nota \\\midrule
{linhas}
\midrule
\textbf{{\'Indice do chassi}} & & \textbf{{{num(rel['indice'])}}} \\\bottomrule
\end{{tabular}}
\end{{table}}

\subsection{{Gradiente de informa\c{{c}}\~ao por n\'ivel}}
A m\'edia de bits por n\'ivel {crescente} do P0 ao n\'ivel mais profundo presente
(Figura~\ref{{fig:curva}} e Tabela~\ref{{tab:curva}}).

\begin{{figure}}[H]\centering
\begin{{tikzpicture}}
\begin{{axis}}[width=0.72\textwidth,height=5.2cm,xlabel={{N\'ivel}},ylabel={{Bits}},
 xtick={{{','.join(str(c['nivel']) for c in curva)}}},xticklabels={{{','.join('P' + str(c['nivel']) for c in curva)}}},
 legend pos=north west,legend style={{draw=none,font=\small}},ymin=0,grid=major,grid style={{gray!25}}]
\addplot[black,thick,mark=*] coordinates {{{coords}}};
\addplot[black,dashed,mark=o] coordinates {{{coords_med}}};
\legend{{M\'edia,Mediana}}
\end{{axis}}
\end{{tikzpicture}}
\caption{{Bits de informa\c{{c}}\~ao por n\'ivel do chassi}}\label{{fig:curva}}
\end{{figure}}

\begin{{table}}[H]\centering\small
\caption{{Curva de informa\c{{c}}\~ao por n\'ivel}}\label{{tab:curva}}
\begin{{tabular}}{{lrrr}}\toprule
N\'ivel & N\'os & M\'edia de bits & Mediana de bits \\\midrule
{tab_curva}
\bottomrule\end{{tabular}}
\end{{table}}

\subsection{{\'Indice por macroprocesso}}
\begin{{center}}\small
\begin{{longtable}}{{llrrrrrr}}
\caption{{\'Indice por P0 (sem a cobertura, medida para a institui\c{{c}}\~ao inteira)}}\\\toprule
P0 & Nome & N\'os & Estr. & Prof. & Grad. & Forma & \'Indice \\\midrule\endhead
{p0}
\bottomrule
\end{{longtable}}
\end{{center}}

\subsection{{A\c{{c}}\~oes sugeridas sobre o B1}}
\begin{{center}}\small
\begin{{tabular}}{{{'c' * len(chassi_mod.PRIORIDADE_ACAO)}}}\toprule
{cab_acoes} \\\midrule
{tab_acoes} \\\bottomrule
\end{{tabular}}
\end{{center}}
A lista completa por n\'o est\'a no Ap\^endice~\ref{{ap:nos}}.
"""


def _resultados_cobertura(ctx):
    cob = ctx["chassi"].get("cobertura")
    if not cob:
        return ""
    cs, ts = cob["contagem_status"], cob["testes_por_status"]
    regs = "\n".join(f"{esc(r['regulador'])} & {r['total']} & {r['coberto']} & {r['parcial']} & "
                     f"{r['ausente']} & {num(r['score'])} \\\\" for r in cob["por_regulador"])
    aus = "\n".join(f"{esc(a['p1_ref'])} & {esc(a['nome'])} & {a['n_testes']} \\\\"
                    for a in cob["assuntos_ausentes"])
    lac = cob["lacunas"][:12]
    tl = "\n".join(f"{esc(x['chassi_ref_id'])} & {esc(x['nome'])} & {esc(x['status_ref'])} & "
                   f"{x['n_testes']} / {x['n_alta']} & {esc(x['pai_sugerido'])} & {esc(x['confianca'])} \\\\"
                   for x in lac)
    st_ref = set(cob.get("referencia_status") or [])
    aviso_ref = ("O chassi de refer\\^encia est\\'a validado (status ativo) no can\\^onico."
                 if st_ref and st_ref <= {"ativo"} else
                 "O chassi de refer\\^encia ainda tem n\\'os com status proposto, n\\~ao validados.")
    return rf"""
\subsection{{Cobertura regulat\'oria}}
Foram considerados {cob['testes_aplicaveis']} testes aplic\'aveis, distribu\'idos em
{cob['p2_avaliados']} subprocessos (P2) do chassi de refer\^encia. {aviso_ref} A nota de
cobertura \'e {num(cob['score_cobertura'])}: {cs['coberto']} subprocessos cobertos
({ts['coberto']} testes), {cs['parcial']} parciais ({ts['parcial']} testes) e {cs['ausente']}
ausentes ({ts['ausente']} testes).

\begin{{table}}[H]\centering\small
\caption{{Cobertura por regulador (contagens de subprocessos)}}
\begin{{tabular}}{{lrrrrr}}\toprule
Regulador & P2 & Cobertos & Parciais & Ausentes & Nota \\\midrule
{regs}
\bottomrule\end{{tabular}}
\end{{table}}
""" + (rf"""
\textbf{{Assuntos ausentes.}} Os processos de refer\^encia abaixo n\~ao t\^em nenhum subprocesso
correspondente no chassi:
\begin{{center}}\small
\begin{{longtable}}{{lP{{9cm}}r}}\toprule
P1 de refer\^encia & Assunto & Testes \\\midrule\endhead
{aus}
\bottomrule
\end{{longtable}}
\end{{center}}
""" if aus else "") + (rf"""
\textbf{{Principais lacunas.}} Subprocessos sugeridos para inclus\~ao, ordenados pela
aus\^encia e pelo n\'umero de testes de criticidade alta (lista completa no
Ap\^endice~\ref{{ap:lacunas}}):
\begin{{center}}\footnotesize
\begin{{longtable}}{{P{{2.9cm}}P{{4.4cm}}lrP{{3.6cm}}l}}\toprule
P2 & Subprocesso & Situa\c{{c}}\~ao & Testes / alta & Pai sugerido & Conf. \\\midrule\endhead
{tl}
\bottomrule
\end{{longtable}}
\end{{center}}
""" if tl else "")


def _resultados_integrada(ctx):
    if ctx["modo"] != "integrada":
        return ""
    pares, g = ctx["pares"], ctx["gap"]
    prio = Counter(p["prioridade"] for p in pares)
    cob_med = sum(p["cobertura_pct"] for p in pares) / len(pares) if pares else None
    Y = ["Elevado", "Alto", "Medio", "Baixo", "Imaterial"]
    X = ["--", "-", "0", "+", "++"]
    m = Counter((p["nivel_y"], p["nivel_x"]) for p in pares)
    linhas = "\n".join(f"{y} & " + " & ".join(str(m.get((y, x), 0)) for x in X) +
                       f" & {sum(m.get((y, x), 0) for x in X)} \\\\" for y in Y)
    regs = "\n".join(f"{esc(k)} & {v['total']} & {v['atendido']} & {v['parcial']} & {v['nao_conforme']} & "
                     f"{v['sem_execucao']} \\\\" for k, v in g["cobertura_por_regulador"].items())
    crit = {k: len(v) for k, v in g["requisitos_nao_atendidos_por_criticidade"].items()}
    criticos = [p for p in pares if p["prioridade"] in ("Critico", "Alto")]
    tcrit = "\n".join(f"{esc(p['risco_nome'])} & {esc(p['processo_nome'])} & {esc(p['prioridade'])} & "
                      f"{p['cobertura_pct']}\\% \\\\" for p in criticos)
    return rf"""
\subsection{{Ambiente de controles (mapa 20-box)}}
Foram avaliados {len(pares)} pares processo $\times$ risco. A prioridade de tratamento
resulta em {prio.get('Critico', 0)} par(es) cr\'itico(s), {prio.get('Alto', 0)} alto(s),
{prio.get('Medio', 0)} m\'edio(s) e {prio.get('Baixo', 0) + prio.get('OK', 0)} baixo(s) ou sem
tratamento, com cobertura m\'edia por valida\c{{c}}\~ao independente de {num(cob_med)}\%. H\'a
{len(ctx['alertas'] or [])} sinais (KRIs e eventos externos) sem apontamento associado.

\begin{{table}}[H]\centering\small
\caption{{Distribui\c{{c}}\~ao dos pares por impacto e ambiente de controles}}
\begin{{tabular}}{{lrrrrrr}}\toprule
Impacto & Cr\'itico ($--$) & Aten\c{{c}}\~ao ($-$) & Neutro (0) & Bom ($+$) & Adequado ($++$) & Total \\\midrule
{linhas}
\bottomrule\end{{tabular}}
\end{{table}}
""" + (rf"""
\begin{{center}}\small
\begin{{tabular}}{{P{{4.8cm}}P{{5cm}}lr}}\toprule
Risco & Processo & Prioridade & Cobertura \\\midrule
{tcrit}
\bottomrule\end{{tabular}}
\end{{center}}
""" if tcrit else "") + rf"""
\subsection{{Gap regulat\'orio}}
Dos {g['testes_aplicaveis']} testes aplic\'aveis, {len(g['requisitos_nao_atendidos'])} n\~ao
est\~ao atendidos pela evid\^encia declarada ({crit.get('alta', 0)} de criticidade alta,
{crit.get('media', 0)} m\'edia e {crit.get('baixa', 0)} baixa). O percentual de testes aplic\'aveis
validados no cat\'alogo \'e {num(g['pct_validado'])}\%. H\'a {len(g['controles_internos_nao_mapeados'])}
controles internos sem teste can\^onico mapeado e {len(g['fatores_risco_descobertos'])} fatores de
risco sem cobertura.

\begin{{table}}[H]\centering\small
\caption{{Estado dos testes aplic\'aveis por regulador}}
\begin{{tabular}}{{lrrrrr}}\toprule
Regulador & Aplic\'aveis & Atendidos & Parciais & N\~ao conformes & Sem execu\c{{c}}\~ao \\\midrule
{regs}
\bottomrule\end{{tabular}}
\end{{table}}
"""


def _discussao(ctx):
    rel = ctx["chassi"]
    rot, leitura = faixa(rel["indice"])
    notas = _notas(rel)
    fracas = sorted((k for k, v in notas.items() if v < LIMIAR_DIM_FRACA), key=lambda k: notas[k])
    txt = [rf"""
\section{{Discuss\~ao e conclus\~ao}}
Com \'indice de {num(rel['indice'])}, o chassi est\'a na faixa \emph{{{rot}}}: {esc(leitura)}."""]
    if fracas:
        itens = "\n".join(rf"\item \textbf{{{NOMES_DIM[k]}}} ({num(notas[k])}): {_diagnostico_dim(rel, k)}."
                          for k in fracas)
        txt.append(rf"""
As dimens\~oes abaixo do limiar de {num(LIMIAR_DIM_FRACA)} explicam a classifica\c{{c}}\~ao:
\begin{{itemize}}
{itens}
\end{{itemize}}""")
    else:
        txt.append(rf"""
Nenhuma dimens\~ao ficou abaixo do limiar de {num(LIMIAR_DIM_FRACA)}.""")
    if rel["nao_processos"]:
        txt.append(f"Foram identificados {len(rel['nao_processos'])} n\\'os que parecem n\\~ao ser "
                   "processos (sistemas, unidades organizacionais ou artefatos), que convém revisar.")
    cz = ctx.get("cruzamento")
    if ctx["modo"] == "integrada" and cz:
        se = cz["sem_execucao_por_status_p2"]
        sa = cz["sem_execucao_alta_por_status_p2"]
        tot = cz["sem_execucao_total"]
        aus = se.get("ausente", 0)
        cob = se.get("coberto", 0) + se.get("parcial", 0)
        txt.append(rf"""
\paragraph{{Leitura integrada.}} O cruzamento entre o chassi e o gap regulat\'orio separa duas
situa\c{{c}}\~oes. Dos {tot} requisitos sem execu\c{{c}}\~ao declarada, {aus}
({pct(aus / tot if tot else None)}; {sa.get('ausente', 0)} de criticidade alta) pertencem a
subprocessos que n\~ao existem no chassi: nesses casos, a falta de evid\^encia decorre de o
processo n\~ao estar mapeado, e a a\c{{c}}\~ao come\c{{c}}a pela inclus\~ao do n\'o sugerido. Os
outros {cob} ({sa.get('coberto', 0) + sa.get('parcial', 0)} de criticidade alta) pertencem a
subprocessos presentes, total ou parcialmente, no chassi: o processo existe, mas n\~ao h\'a
registro de teste, e a a\c{{c}}\~ao \'e programar e registrar a execu\c{{c}}\~ao. Dos
{cz['falhas_total']} requisitos parciais ou n\~ao conformes, {cz['falhas_por_status_p2'].get('ausente', 0)}
recaem em subprocessos ausentes do chassi, o que indica controles executados sem um processo
formal de suporte.""")
    txt.append(r"""
A classifica\c{c}\~ao resume a qualidade da descri\c{c}\~ao e a coer\^encia da hierarquia; ela
n\~ao atesta a exist\^encia, a execu\c{c}\~ao nem a efic\'acia dos processos e controles, que
dependem de verifica\c{c}\~ao por auditoria, compliance ou pelo regulador.""")
    return "\n".join(txt)


def _recomendacoes(ctx):
    rel = ctx["chassi"]
    itens = []
    cob = rel.get("cobertura")
    if cob and cob["lacunas"]:
        top = [x for x in cob["lacunas"] if x["n_alta"] > 0][:5] or cob["lacunas"][:5]
        nomes = "; ".join(f"{esc(x['nome'])} ({x['n_alta']} testes de alta)" for x in top)
        itens.append(rf"\item \textbf{{Incluir os subprocessos ausentes de maior criticidade}}: {nomes}.")
    nulos = len(rel["informacao_nula"])
    if nulos:
        itens.append(rf"\item \textbf{{Descrever os n\'os sem informa\c{{c}}\~ao}}: {nulos} n\'os t\^em "
                     r"descri\c{c}\~ao vazia ou igual ao nome; a descri\c{c}\~ao deve dizer o que o "
                     r"processo entrega, com quais entradas e sa\'idas.")
    rasos = rel["contagem_problemas"].get("ramo_raso", 0)
    if rasos:
        itens.append(rf"\item \textbf{{Detalhar os ramos rasos}}: {rasos} folhas param antes de "
                     rf"P{rel['nivel_alvo']}; priorizar os processos com riscos materiais.")
    est = {k: v for k, v in rel["contagem_problemas"].items() if k != "ramo_raso"}
    if est:
        itens.append(r"\item \textbf{Corrigir a estrutura}: " + ", ".join(
            f"{esc(k.replace('_', ' '))} ({v})" for k, v in sorted(est.items(), key=lambda x: -x[1])) + ".")
    inc = sum(1 for n in rel["nos"] if not n["forma_compativel"])
    if inc:
        itens.append(rf"\item \textbf{{Ajustar a forma dos nomes}}: {inc} n\'os fora do padr\~ao do "
                     r"n\'ivel (P2 como a\c{c}\~ao nominal com objeto; P4 como verbo, objeto e detalhe).")
    if ctx["modo"] == "integrada":
        crit = len(ctx["gap"]["requisitos_nao_atendidos_por_criticidade"].get("alta", []))
        itens.append(rf"\item \textbf{{Registrar a execu\c{{c}}\~ao dos testes}} dos processos existentes, "
                     rf"come\c{{c}}ando pelos {crit} requisitos de criticidade alta n\~ao atendidos.")
    if not itens:
        itens.append(r"\item Manter o chassi sob revis\~ao peri\'odica e reexecutar o diagn\'ostico a cada "
                     r"atualiza\c{c}\~ao do can\^onico.")
    return "\n\\section{Recomenda\\c{c}\\~oes}\nEm ordem de prioridade:\n\\begin{enumerate}\n" + \
        "\n".join(itens) + "\n\\end{enumerate}\n"


LIMITACOES = r"""
\section{Limita\c{c}\~oes e premissas}
\begin{itemize}
\item As notas medem a qualidade da descri\c{c}\~ao e a coer\^encia da hierarquia, n\~ao a
exist\^encia, a execu\c{c}\~ao ou a efic\'acia dos processos.
\item A classifica\c{c}\~ao da forma textual usa regras sobre a primeira palavra de conte\'udo e
pode errar em nomes at\'ipicos.
\item O casamento entre o chassi e a refer\^encia \'e lexical: nomes parecidos podem casar
processos diferentes, e processos descritos com outro vocabul\'ario podem aparecer como
ausentes. O grau de confian\c{c}a de cada casamento \'e informado.
\item Na avalia\c{c}\~ao integrada, as execu\c{c}\~oes de testes s\~ao declaradas pela
institui\c{c}\~ao; o BooX n\~ao verifica sua veracidade nem o conte\'udo das evid\^encias.
\item Limiares e pesos foram calibrados em inst\^ancias de exemplo e s\~ao premissas
assumidas, revis\'aveis com o uso.
\end{itemize}
"""


def _apendices(ctx):
    rel = ctx["chassi"]
    nos = [n for n in rel["nos"] if n.get("acao", "ok") != "ok"][:MAX_LINHAS_APENDICE]
    tn = "\n".join(f"{esc(n['id'])} & P{n['nivel'] if n['nivel'] is not None else '?'} & {esc(n['nome'])} & "
                   f"{esc(n.get('acao', '').replace('_', ' '))} & {esc(n.get('motivo', ''))} \\\\"
                   for n in nos)
    out = [r"""
\appendix
\section{A\c{c}\~oes por n\'o}\label{ap:nos}"""]
    if tn:
        out.append(rf"""\begin{{center}}\footnotesize
\begin{{longtable}}{{P{{2.6cm}}lP{{4.2cm}}lP{{5.2cm}}}}\toprule
N\'o & N\'ivel & Nome & A\c{{c}}\~ao & Motivo \\\midrule\endhead
{tn}
\bottomrule
\end{{longtable}}
\end{{center}}""")
    else:
        out.append("Nenhum n\\'o com a\\c{c}\\~ao sugerida.")
    cob = rel.get("cobertura")
    if cob:
        lac = cob["lacunas"][:MAX_LINHAS_APENDICE]
        tl = "\n".join(f"{esc(x['chassi_ref_id'])} & {esc(x['nome'])} & {esc(x['status_ref'])} & {x['n_testes']} / {x['n_alta']} & "
                       f"{esc(x['pai_sugerido'])} & {esc(str(x['base_normativa']).replace('|', ', ').replace('_', ' '))} \\\\"
                       for x in lac)
        out.append(rf"""
\section{{Lacunas de cobertura e n\'os sugeridos}}\label{{ap:lacunas}}
\begin{{center}}\footnotesize
\begin{{longtable}}{{P{{2.9cm}}P{{3.7cm}}lrP{{3.0cm}}P{{2.9cm}}}}\toprule
P2 & Subprocesso & Situa\c{{c}}\~ao & Testes / alta & Pai sugerido & Base normativa \\\midrule\endhead
{tl}
\bottomrule
\end{{longtable}}
\end{{center}}""")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Montagem
# ---------------------------------------------------------------------------
def gerar_tex(ctx):
    rel = ctx["chassi"]
    titulo = {"chassi": "Diagn\\'ostico do chassi de processos",
              "chassi_cobertura": "Diagn\\'ostico do chassi de processos e cobertura regulat\\'oria",
              "integrada": "Avalia\\c{c}\\~ao integrada do chassi de processos e do ambiente de controles"}[ctx["modo"]]
    palavras = "chassi de processos; arquitetura de processos; controles internos; teoria da informa\\c{c}\\~ao"
    if rel.get("cobertura"):
        palavras += "; cobertura regulat\\'oria"
    corpo = [
        PREAMBULO,
        rf"\title{{{titulo}\\\large {esc(ctx['instituicao'])}}}",
        rf"\author{{Relat\'orio gerado pelo BooX {esc(ctx['versao_pacote'])}}}",
        rf"\date{{{esc(ctx['hoje'])}}}",
        r"\begin{document}",
        r"\maketitle",
        r"\begin{abstract}" + _resumo(ctx) + rf"\par\medskip\noindent\textbf{{Palavras-chave:}} {palavras}." + r"\end{abstract}",
        _introducao(ctx),
        REFERENCIAL,
        _metodologia(ctx),
        _resultados_chassi(ctx),
        _resultados_cobertura(ctx),
        _resultados_integrada(ctx),
        _discussao(ctx),
        _recomendacoes(ctx),
        LIMITACOES,
        BIBLIOGRAFIA,
        _apendices(ctx),
        r"\end{document}",
    ]
    return "\n".join(corpo)


def compilador_disponivel():
    for c in ("pdflatex", "tectonic"):
        if shutil.which(c):
            return c
    return None


def compilar_pdf(tex, timeout=180):
    """Compila o .tex e devolve os bytes do PDF, ou None se nao houver compilador ou falhar."""
    comp = compilador_disponivel()
    if not comp:
        return None
    d = tempfile.mkdtemp(prefix="boox_rel_")
    try:
        with open(os.path.join(d, "relatorio.tex"), "w", encoding="utf-8") as f:
            f.write(tex)
        if comp == "pdflatex":
            cmd = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "relatorio.tex"]
            for _ in range(2):  # 2 passadas para referencias cruzadas
                subprocess.run(cmd, cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=timeout, check=False)
        else:
            subprocess.run(["tectonic", "relatorio.tex"], cwd=d, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=timeout, check=False)
        pdf = os.path.join(d, "relatorio.pdf")
        if os.path.exists(pdf):
            with open(pdf, "rb") as f:
                return f.read()
        return None
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def gerar(caminho, out_dir, **kw):
    """Gera relatorio.tex (sempre) e relatorio.pdf (se houver compilador)."""
    ctx = montar_contexto(caminho, **kw)
    tex = gerar_tex(ctx)
    os.makedirs(out_dir, exist_ok=True)
    p_tex = os.path.join(out_dir, "relatorio_chassi.tex")
    with open(p_tex, "w", encoding="utf-8") as f:
        f.write(tex)
    pdf = compilar_pdf(tex)
    p_pdf = None
    if pdf:
        p_pdf = os.path.join(out_dir, "relatorio_chassi.pdf")
        with open(p_pdf, "wb") as f:
            f.write(pdf)
    return ctx, p_tex, p_pdf


def main(argv=None):
    ap = argparse.ArgumentParser(description="Relatorio em formato de artigo do diagnostico de chassi")
    ap.add_argument("caminho", help="pasta da instancia ou B1_processos.csv")
    ap.add_argument("--out", default="output/relatorio")
    ap.add_argument("--tipo", default=None)
    ap.add_argument("--atividades", default=None)
    ap.add_argument("--tipos-fundo", default=None)
    ap.add_argument("--instituicao", default=None)
    ap.add_argument("--nivel-alvo", type=int, default=4)
    ap.add_argument("--modo", choices=["auto", "chassi", "integrada"], default="auto")
    a = ap.parse_args(argv)
    lista = lambda s: [x.strip() for x in s.split("|") if x.strip()] if s else None
    ctx, p_tex, p_pdf = gerar(a.caminho, a.out, tipo_instituicao=a.tipo, atividades=lista(a.atividades),
                              tipos_fundo=lista(a.tipos_fundo), instituicao=a.instituicao,
                              nivel_alvo=a.nivel_alvo, modo=a.modo)
    print(f"Modo: {ctx['modo']}  |  indice do chassi: {num(ctx['chassi']['indice'])}")
    print(f"LaTeX: {p_tex}")
    print(f"PDF:   {p_pdf}" if p_pdf else "PDF:   nao gerado (instale pdflatex ou tectonic, ou compile o .tex no Overleaf)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
