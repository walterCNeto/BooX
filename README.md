# BooX — Framework de Risco Operacional baseado em Books

**BooX** é um framework aberto para gestão de risco operacional em
instituições financeiras brasileiras. Organiza todo o ecossistema de
controles internos em **Books** interligados e gera, a partir deles, um
**20-box** dinâmico de Impacto × Ambiente de Controles para qualquer
recorte que o CRO precise: produto, processo, disciplina, segmentação ou
visão ponta-a-ponta.

> O nome vem dos **X Books** necessários para que o framework funcione de
> forma integrada. Cada Book é uma fonte de dados que conversa com as
> demais por chaves comuns. Quando algo muda em qualquer Book, o framework
> inteiro pode ser regenerado.

## A ideia em uma frase

Você preenche os Books com os dados da sua casa, roda a ferramenta, e ela
plota onde cada risco está no mapa **Impacto × Ambiente de Controles** —
combinando autoavaliação, apontamentos, indicadores e sinais externos
(BACEN, CVM, ANBIMA, Procon, mídia) em um score auditável.

## O 20-box

O coração do BooX é um mapa **5 × 5**:

```
                          Ambiente de Controles
              --        -         0         +        ++
           Crítico   Atenção   Neutro     Bom    Adequado
          ┌────────┬────────┬────────┬────────┬────────┐
Elevado   │CRÍTICO │CRÍTICO │ALTO    │MÉDIO   │MÉDIO   │
          ├────────┼────────┼────────┼────────┼────────┤
Alto      │CRÍTICO │ALTO    │MÉDIO   │MÉDIO   │BAIXO   │
          ├────────┼────────┼────────┼────────┼────────┤
Médio     │ALTO    │MÉDIO   │MÉDIO   │BAIXO   │BAIXO   │
          ├────────┼────────┼────────┼────────┼────────┤
Baixo     │MÉDIO   │MÉDIO   │BAIXO   │BAIXO   │  OK    │
          ├────────┼────────┼────────┼────────┼────────┤
Imaterial │BAIXO   │BAIXO   │  OK    │  OK    │  OK    │
          └────────┴────────┴────────┴────────┴────────┘
```

- **Eixo Y — Impacto** (inerente do risco): Imaterial · Baixo · Médio · Alto · Elevado
- **Eixo X — Ambiente de Controles**: Crítico (`--`) · Atenção (`-`) · Neutro (`0`) · Bom (`+`) · Adequado (`++`)
- **Célula — Prioridade de Tratamento**: Crítico · Alto · Médio · Baixo · OK

O eixo X é **monotonicamente crescente**: quanto mais à direita, melhor o
ambiente de controles em relação ao perfil do risco. `++` significa
ambiente **adequado** ao risco — não "excesso de controle".

## Os Books

| Book | Nome | Conteúdo |
|------|------|----------|
| **B1** | Processos | Processos do banco, em qualquer nível (P0→P4) |
| **B2** | Apontamentos | Apontamentos de qualquer fonte (CI, auditoria, compliance, regulador) |
| **B3** | Normas e Procedimentos Internos | Normas, documentações e procedimentos internos |
| **B4** | Regulação e Circulares | Regulação externa: leis, CMN, BCB, CVM, SUSEP, ANBIMA |
| **B5** | Controles | Controles em formato 5W2H, por tipo (ICAAP, operacional, crédito, etc.) |
| **B6** | Riscos | Riscos com taxonomia hierárquica (R0→R4) |
| **B7** | Visões | Recortes que o banco quer ter: produto, processo, E2E, segmento |
| **B8** | Reguladores e Ouvidoria | Procedentes BACEN, Procon, Ouvidoria, sinais externos |
| **B9** | Disciplinas | Crédito, Mercado, Liquidez, Operacional, Cyber, LD, Fraude, etc. |
| **B10** | Indicadores | KRIs de risco operacional (metas de redução de falhas/perdas) |
| **B11** | Siglas | Glossário de siglas internas |
| **B12** | Pessoas | Pessoas e atividades (owners, responsáveis) |
| **B13** | Segmentações de Negócio | Varejo, Atacado, Private, Financeira, etc. |

