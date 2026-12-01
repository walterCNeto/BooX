# Diagnóstico de chassi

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
            [--tipo <tipo>] [--atividades "a|b"] [--tipos-fundo "a|b"]
# ou
python -m boox.chassi examples/chassi_exemplo --out output/chassi
```

```python
from boox.chassi import analisar_chassi
rel = analisar_chassi("examples/banco_modelo_sa", nivel_alvo=4, usar_corpus_canonico=True,
                      tipo_instituicao="banco_multiplo", atividades=None, tipos_fundo=None)
rel["indice"], rel["score_estrutura"], rel["score_profundidade"], rel["score_gradiente"],
rel["score_forma"], rel["score_cobertura"], rel["cobertura"]
```

- `nivel_alvo` (padrão 4): nível mínimo esperado das folhas.
- `--sem-corpus`: não usa os testes canônicos no corpus de informação (só o próprio B1).
- `--tipo`, `--atividades`, `--tipos-fundo`: filtram os testes canônicos aplicáveis da
  dimensão Cobertura, exatamente como no gap regulatório. Sem `--tipo`, todos os testes contam.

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

## Dimensão 4 — Cobertura regulatória (fase 3)

Implementada em `boox/chassi_cobertura.py`. Compara o B1 com o **chassi de referência** do
canônico (`canonico/B_CHASSI_referencia.csv`, P0–P2) e mede quanto dos testes canônicos
aplicáveis cai em subprocessos (P2) de referência que têm um nó correspondente no B1. Cada
teste canônico está vinculado a exatamente um P2 (`canonico/B_CHASSI_vinculo_teste.csv`).

### Algoritmo

1. **Testes aplicáveis**: `gap_regulatorio.filtrar_aplicaveis` — status `ativo`/`proposto`,
   tipo de instituição, atividades, tipos de fundo, vigência e deduplicação por `equivale_a`
   (um representante, o menor id). Sem tipo, todos os testes.
2. **Tokenização**: minúsculas, sem acentos, tokens `[a-z0-9]+` com 3+ letras fora das
   stopwords, **truncados nos 6 primeiros caracteres** (`liquidez` → `liquid`, `seguranca` →
   `segura`). Dicionário de siglas (`SIGLAS`, editável) acrescenta tokens, também truncados:

   | Sigla | Acrescenta |
   |---|---|
   | kyc | conhec cliente identi qualif |
   | pld | lavage dinhei |
   | ft | terror |
   | lgpd | privac dados pessoa |
   | si | seguran inform |
   | ti | tecnol |
   | alm | liquid ativos passiv |
   | pcn | contin negoci |
   | bia | impact negoci |
   | coaf | comuni suspei |
   | pep | pessoa expost polit |
   | cyber | cibern |
   | compliance | confor |

   Siglas de 2 letras (`si`, `ti`, `ft`) só geram a expansão (o próprio token tem menos de 3 letras).
3. **Documentos**:
   - nó de referência = nome ×2 + descrição + `termos_chave` + nomes dos ancestrais + títulos
     de todos os testes vinculados a ele;
   - nó do banco = nome ×2 + descrição + nomes dos ancestrais;
   - **árvore** = cada P0 com todos os descendentes (texto próprio de cada nó, sem repetir
     ancestrais), dos dois lados.
4. **TF-IDF**: peso `(1 + ln tf) · ln((N + 1) / (df + 1))`, com `N` e `df` sobre o corpus de
   todos os documentos acima (nós e árvores, referência e banco). Vetores normalizados
   (norma L2); similaridade = cosseno.
5. **Domínio**: um P0 de referência D é aceito para o P0 do banco B por uma de duas vias:
   - **árvore**: D está entre as até 3 referências de maior similaridade de árvore com B, com
     score ≥ 0,6 × o maior;
   - **P1**: algum P1 descendente de B tem similaridade ≥ 0,25 (`LIMIAR_DOMINIO_P1`) com algum
     P1 de referência de D (vetores de nó, que incluem o nome do P0 ancestral).

   O `.json` registra, em `cobertura.dominios[].referencia[]`, a via (`arvore`, `p1` ou
   `arvore+p1`) e, pela via P1, o par que a disparou (`p1_banco`, `p1_ref`, `sim_p1`). Um nó do banco só pode casar com P2 de
   referência cujo P0 esteja no domínio aceito do seu próprio P0. Nós sem raiz P0 válida
   (órfãos, ciclos) não entram no casamento.
6. **Casamento**: para cada P2 de referência com ≥ 1 teste aplicável, o melhor nó do banco
   (maior cosseno; empate: nível mais profundo, depois menor id) entre os candidatos do domínio.

   | Status | Regra |
   |---|---|
   | coberto | sim ≥ 0,20 **e** nó do banco em P1 ou abaixo |
   | parcial | sim ≥ 0,12 (ou sim ≥ 0,20 quando o melhor nó é um P0) |
   | ausente | demais casos (inclusive domínio vazio) |

   | Confiança | Regra |
   |---|---|
   | alta | sim ≥ 0,30 |
   | média | 0,20 ≤ sim < 0,30 |
   | baixa | sim < 0,20 |

   Constantes em `boox/chassi_cobertura.py`: `LIMIAR_COBERTO`, `LIMIAR_PARCIAL`,
   `LIMIAR_CONF_ALTA`, `LIMIAR_CONF_MEDIA`, `DOMINIO_MAX_P0`, `DOMINIO_FRACAO_MAX`, `LIMIAR_DOMINIO_P1`,
   `PESO_PARCIAL`.
7. **Nota**:

   ```
   score_cobertura = (testes em P2 cobertos + 0,5 · testes em P2 parciais) / testes aplicáveis
   ```

   Também por regulador e por P1 de referência. Um P1 de referência cujos P2 (com teste
   aplicável) estão todos ausentes é um **assunto ausente**. Testes aplicáveis sem vínculo
   (não deveria ocorrer com o canônico validado) contam no denominador como ausentes.
8. **Sugestões**: para cada P2 ausente ou parcial, uma linha `acao=novo` no `B1_sugerido` com
   nome e descrição do P2 de referência; `pai_sugerido` = nó do banco mais similar ao **P1 de
   referência** entre os nós **abaixo do P0** (P1 em diante) dos P0 do banco que aceitam o
   domínio do P2, desde que sim ≥ 0,12 (`LIMIAR_PAI`) e nível < `nivel_alvo` (o novo nó nunca
   passa do nível alvo). Se nenhum nó abaixo do P0 atinge isso, o pai é o **P0 do banco** com
   maior similaridade de árvore entre os que aceitaram o domínio **com evidência P1** (via `p1`
   ou `arvore+p1`). Se o domínio só foi aceito pela via árvore, ou se nenhum P0 do banco aceita
   aquele domínio, a sugestão é `novo P0: <nome do P0 de referência>`. A lacuna traz `sim_pai` (cosseno entre o
   P1 de referência e o pai; vazio para novo P0). `nivel` = nível do pai + 1 (1 quando o pai é um novo P0); `base_normativa` (normas distintas,
   separadas por `|`), `n_testes`, `n_alta`, `confianca`, `chassi_ref_id`. Nós do banco com
   sim < 0,12 contra **todos** os P2 de referência recebem `observacao` = "sem correspondencia
   no chassi de referencia".

Sem `B_CHASSI_referencia.csv` no canônico, a cobertura é **n/a** e o peso é redistribuído.

## Índice de qualidade do chassi

```
indice = 0,25 · estrutura + 0,10 · profundidade + 0,25 · gradiente + 0,15 · forma + 0,25 · cobertura
```

Os pesos são constantes no topo de `boox/chassi.py` (`PESO_ESTRUTURA`, `PESO_PROFUNDIDADE`,
`PESO_GRADIENTE`, `PESO_FORMA`, `PESO_COBERTURA`).

**Dimensão n/a.** Quando uma dimensão não tem objeto de medida (gradiente sem arestas,
profundidade sem folhas), ela é reportada como `n/a` e sai do índice; seu peso é
redistribuído proporcionalmente entre as demais:

```
indice = Σ_{d válida} peso_d · nota_d / Σ_{d válida} peso_d
```

Exemplo: um P0 isolado (sem filhos) não tem arestas; no detalhamento por P0 seu índice é
`(0,25·estrutura + 0,10·profundidade + 0,15·forma) / 0,50`. A regra vale para o índice
geral, por P0 e por ramo P1. A cobertura é medida sobre a instituição inteira e entra só no
índice geral; o detalhamento por P0 e por ramo P1 usa as quatro primeiras dimensões.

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
| `novo` | (linhas acrescentadas) P2 de referência ausente ou parcial — ver Dimensão 4 |

## Saídas (em `--out`)

- `chassi_diagnostico.md` — aviso, índice, notas por dimensão, detalhamento por P0, seção
  "Cobertura regulatória" (nota, tabela por regulador, domínio, assuntos ausentes, P2 ausentes
  com testes de criticidade alta, casamento por P2 com confiança, aviso de referência
  `proposto` e casamento lexical), curva de bits por nível, piores ramos, contagem de ações e
  lista de problemas.
- `chassi_diagnostico.json` — o mesmo em formato estruturado, incluindo todos os nós e arestas.
- `B1_sugerido.csv` — todas as colunas originais + `acao`, `motivo`, `bits`, `ganho_bits`,
  `forma_detectada`, `forma_esperada`, `dica_nivel` (gabarito textual do nível) +
  `observacao`, `pai_sugerido`, `base_normativa`, `n_testes`, `n_alta`, `confianca`,
  `chassi_ref_id`. Depois dos nós do B1 vêm as linhas `acao=novo` (lacunas de cobertura).
- `B1_sugerido.xlsx` — idem, se `openpyxl` estiver instalado.

O resultado é determinístico: a mesma entrada produz as mesmas saídas.

## Limitações conhecidas

- As regras de forma são heurísticas lexicais: não há análise morfológica, e uma
  palavra terminada em `-ar` fora da lista de exceções será lida como verbo.
- O gradiente mede **quantidade** de informação nova, não se ela é correta ou relevante.
- Um B1 com nomes longos e descrições vazias pode ter arestas "ok" (os nomes crescem de
  nível em nível) e ainda assim ser fraco: por isso o sinal de informação nula é reportado
  à parte.
- **Cobertura é casamento lexical**, não semântico: um nó com nome parecido "cobre" um P2 de
  referência mesmo que o processo seja outro; um processo existente descrito com outro
  vocabulário (ou sem descrição) aparece como ausente. B1 com descrições vazias tende a
  subestimar a cobertura. Os limiares (0,20 / 0,12) foram calibrados nos dois exemplos do
  repositório, não em B1 reais.
- O **domínio pela via árvore** depende do texto agregado da árvore inteira: uma árvore de
  referência longa (muitos títulos de testes) dilui o vetor e pode ficar abaixo de outra árvore
  menor. No Banco Modelo, o P0 "Tecnologia" casa primeiro com "Terceiros e infraestrutura" (por
  causa de "Infraestrutura e nuvem") e aceita "Tecnologia e segurança da informação" pela
  árvore só por pouco (0,117 contra o mínimo de 0,116). A via P1 compensa isso: `P.TEC.SI`
  casa com `CH.TEC.SEG` com 0,397.
- **Limiar da via P1 = 0,25, não 0,20.** Com 0,20, termos genéricos abriam domínios espúrios
  no Banco Modelo: CH.RIS para P.CRE (0,201) e P.OPE (0,226), CH.AUD para P.CIN (0,205) e
  CH.OPE para P.TES (0,204). Com isso, CH.RIS.OPE.CAP passava a parcial com o P0 "Operações"
  e CH.AUD.INT.PLA com "Controles internos". Com 0,25 sobram só casamentos plausíveis (o menor
  é CH.OUV para P.CIN, 0,254), mas o corte foi calibrado em um único exemplo.
- O **chassi de referência e o vínculo teste → P2** foram validados pelo responsável e estão
  `ativo` desde o canônico 1.12.1 (aprovação em lote, sem ajustes). A nota de cobertura herda a
  qualidade desse mapeamento; o aviso do relatório mostra **proposto** sempre que algum nó
  voltar a esse status.
- **Pai sugerido.** Abaixo do P0, o pai exige sim ≥ 0,12. Sem esse corte, o pai mais similar
  tendia a ser um nó profundo sem relação com o assunto (no sintético, administração de fundos
  ia para `P.CNF.PLD.LIS.PEP`, P4, com o novo nó em P5). O recuo para o P0 exige
  evidência P1 do domínio, porque o domínio só pela árvore pode ser fraco. No sintético,
  `CH.MCA` entra no domínio de `P.CNF` ("Conformidade e PLD-FT") só pela árvore. Sem essa
  exigência, as lacunas de administração de fundos ficavam sob `P.CNF` com `sim_pai` = 0;
  agora sugerem `novo P0: Mercado de capitais e administracao de recursos`. O domínio só pela
  árvore continua valendo para o **casamento** dos P2 (status coberto, parcial ou ausente). O pai é sempre um ponto de partida para revisão humana.
- Cobertura mede se o **assunto** tem um processo correspondente no B1, não se o requisito é
  cumprido; para isso, use o gap regulatório.
