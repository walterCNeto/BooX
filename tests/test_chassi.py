# -*- coding: utf-8 -*-
"""Testes do diagnostico de chassi (boox/chassi.py). Apenas stdlib."""
import os
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from boox import chassi  # noqa: E402

EXEMPLO = os.path.join(RAIZ, "examples", "chassi_exemplo")
BANCO_MODELO = os.path.join(RAIZ, "examples", "banco_modelo_sa")


def _no(rel, id_):
    return next(n for n in rel["nos"] if n["id"] == id_)


class TestDefeitosDoExemplo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rel = chassi.analisar_chassi(EXEMPLO)

    def test_orfao(self):
        self.assertIn("orfao", _no(self.rel, "P.CRE.COB.PDD.01")["problemas_estrutura"])

    def test_salto_de_nivel(self):
        self.assertIn("salto_nivel", _no(self.rel, "P.CRE.CON.LIB")["problemas_estrutura"])

    def test_filho_unico(self):
        self.assertIn("filho_unico", _no(self.rel, "P.CRE.CON.APR")["problemas_estrutura"])

    def test_p4_mais_vago_que_p3(self):
        aresta = next(a for a in self.rel["arestas"] if a["filho"] == "P.CRE.CON.ANA.REN.02")
        self.assertEqual(aresta["pai"], "P.CRE.CON.ANA.REN")
        self.assertFalse(aresta["ok"])
        self.assertLess(aresta["bits_filho"], aresta["bits_pai"])
        self.assertEqual(_no(self.rel, "P.CRE.CON.ANA.REN.02")["acao"], "detalhar")

    def test_descricao_igual_ao_nome(self):
        self.assertIn("P.CNF.CAD.ATU", self.rel["informacao_nula"])
        self.assertTrue(_no(self.rel, "P.CNF.CAD.ATU")["informacao_nula"])

    def test_sistema_como_processo(self):
        n = _no(self.rel, "P.CRE.CON.APR.COM.03")
        self.assertEqual(n["nao_processo"], "sistema")
        self.assertEqual(n["acao"], "revisar_tipo")

    def test_ramo_raso(self):
        self.assertIn("ramo_raso", _no(self.rel, "P.CRE.COB.JUD")["problemas_estrutura"])
        rel2 = chassi.analisar_chassi(EXEMPLO, nivel_alvo=2)
        self.assertNotIn("ramo_raso", _no(rel2, "P.CRE.COB.JUD")["problemas_estrutura"])

    def test_sem_falsos_positivos_estruturais(self):
        com_problema = sorted(n["id"] for n in self.rel["nos"] if n["problemas_estrutura"])
        self.assertEqual(com_problema, sorted([
            "P.CRE.COB.PDD.01", "P.CRE.CON.LIB", "P.CRE.CON.APR", "P.CRE.COB.JUD"]))

    def test_indice_entre_0_e_1(self):
        for chave in ("indice", "score_estrutura", "score_profundidade", "score_gradiente", "score_forma"):
            self.assertGreaterEqual(self.rel[chave], 0.0, chave)
            self.assertLessEqual(self.rel[chave], 1.0, chave)
        for x in self.rel["por_p0"]:
            self.assertTrue(0.0 <= x["indice"] <= 1.0)

    def test_pesos_somam_1(self):
        self.assertAlmostEqual(sum(chassi.PESOS.values()), 1.0)
        self.assertEqual(chassi.PESOS, {"estrutura": 0.25, "profundidade": 0.10,
                                        "gradiente": 0.25, "forma": 0.15, "cobertura": 0.25})

    def test_indice_e_combinacao_dos_pesos(self):
        r = self.rel
        esperado = (chassi.PESO_ESTRUTURA * r["score_estrutura"]
                    + chassi.PESO_PROFUNDIDADE * r["score_profundidade"]
                    + chassi.PESO_GRADIENTE * r["score_gradiente"]
                    + chassi.PESO_FORMA * r["score_forma"]
                    + chassi.PESO_COBERTURA * r["score_cobertura"])
        self.assertAlmostEqual(r["indice"], esperado, delta=0.002)

    def test_ramo_raso_fora_do_score_estrutura(self):
        # 4 nos com problema; so 3 contam (ramo raso sai do score de estrutura)
        self.assertAlmostEqual(self.rel["score_estrutura"], round(1 - 3 / 59, 3), places=3)
        self.assertLess(self.rel["score_profundidade"], 1.0)

    def test_curva_crescente(self):
        self.assertTrue(self.rel["curva_crescente"])
        self.assertEqual([c["nivel"] for c in self.rel["curva_bits"]], [0, 1, 2, 3, 4])


class TestDeterminismo(unittest.TestCase):
    def test_duas_execucoes_iguais(self):
        a = chassi.analisar_chassi(EXEMPLO)
        b = chassi.analisar_chassi(EXEMPLO)
        self.assertEqual(chassi.json_relatorio(a), chassi.json_relatorio(b))
        self.assertEqual(chassi.render_md(a), chassi.render_md(b))
        self.assertEqual(chassi.csv_sugerido(a), chassi.csv_sugerido(b))


