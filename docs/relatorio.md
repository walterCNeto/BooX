# Relatório em formato de artigo

O diagnóstico de chassi pode ser exportado como um artigo em LaTeX/PDF, com
referencial teórico e regulatório, metodologia, resultados, discussão,
recomendações, limitações e apêndices. Há **um único relatório**, que se adapta
ao que foi carregado:

| Entrada | Modo | Conteúdo |
|---|---|---|
| Só o B1 (arquivo) ou pasta sem os Books do 20-box | `chassi_cobertura` | Estrutura, profundidade, gradiente, forma e cobertura regulatória contra o chassi de referência |
| Pasta com `B6_vinculo_processo_risco.csv`, `B5_controles.csv` e `B_TESTES_execucao.csv` | `integrada` | O anterior + mapa 20-box + gap regulatório + leitura integrada (cruza os subprocessos ausentes no chassi com os requisitos sem execução) |

O modo `chassi` (sem cobertura) só ocorre se o chassi de referência não estiver no canônico.
O perfil regulatório (tipo, atividades, tipos de fundo) filtra os testes aplicáveis.

## Uso

```bash
boox-relatorio examples/banco_modelo_sa --tipo banco_multiplo --out output/relatorio
boox-relatorio meu_B1.csv --tipo dtvm --atividades "distribuicao" --instituicao "Minha DTVM"
```

Saídas: `relatorio_chassi.tex` (sempre) e `relatorio_chassi.pdf` (quando houver
`pdflatex` ou `tectonic` no PATH). Sem compilador, o `.tex` pode ser compilado no
Overleaf. No app, a aba **Chassi** traz o botão *Gerar relatório (PDF)* e mostra
antes o escopo do relatório.

No Streamlit Community Cloud, o `packages.txt` da raiz instala um TeX Live mínimo
(com suporte a português). Localmente: TeX Live ou MiKTeX com `pgfplots`, `booktabs`,
`longtable`, `float` e `psnfss` (Times).

## Conclusão gerada por regras

- Faixas do índice: **robusto** (≥ 0,850), **adequado com ressalvas** (0,700 a 0,850),
  **frágil** (0,500 a 0,700) e **insuficiente** (< 0,500).
- Dimensões abaixo de 0,600 são explicadas com os dados (problemas mais frequentes,
  folhas rasas, nós com informação nula, assuntos ausentes, regulador com menor cobertura).
- Recomendações em ordem: subprocessos ausentes de maior criticidade, descrição dos nós sem
  informação, detalhamento dos ramos rasos, correções estruturais, forma dos nomes e, na
  avaliação integrada, registro da execução dos testes.

O relatório é descritivo: mede a qualidade da descrição, a coerência da hierarquia e a
cobertura da evidência declarada; não atesta existência, execução nem eficácia de processos
e controles.