### BooX Lite (esta versão)

Esta versão inicial (**v0.1, Lite**) usa o subconjunto de **9 Books**
necessário para gerar o 20-box:

**B1, B2, B4, B5, B6, B7, B8, B9, B10**

Os Books B3, B11, B12 e B13 são opcionais nesta versão e entram em
releases futuros. O framework foi desenhado para que adicioná-los depois
não quebre nada — eles enriquecem, não alteram, o cálculo.

## Como funciona

```
   Books preenchidos (CSV / Excel)
            │
            ▼
   ┌─────────────────┐
   │  boox load      │  lê e valida os books
   ├─────────────────┤
   │  boox compute   │  calcula score X (ambiente) e Y (impacto)
   ├─────────────────┤
   │  boox view      │  aplica filtros de uma Visão (B7)
   ├─────────────────┤
   │  boox render    │  gera 20-box, parecer e detalhamento
   └─────────────────┘
            │
            ▼
   output/
   ├── 20box.html         mapa interativo
   ├── detalhamento.csv   uma linha por par processo × risco
   ├── parecer.md         sumário executivo + riscos críticos
   └── log_validacao.md   inconsistências encontradas na entrada
```

## Quickstart

```bash
# instalar
pip install -e .

# rodar com o Banco Modelo S.A. (dados de exemplo)
boox run examples/banco_modelo_sa/ --output output/

# abrir output/20box.html no navegador
```

## Diagnóstico de chassi (B1)

Antes de confiar no 20-box, vale checar o "chassi": a hierarquia de processos
P0–P4 do B1. O `boox-chassi` dá uma nota de 0 a 1 em cinco dimensões:

- **Estrutura** (peso 0,25): órfãos, ciclos, saltos de nível, filhos únicos, nomes repetidos.
- **Profundidade** (0,10): as folhas chegam ao nível alvo (P4)?
- **Gradiente de informação** (0,25): cada nível acrescenta termos novos (medidos em bits) ao
  anterior, e as descrições dizem mais que o nome?
- **Forma do texto** (0,15): o nome tem a forma esperada para o nível (substantivo no P0,
  verbo no infinitivo com detalhe operacional no P4)? Sinaliza sistemas, áreas e
  políticas cadastrados como processo.
- **Cobertura regulatória** (0,25): que fração dos testes canônicos aplicáveis ao tipo de
  instituição cai em subprocessos do **chassi de referência** (`canonico/B_CHASSI_referencia.csv`)
  que têm correspondente no B1? O casamento é lexical (TF-IDF) e a referência está `proposto`.

```bash
boox-chassi examples/chassi_exemplo --out output/chassi
boox-chassi examples/banco_modelo_sa --tipo banco_multiplo --out output/chassi_bm
```

Gera `chassi_diagnostico.md`, `.json` e um `B1_sugerido.csv` (e `.xlsx`, com openpyxl)
com uma ação sugerida por nó e, para cada subprocesso de referência ausente ou parcial,
uma linha `acao=novo` com o pai sugerido e a base normativa. São sugestões: exigem aprovação humana, e o índice mede a
qualidade da descrição, não a existência ou a eficácia dos processos. Também disponível
na aba "Chassi" do app. Especificação e fórmulas em [`docs/chassi.md`](docs/chassi.md).


### Relatório em formato de artigo

`boox-relatorio <pasta_ou_B1.csv> --tipo <tipo> --out <dir>` gera um artigo em LaTeX/PDF
com o diagnóstico de chassi e, quando a instância está completa, a avaliação integrada
(20-box e gap regulatório). Detalhes em [docs/relatorio.md](docs/relatorio.md).

## Estrutura do repositório