class TestEstruturaSintetica(unittest.TestCase):
    def _rodar(self, linhas):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "B1_processos.csv")
            with open(p, "w", encoding="utf-8") as f:
                f.write("id;nome;nivel;owner_area;parent_id;nucleo;descricao;entrada;saida\n")
                f.write("\n".join(linhas) + "\n")
            return chassi.analisar_chassi(p, usar_corpus_canonico=False)

    def test_ciclo_duplicado_e_irmaos(self):
        rel = self._rodar([
            "A;Credito;0;X;;B;Credito a clientes;;",
            "B;Concessao;1;X;C;B;Concessao de credito;;",
            "C;Cobranca;1;X;B;B;Cobranca de credito;;",
            "D;Analise de risco;1;X;A;B;Analise;;",
            "D;Analise de risco;1;X;A;B;Analise;;",
        ])
        probs = {n["id"]: n["problemas_estrutura"] for n in rel["nos"]}
        self.assertIn("ciclo", probs["B"])
        self.assertIn("ciclo", probs["C"])
        self.assertIn("id_duplicado", probs["D"])
        self.assertIn("nome_duplicado_irmaos", probs["D"])
        self.assertTrue(0.0 <= rel["indice"] <= 1.0)

    def test_nivel_invalido_conta_no_score_estrutura(self):
        rel = self._rodar([
            "A;Credito;0;X;;B;Cadeia de credito;;",
            "B;Concessao de credito;1;X;A;B;Concessao a pessoas fisicas;;",
            "C;Cobranca de credito;xx;X;A;B;Cobranca de parcelas em atraso;;",
        ])
        self.assertIn("nivel_invalido", _no(rel, "C")["problemas_estrutura"])
        self.assertAlmostEqual(rel["score_estrutura"], round(1 - 1 / 3, 3), places=3)

    def test_profundidade(self):
        rel = self._rodar([
            "A;Credito;0;X;;B;Cadeia de credito;;",
            "B;Concessao de credito;1;X;A;B;Concessao a pessoas fisicas;;",
            "C;Analise de credito PF;2;X;B;B;Analise da renda e do historico;;",
            "D;Cobranca de credito;1;X;A;B;Cobranca de parcelas em atraso;;",
        ])
        # folhas: C (P2 -> 0,5) e D (P1 -> 0,25)
        self.assertAlmostEqual(rel["score_profundidade"], 0.375, places=3)


class TestRedistribuicaoDePeso(unittest.TestCase):
    def test_funcao_redistribui_peso_de_dimensao_na(self):
        notas = {"estrutura": 1.0, "profundidade": 0.5, "gradiente": None, "forma": 0.2, "cobertura": None}
        esperado = (0.25 * 1.0 + 0.10 * 0.5 + 0.15 * 0.2) / (0.25 + 0.10 + 0.15)
        self.assertAlmostEqual(chassi.indice_ponderado(notas), esperado)
        self.assertIsNone(chassi.indice_ponderado({k: None for k in chassi.PESOS}))

    def test_p0_isolado_tem_gradiente_na_e_peso_redistribuido(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "B1_processos.csv")
            with open(p, "w", encoding="utf-8") as f:
                f.write("id;nome;nivel;area_responsavel;parent_id;nucleo;descricao;entrada;saida\n")
                f.write("A;Credito;0;X;;B;Cadeia de credito a clientes;;\n")
            rel = chassi.analisar_chassi(p, usar_corpus_canonico=False)
        self.assertIsNone(rel["score_gradiente"])
        self.assertEqual(rel["por_p0"][0]["gradiente"], None)
        # estrutura 1, profundidade 0/4 = 0, forma 1 (substantivo sem detalhe);
        # por P0 nao ha cobertura: peso redistribuido entre estrutura, profundidade e forma
        esperado_p0 = (0.25 * 1.0 + 0.10 * 0.0 + 0.15 * 1.0) / 0.50
        self.assertAlmostEqual(rel["por_p0"][0]["indice"], round(esperado_p0, 3), places=3)
        cob = rel["score_cobertura"]
        esperado = (0.25 * 1.0 + 0.10 * 0.0 + 0.15 * 1.0 + 0.25 * cob) / 0.75
        self.assertAlmostEqual(rel["indice"], round(esperado, 3), places=3)
        self.assertIn("n/a", chassi.render_md(rel))


class TestBancoModelo(unittest.TestCase):
    def test_roda_e_acusa_gradiente_fraco(self):
        rel = chassi.analisar_chassi(BANCO_MODELO)
        self.assertGreater(rel["total_nos"], 0)
        self.assertTrue(0.0 <= rel["indice"] <= 1.0)
        self.assertTrue(rel["gradiente_fraco"])
        self.assertLess(rel["score_gradiente"], 0.60)
        self.assertGreaterEqual(rel["score_estrutura"], 0.90)
        p0 =[n for n in rel["nos"] if n["nivel"] == 0]
        self.assertTrue(p0)
        self.assertTrue(all(n["informacao_nula"] for n in p0))
        self.assertTrue(any("P0 com informacao nula" in a for a in rel["alertas_gradiente"]))

    def test_gera_saidas(self):
        rel = chassi.analisar_chassi(BANCO_MODELO)
        with tempfile.TemporaryDirectory() as d:
            arqs = chassi.gravar_saidas(rel, d)
            for nome in ("chassi_diagnostico.md", "chassi_diagnostico.json", "B1_sugerido.csv"):
                self.assertTrue(os.path.exists(arqs[nome]))
            with open(arqs["chassi_diagnostico.md"], encoding="utf-8") as f:
                md = f.read()
            self.assertIn("aprovacao humana", md)
            with open(arqs["B1_sugerido.csv"], encoding="utf-8") as f:
                cab = f.readline().strip().split(";")
            for c in chassi.COLUNAS_SUGESTAO + ["id", "area_responsavel"]:
                self.assertIn(c, cab)


if __name__ == "__main__":
    unittest.main()
