# Diagnóstico de chassi — fase 1

O "chassi" é a hierarquia de processos da instituição (Book B1, níveis P0 a P4).
Todo o resto do BooX (riscos, controles, testes, apontamentos) se pendura nele,
então um chassi mal descrito contamina o 20-box e o gap regulatório.

O diagnóstico de chassi (`boox/chassi.py`) avalia a **qualidade da descrição e a
coerência** dessa hierarquia. Ele **não** mede se os processos existem, se são
executados ou se são eficazes. Toda ação sugerida exige análise e aprovação humana.

O motor usa apenas a biblioteca padrão do Python. `openpyxl` é opcional e só
serve para gerar o `B1_sugerido.xlsx`.

## Uso

```bash
boox-chassi <pasta_ou_B1.csv> --out <dir> [--nivel-alvo N] [--sem-corpus]
# ou
python -m boox.chassi examples/chassi_exemplo --out output/chassi
```

```python
from boox.chassi import analisar_chassi
rel = analisar_chassi("examples/banco_modelo_sa", nivel_alvo=4, usar_corpus_canonico=True)
rel["indice"], rel["score_estrutura"], rel["score_profundidade"], rel["score_gradiente"], rel["score_forma"]
```

- `nivel_alvo` (padrão 4): nível mínimo esperado das folhas.
- `--sem-corpus`: não usa os testes canônicos no corpus de informação (só o próprio B1).

## Entrada

`B1_processos.csv` com separador `;` e codificação UTF-8. Colunas usadas:
`id`, `nome`, `nivel`, `parent_id`, `nucleo`, `descricao`, `entrada`, `saida`.
A coluna de área pode se chamar `area_responsavel` ou `owner_area`. `nivel`
aceita `2` ou `P2`. As demais colunas são preservadas no `B1_sugerido`.

## Texto e normalização

- Texto do nó = `nome + descricao + entrada + saida`.
- Normalização: minúsculas, sem acentos (`unicodedata` NFKD), tokens `[a-z0-9]+`
  com 3 ou mais caracteres, sem stopwords do português (lista embutida de cerca de 100 palavras).
- Termos do nó = conjunto de tokens distintos.

## Dimensão 1 — Estrutura

Verificações por nó:

| Código | Regra |
|---|---|
| `id_duplicado` | o `id` aparece mais de uma vez (vale a primeira ocorrência para montar a árvore) |
| `nivel_invalido` | `nivel` ausente ou não numérico |
| `orfao` | `parent_id` preenchido, mas inexistente |
| `ciclo` | a cadeia de pais volta ao próprio nó |
| `p0_com_pai` | P0 com `parent_id` |
| `sem_pai` | P1 a P4 sem `parent_id` |
| `salto_nivel` | nível(filho) ≠ nível(pai) + 1 |
| `filho_unico` | nó não-folha com um único filho (nível possivelmente redundante) |
| `excesso_filhos` | mais de 12 filhos (sugere quebrar o nó) |
| `ramo_raso` | folha com nível < `nivel_alvo` (listado, com ação `detalhar`, mas fora do score de estrutura) |
| `nome_igual_pai` | nome idêntico ao do pai (após normalização) |
| `nome_duplicado_irmaos` | nomes iguais entre irmãos (após normalização) |

```
score_estrutura = 1 − nós_com_problema_estrutural / total_de_nós
```

Contam como problema estrutural: `orfao`, `ciclo`, `salto_nivel`, `id_duplicado`,
`nivel_invalido`, `p0_com_pai`, `sem_pai`, `filho_unico`, `excesso_filhos`,
`nome_igual_pai` e `nome_duplicado_irmaos`. `ramo_raso` é medido pela dimensão
Profundidade.

## Dimensão 1b — Profundidade

As folhas chegam ao nível alvo?

```
score_profundidade = média, sobre as folhas, de min(nível_folha / nivel_alvo, 1)
```

Folha = nó sem filhos e com nível válido. Com `nivel_alvo = 4`, uma folha em P2 vale 0,5
e uma folha em P4 (ou abaixo) vale 1.

## Dimensão 2 — Gradiente de informação

Cada nível deve dizer mais do que o anterior.

- Corpus = textos de todos os nós do B1 + (se `usar_corpus_canonico`) `titulo + descricao`
  de cada linha de `canonico/B_TESTES_canonico.csv`. A pasta do canônico é localizada
  como no gap regulatório (`gap_regulatorio._canonico_dir`). O canônico só é lido.
- Frequência suavizada de documento: `p(t) = (df(t) + 1) / (N_docs + 2)`.
- Auto-informação do termo: `I(t) = −log2 p(t)`. Termos raros valem mais bits.
- `bits(nó) = Σ I(t)` sobre os termos do nó.
- `ganho(nó) = Σ I(t)` sobre os termos do nó **ausentes em todos os ancestrais**.
- Uma aresta pai → filho está **ok** se `bits(filho) ≥ bits(pai)` **e** `ganho(filho) > 0`.
  Arestas de nós em ciclo, órfãos e ids duplicados não entram.

- **Informação nula**: descrição vazia ou igual ao nome (após normalização).

```
score_gradiente = 0,5 · (arestas_ok / arestas) + 0,5 · (1 − nós_com_informação_nula / total_de_nós)
```

