# -*- coding: utf-8 -*-
"""Testes da cobertura regulatoria do chassi (boox/chassi_cobertura.py) e da
validacao do chassi de referencia no canonico. Apenas stdlib."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from boox import chassi, chassi_cobertura as cc  # noqa: E402

CANON = os.path.join(RAIZ, "canonico")
EXEMPLO = os.path.join(RAIZ, "examples", "chassi_exemplo")
BANCO_MODELO = os.path.join(RAIZ, "examples", "banco_modelo_sa")


def _rodar_validar(pasta):
    return subprocess.run([sys.executable, os.path.join(pasta, "validar.py")],
                          capture_output=True, text=True, encoding="utf-8")


class TestCanonico(unittest.TestCase):
    def test_validar_aceita_o_canonico(self):
        r = _rodar_validar(CANON)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("chassi_referencia=", r.stdout)

    def test_validar_rejeita_vinculo_quebrado(self):
        with tempfile.TemporaryDirectory() as d:
            dst = os.path.join(d, "canonico")
            shutil.copytree(CANON, dst, ignore=shutil.ignore_patterns("__pycache__"))
            arq = os.path.join(dst, "B_CHASSI_vinculo_teste.csv")
            with open(arq, encoding="utf-8") as f:
                linhas = f.read().splitlines()
            # 1a linha de dados aponta para um P1 (nivel errado); outra fica duplicada
            cid, tid, st = linhas[1].split(";")
            linhas[1] = ";".join([cid.rsplit(".", 1)[0], tid, st])
            linhas.append(linhas[2])
            with open(arq, "w", encoding="utf-8") as f:
                f.write("\n".join(linhas) + "\n")
            r = _rodar_validar(dst)
        self.assertEqual(r.returncode, 1)
        self.assertIn("nao e de nivel 2", r.stdout)
        self.assertIn("esperado exatamente 1", r.stdout)


class TestTokenizacao(unittest.TestCase):
    def test_truncagem_acentos_e_stopwords(self):
        self.assertEqual(cc.tokenizar("Gestão de Liquidez"), ["gestao", "liquid"])

    def test_siglas(self):
        toks = cc.tokenizar("PLD-FT e KYC")
        for t in ("pld", "lavage", "dinhei", "terror", "kyc", "conhec", "client", "identi", "qualif"):
            self.assertIn(t, toks)
        # expansoes tambem sao truncadas em 6: "seguran" casa com "seguranca"
        self.assertEqual(cc.tokenizar("SI"), ["segura", "inform"])
        self.assertEqual(cc.tokenizar("seguranca da informacao"), ["segura", "inform"])
        self.assertEqual(cc.tokenizar("TI"), ["tecnol"])


class TestBancoModelo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rel = chassi.analisar_chassi(BANCO_MODELO, tipo_instituicao="banco_multiplo")
        cls.cob = cls.rel["cobertura"]
        cls.p2 = {p["chassi_ref_id"]: p for p in cls.cob["p2"]}

    def test_riscos_auditoria_e_continuidade_ausentes(self):
        for prefixo in ("CH.RIS.", "CH.AUD.", "CH.OPE.PCN."):
            sel = [p for k, p in self.p2.items() if k.startswith(prefixo)]
            self.assertTrue(sel, prefixo)
            for p in sel:
                self.assertEqual(p["status"], "ausente", p["chassi_ref_id"])

    def test_pld_e_seguranca_cobertos(self):
        self.assertEqual(self.p2["CH.CIN.PLD.POL"]["status"], "coberto")
        self.assertEqual(self.p2["CH.CIN.PLD.POL"]["no_banco"], "P.CIN.PLD")
        self.assertEqual(self.p2["CH.TEC.SEG.POL"]["status"], "coberto")
        self.assertEqual(self.p2["CH.TEC.SEG.POL"]["no_banco"], "P.TEC.SI")

    def test_assuntos_ausentes(self):
        aus = {x["p1_ref"] for x in self.cob["assuntos_ausentes"]}
        self.assertIn("CH.AUD.INT", aus)
        self.assertIn("CH.OPE.PCN", aus)
        self.assertNotIn("CH.CIN.PLD", aus)

    def test_score_entre_0_e_1(self):
        self.assertTrue(0.0 <= self.rel["score_cobertura"] <= 1.0)
        self.assertTrue(0.0 <= self.rel["indice"] <= 1.0)
        for x in self.cob["por_regulador"]:
            self.assertTrue(0.0 <= x["score"] <= 1.0, x)
        for x in self.cob["por_p1"]:
            self.assertTrue(0.0 <= x["score"] <= 1.0, x)

    def test_score_e_a_formula(self):
        ts = self.cob["testes_por_status"]
        esperado = (ts["coberto"] + 0.5 * ts["parcial"]) / self.cob["testes_aplicaveis"]
        self.assertAlmostEqual(self.rel["score_cobertura"], esperado, places=3)

    def test_sugestoes_novo_tem_pai_existente_ou_novo_p0(self):
        ids = {n["id"] for n in self.rel["nos"]}
        niveis = {n["id"]: n["nivel"] for n in self.rel["nos"]}
        self.assertTrue(self.cob["lacunas"])
        for s in self.cob["lacunas"]:
            self.assertEqual(s["acao"], "novo")
            if s["pai_sugerido"].startswith("novo P0: "):
                self.assertEqual(s["parent_id"], "")
            else:
                self.assertIn(s["pai_sugerido"], ids)
                self.assertEqual(s["nivel"], niveis[s["pai_sugerido"]] + 1)
        cols, linhas = chassi.linhas_sugeridas(self.rel)
        novos = [x for x in linhas if x["acao"] == "novo"]
        self.assertEqual(len(novos), len(self.cob["lacunas"]))
        for c in chassi.COLUNAS_COBERTURA:
            self.assertIn(c, cols)
        p_ris = next(s for s in self.cob["lacunas"] if s["chassi_ref_id"].startswith("CH.RIS."))
        self.assertEqual(p_ris["pai_sugerido"], "novo P0: Gerenciamento de riscos")

    def test_tec_aceito_pela_via_p1(self):
        d = next(x for x in self.cob["dominios"] if x["p0_banco"] == "P.TEC")
        r = next(x for x in d["referencia"] if x["p0_ref"] == "CH.TEC")
        self.assertIn("p1", r["via"].split("+"))
        self.assertGreaterEqual(r["sim_p1"], cc.LIMIAR_DOMINIO_P1)
        for d in self.cob["dominios"]:
            for r in d["referencia"]:
                self.assertTrue(set(r["via"].split("+")) <= {"arvore", "p1"}, r)

    def test_md_tem_secao_e_aviso(self):
        md = chassi.render_md(self.rel)
        self.assertIn("## Cobertura regulatoria", md)
        st = set(self.cob["referencia_status"])
        self.assertIn("ativo" if st <= {"ativo"} else "proposto", md)
        self.assertIn("lexical", md)
        self.assertIn("| Cobertura regulatoria |", md)


class TestAvisoStatus(unittest.TestCase):
    def test_aviso_conforme_status(self):
        self.assertIn("**ativo**", cc.aviso_cobertura(["ativo"]))
        self.assertIn("**proposto**", cc.aviso_cobertura(["ativo", "proposto"]))
        self.assertIn("**proposto**", cc.aviso_cobertura([]))


class TestDeterminismoEFiltros(unittest.TestCase):
    def test_determinismo(self):
        a = chassi.analisar_chassi(BANCO_MODELO, tipo_instituicao="banco_multiplo")
        b = chassi.analisar_chassi(BANCO_MODELO, tipo_instituicao="banco_multiplo")
        self.assertEqual(chassi.json_relatorio(a), chassi.json_relatorio(b))
        self.assertEqual(chassi.render_md(a), chassi.render_md(b))
        self.assertEqual(chassi.csv_sugerido(a), chassi.csv_sugerido(b))

    def test_filtro_por_tipo_reduz_aplicaveis(self):
        todos = chassi.analisar_chassi(BANCO_MODELO)["cobertura"]["testes_aplicaveis"]
        bm = chassi.analisar_chassi(BANCO_MODELO, tipo_instituicao="banco_multiplo")["cobertura"]["testes_aplicaveis"]
        cor = chassi.analisar_chassi(BANCO_MODELO, tipo_instituicao="corretora")["cobertura"]["testes_aplicaveis"]
        self.assertLess(bm, todos)
        self.assertLess(cor, todos)

    def test_filtro_por_atividade_reduz_aplicaveis(self):
        base = chassi.analisar_chassi(EXEMPLO, tipo_instituicao="banco_multiplo")["cobertura"]
        rest = chassi.analisar_chassi(EXEMPLO, tipo_instituicao="banco_multiplo", atividades=[])["cobertura"]
        self.assertLessEqual(rest["testes_aplicaveis"], base["testes_aplicaveis"])

    def test_exemplo_sintetico(self):
        rel = chassi.analisar_chassi(EXEMPLO)
        self.assertTrue(0.0 <= rel["score_cobertura"] <= 1.0)
        p2 = {p["chassi_ref_id"]: p for p in rel["cobertura"]["p2"]}
        self.assertEqual(p2["CH.CIN.PLD.COM"]["status"], "coberto")

    def test_sintetico_mca_sem_pai_abaixo_do_p0(self):
        rel = chassi.analisar_chassi(EXEMPLO, tipo_instituicao="banco_multiplo")
        niveis = {n["id"]: n["nivel"] for n in rel["nos"]}
        mca = [s for s in rel["cobertura"]["lacunas"] if s["chassi_ref_id"].startswith("CH.MCA.")]
        self.assertTrue(mca)
        for s in mca:
            self.assertTrue(s["pai_sugerido"].startswith("novo P0: ") or niveis[s["pai_sugerido"]] == 0, s)
            # CH.MCA entra em P.CNF so pela via arvore: recuo vira novo P0
            self.assertEqual(s["pai_sugerido"], "novo P0: Mercado de capitais e administracao de recursos")
            self.assertEqual(s["parent_id"], "")

    def test_pai_nunca_no_nivel_alvo_ou_abaixo(self):
        for ex, alvo in ((EXEMPLO, 4), (EXEMPLO, 2), (BANCO_MODELO, 4), (BANCO_MODELO, 1)):
            rel = chassi.analisar_chassi(ex, nivel_alvo=alvo, tipo_instituicao="banco_multiplo")
            niveis = {n["id"]: n["nivel"] for n in rel["nos"]}
            for s in rel["cobertura"]["lacunas"]:
                if s["parent_id"]:
                    self.assertLess(niveis[s["parent_id"]], alvo, (ex, alvo, s))
                    self.assertLessEqual(s["nivel"], alvo)
                    if niveis[s["parent_id"]] > 0:
                        self.assertGreaterEqual(s["sim_pai"], cc.LIMIAR_PAI, s)

    def test_sintetico_sem_novo_p0_de_dominio_aceito(self):
        cob = chassi.analisar_chassi(EXEMPLO, tipo_instituicao="banco_multiplo")["cobertura"]
        pais = {s["pai_sugerido"] for s in cob["lacunas"]}
        self.assertNotIn("novo P0: Conformidade e controles internos", pais)
        # CH.CIN e dominio aceito de P.CNF: lacunas de CIN penduram em nos de P.CNF
        for s in cob["lacunas"]:
            if s["chassi_ref_id"].startswith("CH.CIN."):
                self.assertTrue(s["parent_id"].startswith("P.CNF"), s)
        # "novo P0" so para dominios que nenhum P0 do banco aceita com evidencia P1
        aceitos = {r["p0_ref"] for d in cob["dominios"] for r in d["referencia"]
                   if "p1" in r["via"].split("+")}
        for s in cob["lacunas"]:
            if s["pai_sugerido"].startswith("novo P0: "):
                p0 = s["chassi_ref_id"].split(".")[0] + "." + s["chassi_ref_id"].split(".")[1]
                self.assertNotIn(p0, aceitos, s)


class TestSemReferencia(unittest.TestCase):
    def test_cobertura_na_sem_referencia(self):
        self.assertIsNone(cc.analisar_cobertura([], [], None))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(cc.analisar_cobertura([], [], d))
        self.assertIn("n/a", "\n".join(cc.render_md_cobertura(None)))


if __name__ == "__main__":
    unittest.main()
