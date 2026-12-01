# -*- coding: utf-8 -*-
"""
validar.py — Verifica a integridade do canonico BooX.

Checa:
  - IDs duplicados (em qualquer arquivo)
  - substituido_por apontando para ID inexistente
  - ID deprecado sem substituto (apenas aviso)
  - hierarquia: area.dominio_id existe; disciplina.dominio_2linha existe
  - parent_id de riscos aponta para risco existente
  - testes: equivale_a existente e sem ciclos; vigencia_* em AAAA-MM-DD
  - chassi de referencia: ids unicos, pai existente, nivel = nivel do pai + 1,
    area_ids existentes; vinculo: todo teste em exatamente um P2 existente

Uso: python validar.py
Saida: lista de problemas; codigo 0 se tudo ok, 1 se ha erros.
"""
import csv, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))

def ler(arq):
    with open(os.path.join(AQUI, arq), encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=";"))

def main():
    erros, avisos = [], []
    dom = ler("B_ORG_dominios.csv")
    are = ler("B_ORG_areas.csv")
    ris = ler("B6_riscos_canonico.csv")
    dis = ler("B9_disciplinas_canonico.csv")

    def checa_dup(lst, nome):
        ids = [r["id"] for r in lst]
        vistos, dups = set(), set()
        for i in ids:
            if i in vistos: dups.add(i)
            vistos.add(i)
        if dups: erros.append(f"[{nome}] IDs duplicados: {', '.join(sorted(dups))}")

    def checa_subst(lst, nome):
        ids = {r["id"] for r in lst}
        for r in lst:
            sp = r.get("substituido_por","").strip()
            if sp and sp not in ids:
                erros.append(f"[{nome}] {r['id']}: substituido_por '{sp}' nao existe")
            if r.get("status")=="deprecado" and not sp:
                avisos.append(f"[{nome}] {r['id']}: deprecado sem substituto (descontinuado)")

    for lst, nome in [(dom,"dominios"),(are,"areas"),(ris,"riscos"),(dis,"disciplinas")]:
        checa_dup(lst, nome); checa_subst(lst, nome)

    dom_ids = {d["id"] for d in dom}
    are_ids = {a["id"] for a in are}
    ris_ids = {r["id"] for r in ris}

    for a in are:
        if a.get("dominio_id") not in dom_ids:
            erros.append(f"[areas] {a['id']}: dominio_id '{a.get('dominio_id')}' nao existe")
    for d in dis:
        d2 = d.get("dominio_2linha","").strip()
        if d2 and d2 not in are_ids:
            erros.append(f"[disciplinas] {d['id']}: dominio_2linha '{d2}' nao existe")
    for r in ris:
        p = r.get("parent_id","").strip()
        if p and p not in ris_ids:
            erros.append(f"[riscos] {r['id']}: parent_id '{p}' nao existe")


    # ---- extensoes fase 1: FR e testes canonicos ----
    import os as _os
    fr_path = _os.path.join(AQUI,"B_FR_canonico.csv")
    ts_path = _os.path.join(AQUI,"B_TESTES_canonico.csv")
    fr = ler("B_FR_canonico.csv") if _os.path.exists(fr_path) else []
    ts = ler("B_TESTES_canonico.csv") if _os.path.exists(ts_path) else []
    if fr:
        checa_dup(fr, "fatores"); checa_subst(fr, "fatores")
        for x in fr:
            rc = x.get("risco_canonico_id","").strip()
            if rc and rc not in ris_ids:
                erros.append(f"[fatores] {x['id']}: risco_canonico_id '{rc}' nao existe")
    fr_ids = {x["id"] for x in fr}
    if ts:
        checa_dup(ts, "testes"); checa_subst(ts, "testes")
        for x in ts:
            rc = x.get("risco_r0_canonico","").strip()
            fc = x.get("fator_risco_canonico_id","").strip()
            if rc and rc not in ris_ids:
                erros.append(f"[testes] {x['id']}: risco_r0_canonico '{rc}' nao existe")
            if fc and fc not in fr_ids:
                erros.append(f"[testes] {x['id']}: fator_risco_canonico_id '{fc}' nao existe")
        ts_ids = {x["id"] for x in ts}
        try:
            sys.path.insert(0, os.path.join(AQUI, ".."))
            from boox._campos import ENUM as _ENUM
            enum_ativ = set(_ENUM["atividade"])
            enum_tf = set(_ENUM["tipo_fundo"])
        except Exception:
            enum_ativ = enum_tf = None
            avisos.append("[testes] enums atividade/tipo_fundo indisponiveis (boox._campos); colunas atividades e tipos_fundo nao validadas")
        for coluna, enum_ok, nome_enum in (("atividades", enum_ativ, "atividade"),
                                           ("tipos_fundo", enum_tf, "tipo_fundo")):
            if enum_ok is None: continue
            for x in ts:
                for a in x.get(coluna,"").strip().split("|"):
                    if a and a not in enum_ok:
                        erros.append(f"[testes] {x['id']}: {coluna} '{a}' fora do enum {nome_enum}")
        import datetime as _dt
        def _data_ok(v):
            try: _dt.date.fromisoformat(v); return True
            except ValueError: return False
        for x in ts:
            eq = x.get("equivale_a","").strip()
            if eq:
                if eq not in ts_ids:
                    erros.append(f"[testes] {x['id']}: equivale_a '{eq}' nao existe")
                elif eq == x["id"]:
                    erros.append(f"[testes] {x['id']}: equivale_a aponta para si mesmo")
            for c in ("vigencia_inicio","vigencia_fim"):
                v = x.get(c,"").strip()
                if v and not _data_ok(v):
                    erros.append(f"[testes] {x['id']}: {c} '{v}' nao e data AAAA-MM-DD")
            vi, vf = x.get("vigencia_inicio","").strip(), x.get("vigencia_fim","").strip()
            if vi and vf and _data_ok(vi) and _data_ok(vf) and vf < vi:
                erros.append(f"[testes] {x['id']}: vigencia_fim anterior a vigencia_inicio")
        # ciclos em equivale_a
        eq_map = {x["id"]: x.get("equivale_a","").strip() for x in ts}
        ciclicos = set()
        for i in eq_map:
            vistos, atual = set(), i
            while atual and atual in eq_map and atual not in vistos:
                vistos.add(atual); atual = eq_map[atual]
            if atual and atual in vistos and atual != eq_map.get(atual):
                ciclicos.add(i)
        if ciclicos:
            erros.append(f"[testes] equivale_a ciclico envolvendo: {', '.join(sorted(ciclicos))}")
    # ---- extensao fase 3: chassi de referencia e vinculo teste -> P2 ----
    ch_path = _os.path.join(AQUI, "B_CHASSI_referencia.csv")
    vc_path = _os.path.join(AQUI, "B_CHASSI_vinculo_teste.csv")
    ch = ler("B_CHASSI_referencia.csv") if _os.path.exists(ch_path) else []
    vc = ler("B_CHASSI_vinculo_teste.csv") if _os.path.exists(vc_path) else []
    if ch:
        checa_dup(ch, "chassi"); checa_subst(ch, "chassi")
        ch_por_id = {}
        for x in ch: ch_por_id.setdefault(x["id"], x)
        org_ids = dom_ids | are_ids
        def _nv(x):
            v = x.get("nivel","").strip()
            return int(v) if v.isdigit() else None
        for x in ch:
            nv = _nv(x); p = x.get("parent_id","").strip()
            if nv is None or nv > 2:
                erros.append(f"[chassi] {x['id']}: nivel '{x.get('nivel','')}' invalido (esperado 0, 1 ou 2)")
                continue
            if nv == 0 and p:
                erros.append(f"[chassi] {x['id']}: P0 com parent_id '{p}'")
            if nv > 0:
                if not p:
                    erros.append(f"[chassi] {x['id']}: nivel {nv} sem parent_id")
                elif p not in ch_por_id:
                    erros.append(f"[chassi] {x['id']}: parent_id '{p}' nao existe")
                elif _nv(ch_por_id[p]) != nv - 1:
                    erros.append(f"[chassi] {x['id']}: nivel {nv} != nivel do pai '{p}' + 1")
            for a in x.get("area_ids","").strip().split("|"):
                if a and a not in org_ids:
                    erros.append(f"[chassi] {x['id']}: area_id '{a}' nao existe em B_ORG_areas/B_ORG_dominios")
        p2_ids = {x["id"] for x in ch if _nv(x) == 2}
        ts_ids_all = {x["id"] for x in ts}
        vinc_por_teste = {}
        for v in vc:
            cid = v.get("chassi_id","").strip(); tid = v.get("teste_id","").strip()
            if cid not in ch_por_id:
                erros.append(f"[vinculo] {tid}: chassi_id '{cid}' nao existe")
            elif cid not in p2_ids:
                erros.append(f"[vinculo] {tid}: chassi_id '{cid}' nao e de nivel 2")
            if ts and tid not in ts_ids_all:
                erros.append(f"[vinculo] teste_id '{tid}' nao existe em B_TESTES_canonico")
            vinc_por_teste.setdefault(tid, []).append(cid)
        for x in ts:
            n = len(vinc_por_teste.get(x["id"], []))
            if n != 1:
                erros.append(f"[vinculo] {x['id']}: vinculado a {n} P2 (esperado exatamente 1)")
        print(f"  chassi_referencia={len(ch)} (P0={sum(1 for x in ch if _nv(x)==0)} "
              f"P1={sum(1 for x in ch if _nv(x)==1)} P2={len(p2_ids)}) vinculos={len(vc)}")
    elif vc:
        erros.append("[vinculo] B_CHASSI_vinculo_teste.csv presente sem B_CHASSI_referencia.csv")

    if fr or ts:
        propostos_ts = sum(1 for x in ts if x.get("status")=="proposto")
        print(f"  fatores={len(fr)} testes_canonicos={len(ts)} (propostos={propostos_ts})")

    ver = open(os.path.join(AQUI,"VERSION")).read().strip() if os.path.exists(os.path.join(AQUI,"VERSION")) else "?"
    print(f"Validacao do canonico v{ver}")
    print(f"  dominios={len(dom)} areas={len(are)} riscos={len(ris)} disciplinas={len(dis)}")
    ativos = sum(1 for l in dom+are+ris+dis if l.get("status")=="ativo")
    deprec = sum(1 for l in dom+are+ris+dis if l.get("status")=="deprecado")
    print(f"  ativos={ativos} deprecados={deprec}")
    print()
    if avisos:
        print("AVISOS:")
        for a in avisos: print("  -", a)
        print()
    if erros:
        print("ERROS:")
        for e in erros: print("  -", e)
        print(f"\n{len(erros)} erro(s). Corrija antes de publicar.")
        sys.exit(1)
    print("OK: canonico integro, sem erros.")
    sys.exit(0)

if __name__ == "__main__":
    main()