A segunda parcela impede que um B1 com descrições vazias tire nota alta só porque os
nomes ficam mais longos de nível em nível. Se um subconjunto (um P0 isolado, por exemplo)
não tem arestas, a nota de gradiente é **n/a** (ver "Índice").

- **Curva por nível**: média e mediana de bits por nível. Sinaliza quando a média não é
  estritamente crescente de P0 ao maior nível presente, e quando há níveis intermediários ausentes.

**Gradiente fraco** (`gradiente_fraco = true`): `score_gradiente < 0,60` **ou** curva não
estritamente crescente. Os demais sinais (50% ou mais dos nós com informação nula, P0 com
informação nula, nível ausente na curva) aparecem como alertas textuais, sem mudar o indicador.

## Dimensão 3 — Forma do texto por nível (fase 1)

A forma do nome é dada pela **primeira palavra de conteúdo** (primeiro token que não é stopword):

| Forma | Regra |
|---|---|
| `acao_nominal` | termina em `cao`, `coes`, `mento`, `agem`, `ncia`, `ise`, ou está na lista (gestao, analise, controle, concessao, cobranca, abertura, validacao, monitoramento, consulta, coleta, revisao, emissao, bloqueio, registro…) |
| `acao_verbal` | termina em `ar`, `er` ou `ir` (verbo no infinitivo), salvo lista de exceções (lugar, titular, regular, poder, mulher…) |
| `substantivo` | demais casos |

Marcador de **detalhe operacional**: o texto do nó contém `sistema`, `planilha`, `relatorio`,
`diario`, `diaria`, `semanal`, `mensal`, `trimestral`, `sla`, `prazo`, `a cada` ou `dias uteis`.

Termos do nome = tokens de conteúdo distintos do nome.

| Nível | Forma esperada |
|---|---|
| P0 | substantivo, sem detalhe operacional |
| P1 | substantivo ou ação nominal |
| P2 | ação nominal, 2+ termos |
| P3 | ação nominal ou verbal, 2+ termos |
| P4 (e abaixo) | ação verbal, 3+ termos, com detalhe operacional ou entrada/saída preenchida |

**Possível não-processo**: o nome começa por `sistema`, `diretoria`, `area`, `departamento`,
`gerencia`, `superintendencia`, `comite`, `produto`, `politica`, `norma`, `relatorio` ou
`planilha`. O relatório indica o tipo provável (sistema, unidade organizacional, órgão
colegiado, produto, documento normativo, artefato). Não-processos contam como incompatíveis.

```
score_forma = nós_com_forma_compatível / total_de_nós
```

## Índice de qualidade do chassi

```
indice = 0,30 · score_estrutura + 0,10 · score_profundidade + 0,35 · score_gradiente + 0,25 · score_forma
```

Os pesos são constantes no topo de `boox/chassi.py` (`PESO_ESTRUTURA`, `PESO_PROFUNDIDADE`,
`PESO_GRADIENTE`, `PESO_FORMA`).

**Dimensão n/a.** Quando uma dimensão não tem objeto de medida (gradiente sem arestas,
profundidade sem folhas), ela é reportada como `n/a` e sai do índice; seu peso é
redistribuído proporcionalmente entre as demais:

```
indice = Σ_{d válida} peso_d · nota_d / Σ_{d válida} peso_d
```

Exemplo: um P0 isolado (sem filhos) não tem arestas; seu índice é
`(0,30·estrutura + 0,10·profundidade + 0,25·forma) / 0,65`. A regra vale para o índice
geral, por P0 e por ramo P1.

O índice é detalhado por P0 (subárvore de cada raiz P0; nós sem raiz P0
válida, como órfãos, ficam em "(sem raiz P0)") e os piores ramos P1 são listados.
Todos os números são reportados com 3 casas decimais (vírgula decimal no `.md`).

## Ações sugeridas

Cada nó recebe uma ação (a primeira aplicável, nesta ordem) e um motivo com todas as causas:

| Ação | Quando |
|---|---|
| `revisar_tipo` | possível não-processo |
| `revisar_estrutura` | qualquer problema estrutural, exceto ramo raso |
| `detalhar` | ramo raso, aresta de gradiente não ok ou informação nula |
| `renomear` | forma incompatível com o nível |
| `ok` | nenhum dos anteriores |

## Saídas (em `--out`)

- `chassi_diagnostico.md` — aviso, índice, notas por dimensão, detalhamento por P0, curva de
  bits por nível, piores ramos, contagem de ações e lista de problemas.
- `chassi_diagnostico.json` — o mesmo em formato estruturado, incluindo todos os nós e arestas.
- `B1_sugerido.csv` — todas as colunas originais + `acao`, `motivo`, `bits`, `ganho_bits`,
  `forma_detectada`, `forma_esperada`, `dica_nivel` (gabarito textual do nível).
- `B1_sugerido.xlsx` — idem, se `openpyxl` estiver instalado.

O resultado é determinístico: a mesma entrada produz as mesmas saídas.

## Limitações conhecidas (fase 1)

- As regras de forma são heurísticas lexicais: não há análise morfológica, e uma
  palavra terminada em `-ar` fora da lista de exceções será lida como verbo.
- O gradiente mede **quantidade** de informação nova, não se ela é correta ou relevante.
- Um B1 com nomes longos e descrições vazias pode ter arestas "ok" (os nomes crescem de
  nível em nível) e ainda assim ser fraco: por isso o sinal de informação nula é reportado
  à parte.
