# -*- coding: utf-8 -*-
import os
import unittest

from boox import relatorio_artigo as ra

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BM = os.path.join(RAIZ, "examples", "banco_modelo_sa")
SINT = os.path.join(RAIZ, "examples", "chassi_exemplo")


class TestUtilitarios(unittest.TestCase):
    def test_escape(self):
        self.assertEqual(ra.esc("a_b & 50% #1"), r"a\_b \& 50\% \#1")
        self.assertEqual(ra.esc(None), "")

    def test_num_tres_casas(self):
        self.assertEqual(ra.num(0.5984), "0,598")
        self.assertEqual(ra.num(None), "n/a")

    def test_faixas(self):
        self.assertEqual(ra.faixa(0.850)[0], "robusto")
        self.assertEqual(ra.faixa(0.849)[0], "adequado com ressalvas")
        self.assertEqual(ra.faixa(0.700)[0], "adequado com ressalvas")
        self.assertEqual(ra.faixa(0.598)[0], "frágil")
        self.assertEqual(ra.faixa(0.10)[0], "insuficiente")


class TestModos(unittest.TestCase):
    def test_deteccao(self):
        self.assertEqual(ra.detectar_modo(BM), "integrada")
        self.assertEqual(ra.detectar_modo(SINT), "chassi")
        self.assertEqual(ra.detectar_modo(os.path.join(BM, "B1_processos.csv")), "chassi")

    def test_escopo(self):
        rot, partes = ra.descrever_escopo(BM, "banco_multiplo")
        self.assertEqual(rot, "Avaliação integrada")
        self.assertTrue(any("gap" in p for p in partes))
        rot, partes = ra.descrever_escopo(SINT)
        self.assertEqual(rot, "Diagnóstico de chassi")
        self.assertFalse(any("gap" in p for p in partes))


class TestTex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx_bm = ra.montar_contexto(BM, tipo_instituicao="banco_multiplo", hoje="2026-12-01")
        cls.tex_bm = ra.gerar_tex(cls.ctx_bm)
        cls.ctx_s = ra.montar_contexto(SINT, tipo_instituicao="banco_multiplo", hoje="2026-12-01")
        cls.tex_s = ra.gerar_tex(cls.ctx_s)

    def test_modo_integrada(self):
        self.assertEqual(self.ctx_bm["modo"], "integrada")
        self.assertEqual(self.ctx_bm["instituicao"], "Banco Modelo S.A.")
        for trecho in (r"\section{Referencial", r"\section{Metodologia", r"\subsection{Cobertura regulat",
                       "mapa 20-box", r"\subsection{Gap regulat", "Leitura integrada", r"\begin{thebibliography}"):
            self.assertIn(trecho, self.tex_bm)

    def test_modo_chassi_sem_secoes_integradas(self):
        self.assertEqual(self.ctx_s["modo"], "chassi_cobertura")
        self.assertIn(r"\subsection{Cobertura regulat", self.tex_s)
        self.assertNotIn("mapa 20-box", self.tex_s)
        self.assertNotIn("Leitura integrada", self.tex_s)

    def test_modo_forcado_chassi_sem_books(self):
        ctx = ra.montar_contexto(SINT, modo="integrada", hoje="2026-12-01")
        self.assertNotEqual(ctx["modo"], "integrada")

    def test_cruzamento_consistente(self):
        cz = self.ctx_bm["cruzamento"]
        self.assertEqual(sum(cz["sem_execucao_por_status_p2"].values()), cz["sem_execucao_total"])

    def test_determinismo(self):
        self.assertEqual(self.tex_bm, ra.gerar_tex(
            ra.montar_contexto(BM, tipo_instituicao="banco_multiplo", hoje="2026-12-01")))

    def test_numeros_com_virgula(self):
        self.assertIn(ra.num(self.ctx_bm["chassi"]["indice"]), self.tex_bm)

    @unittest.skipUnless(ra.compilador_disponivel(), "sem compilador LaTeX")
    def test_compila_pdf(self):
        pdf = ra.compilar_pdf(self.tex_bm)
        self.assertIsNotNone(pdf)
        self.assertTrue(pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
