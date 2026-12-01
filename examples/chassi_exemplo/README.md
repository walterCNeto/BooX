# Chassi sintético para o diagnóstico de chassi

`B1_processos.csv` traz uma hierarquia P0–P4 fictícia com 59 nós em dois P0:

- `P.CRE` — Crédito (núcleo B): concessão e cobrança.
- `P.CNF` — Conformidade e PLD-FT (núcleo U): cadastro de clientes e monitoramento de PLD-FT.

Defeitos inseridos de propósito (e o que o diagnóstico acusa):

| Defeito | Nó | Detecção |
|---|---|---|
| Órfão | `P.CRE.COB.PDD.01` (pai `P.CRE.COB.PDD` não existe) | estrutura: `orfao` |
| Salto de nível | `P.CRE.CON.LIB` (P3 pendurado num P1) | estrutura: `salto_nivel` |
| Nó com filho único | `P.CRE.CON.APR` (só tem `P.CRE.CON.APR.COM`) | estrutura: `filho_unico` |
| P4 mais vago que o P3 pai | `P.CRE.CON.ANA.REN.02` "Analisar renda" | gradiente: filho com menos bits que o pai |
| Descrição igual ao nome | `P.CNF.CAD.ATU` | gradiente: informação nula |
| Sistema cadastrado como processo | `P.CRE.CON.APR.COM.03` "Sistema Esteira Credito" | forma: possível não-processo (sistema) |
| Ramo raso | `P.CRE.COB.JUD` (folha em P2, alvo P4) | estrutura: `ramo_raso` |

```bash
boox-chassi examples/chassi_exemplo --out output/chassi
```

Todos os dados são fictícios.