```
BooX/
├── boox/                    Código da ferramenta (Python)
├── schema/                  Especificação compacta dos Books
│   └── books/               Uma página por Book
├── templates/               Templates Excel para preencher
├── examples/
│   ├── banco_modelo_sa/     Banco Modelo S.A. (9 books preenchidos)
│   └── chassi_exemplo/      B1 sintético com defeitos para o diagnóstico de chassi
├── tests/                   Testes (unittest, stdlib)
└── docs/                    Metodologia e documentação
```

## Modelo conceitual

O BooX trabalha com a unidade **par processo × risco**: cada risco, em
cada processo onde ele aparece, é uma linha de avaliação independente. O
mesmo risco pode ter ambiente de controles diferente em processos
diferentes.

Para cada par, o BooX combina:

- **Impacto (eixo Y)**: materialidade inerente do risco, calibrada pela casa
- **Ambiente de controles (eixo X)**: agregação multidimensional de
  apontamentos, eficácia de controles, indicadores (KRIs), sinais externos
  e cobertura de avaliação

Ver `docs/metodologia.md` para a formulação completa do score.

## Licença

- **Código**: MIT — ver [`LICENSE`](LICENSE)
- **Dados e catálogos** (incluindo Banco Modelo S.A.): CC BY 4.0 — ver [`LICENSE-DATA`](LICENSE-DATA)

## Status

**v0.1 (Lite)** — em desenvolvimento. Subconjunto de 9 Books, CLI Python,
20-box HTML estático. Sem frontend web nem banco de dados — roda local a
partir de arquivos.

## Autor

Walter C. Neto — [github.com/walterCNeto](https://github.com/walterCNeto)

---

## Instalação

### Modo simples (desenvolvimento / uso pessoal)

Clone o repositório e rode a engine direto da raiz:

```bash
git clone https://github.com/walterCNeto/BooX.git
cd BooX
python -m boox examples/banco_modelo_sa --out output
```

### Modo pacote (recomendado para uso profissional)

Instale como pacote Python — habilita os comandos `boox`, `boox-gap` e `boox-chassi`
disponíveis em qualquer diretório:

```bash
# Instalação minima (engine de calculo, zero dependencias)
pip install .

# Instalação com templates Excel (requer openpyxl)
pip install ".[templates]"

# Uso
boox examples/banco_modelo_sa --out output
boox-gap examples/banco_modelo_sa --tipo corretora --out output/gap.md
boox-chassi examples/banco_modelo_sa --tipo banco_multiplo --out output/chassi
```

### Modo corporativo (dentro de banco)

Para uso em ambiente bancário, leia **[`SECURITY.md`](SECURITY.md)**
antes. O resumo:

1. **Repositório interno** — instalar a partir do Artifactory/Nexus do
   banco (se disponível), não do PyPI público
2. **Modo ar-gapped** — todas as execuções com flag `--air-gapped`,
   que bloqueia ativamente qualquer chamada de rede:
   ```bash
   boox <pasta> --out <saida> --air-gapped
   ```
3. **Docker isolado** — para paranoia máxima de rede:
   ```bash
   docker build -t boox:0.2.1 .
   docker run --rm --network=none -v $(pwd)/dados:/data -v $(pwd)/saida:/out boox:0.2.1
   ```
   A flag `--network=none` do Docker é prova física de que o container
   não pode fazer chamadas de rede, somada à verificação em runtime do
   `--air-gapped`.

## Segurança

- Código open-source auditável (MIT)
- Engine de cálculo com **zero dependências externas** (só biblioteca
  padrão do Python)
- **Nenhuma chamada de rede** (verificado em runtime com `--air-gapped`)
- Dados ficam dentro do perímetro do banco

Detalhes para equipes de SI: [`SECURITY.md`](SECURITY.md).

## Licenças

- Código: MIT (ver `LICENSE`)
- Dados do catálogo canônico: CC BY 4.0 (ver `LICENSE-DATA`)
