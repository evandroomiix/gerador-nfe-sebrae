import base64
import configparser
import hashlib
import os
import re
import sys
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from xml.dom import minidom
from xml.sax.saxutils import escape as xml_escape

import psycopg2
from psycopg2.extras import RealDictCursor

UF_COD = {"AC": "12", "AL": "27", "AM": "13", "AP": "16", "BA": "29", "CE": "23", "DF": "53", "ES": "32", "GO": "52",
          "MA": "21", "MG": "31", "MS": "50", "MT": "51", "PA": "15", "PB": "25", "PE": "26", "PI": "22", "PR": "41",
          "RJ": "33", "RN": "24", "RO": "11", "RR": "14", "RS": "43", "SC": "42", "SE": "28", "SP": "35", "TO": "17"}
APP_VERSION = "1.2.1"
GITHUB_REPO = "evandroomiix/gerador-nfe-sebrae"
EXE_ASSET_NAME = "GeradorNFe_Sebrae.exe"
VERPROC = "4.01_sebrae_b060"
DSIG = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
FORMAS_PAGAMENTO = [
    ("Dinheiro", "01"),
    ("PIX", "17"),
    ("Crediário (Crédito Loja)", "05"),
    ("Cartão de Crédito", "03"),
    ("Cartão de Débito", "04"),
    ("Boleto Bancário", "15"),
    ("Transferência / Carteira Digital", "18"),
    ("Depósito Bancário", "16"),
    ("Cheque", "02"),
    ("Vale Alimentação", "10"),
    ("Vale Refeição", "11"),
    ("Vale Presente", "12"),
    ("Vale Combustível", "13"),
    ("Cashback / Fidelidade", "19"),
    ("Sem pagamento", "90"),
    ("Outros", "99"),
]


def dig(s):
    return re.sub(r"\D", "", str(s or ""))


def limpa(s, maxlen=None):
    s = unicodedata.normalize("NFD", str(s or "").strip())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("|", " ").replace("\r", " ").replace("\n", " ").replace("<", "").replace(">", "").replace("&", "e")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:maxlen] if maxlen else s


def dec(v, padrao="0"):
    try:
        return Decimal(str(v if v is not None else padrao))
    except Exception:
        return Decimal(padrao)


def money(d):
    return str(dec(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def esc(s):
    return xml_escape(str(s if s is not None else ""))


def validar_cpf_cnpj(doc):
    d = dig(doc)
    if len(d) not in (11, 14) or len(set(d)) == 1:
        return False
    if len(d) == 11:
        soma = sum(int(d[i]) * (10 - i) for i in range(9))
        dv1 = (soma * 10) % 11 % 10
        soma2 = sum(int(d[i]) * (11 - i) for i in range(10))
        dv2 = (soma2 * 10) % 11 % 10
        return dv1 == int(d[9]) and dv2 == int(d[10])
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma = sum(int(d[i]) * pesos1[i] for i in range(12))
    dv1 = 0 if soma % 11 < 2 else 11 - soma % 11
    pesos2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma2 = sum(int(d[i]) * pesos2[i] for i in range(13))
    dv2 = 0 if soma2 % 11 < 2 else 11 - soma2 % 11
    return dv1 == int(d[12]) and dv2 == int(d[13])


def formatar_doc(doc):
    d = dig(doc)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return str(doc or "")


def cst00(v):
    s = str(v or "").strip().lstrip("0")
    return (s or "0").zfill(2)


def dv_chave43(k43):
    s = 0
    p = 2
    for ch in reversed(k43):
        s += int(ch) * p
        p = p + 1 if p < 9 else 2
    r = s % 11
    return 0 if r in (0, 1) else 11 - r


def dir_base():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def caminho_config():
    return os.path.join(dir_base(), "config.ini")


def _senha_icompany(sraw):
    sraw = (sraw or "").strip()
    try:
        decod = base64.b64decode(sraw, validate=True).decode()
        return decod or sraw
    except Exception:
        return sraw


def carregar_config():
    path = caminho_config()
    if not os.path.exists(path):
        cfg = configparser.ConfigParser()
        host, port, database, user, password = "192.168.94.2", "5432", "ln", "icomp", ""
        icfg_path = r"C:\iCompany\NFeDANFE\config.ini"
        if os.path.exists(icfg_path):
            icfg = configparser.ConfigParser()
            icfg.read(icfg_path, encoding="latin-1")
            if icfg.has_section("Banco"):
                b = icfg["Banco"]
                host = b.get("Host", host).strip() or host
                port = b.get("Porta", port).strip() or port
                database = b.get("Nome", database).strip() or database
                user = b.get("Usuario", user).strip() or user
                password = _senha_icompany(b.get("Senha", ""))
        cfg["banco"] = {"host": host, "port": port, "database": database, "user": user, "password": password}
        cfg["geral"] = {"pasta_saida": r"C:\NFe_Importar_Sebrae", "filial_padrao": "00", "ambiente": "2"}
        cfg["certificado"] = {"senha": "teste123"}
        with open(path, "w", encoding="utf-8") as fh:
            cfg.write(fh)
    cp = configparser.ConfigParser()
    cp.read(path, encoding="utf-8")
    def get(sec, key, padrao=""):
        return cp.get(sec, key, fallback=padrao).strip() if cp.has_section(sec) else padrao
    try:
        port = int(get("banco", "port", "5432") or "5432")
    except ValueError:
        port = 5432
    try:
        ambiente = int(get("geral", "ambiente", "2") or "2")
    except ValueError:
        ambiente = 2
    return {
        "host": get("banco", "host", "192.168.94.2"),
        "port": port,
        "database": get("banco", "database", "ln"),
        "user": get("banco", "user", "icomp"),
        "password": get("banco", "password", ""),
        "pasta_saida": get("geral", "pasta_saida", r"C:\NFe_Importar_Sebrae") or r"C:\NFe_Importar_Sebrae",
        "filial_padrao": get("geral", "filial_padrao", "00") or "00",
        "ambiente": ambiente,
        "certificado_senha": get("certificado", "senha", "teste123") or "teste123",
    }


def normalizar_filial(r):
    end = {
        "xLgr": limpa(r.get("c_endereco"), 60), "nro": limpa(r.get("c_endnum"), 60) or "S/N",
        "xCpl": limpa(r.get("c_compl"), 60), "xBairro": limpa(r.get("c_bairro"), 60),
        "cMun": dig(r.get("c_codmun")), "xMun": limpa(r.get("c_cidade"), 60),
        "UF": str(r.get("c_uf") or "").strip(), "CEP": dig(r.get("c_cep")),
        "cPais": "1058", "xPais": "BRASIL",
        "fone": dig(r.get("c_fone")) if 6 <= len(dig(r.get("c_fone"))) <= 14 else "",
    }
    return {
        "codigo": str(r.get("c_codigo") or "").strip(),
        "xNome": limpa(r.get("c_razao"), 60), "xFant": limpa(r.get("c_filial"), 60),
        "cnpj": dig(r.get("c_cgc")), "ie": dig(r.get("c_insc")),
        "crt": str(r.get("c_crt") or "3").strip() or "3",
        "endereco": end, "cMun": end["cMun"], "uf": end["UF"],
    }


def normalizar_cliente(r):
    if not r:
        return None
    doc = dig(r.get("c_cgccpf")) or dig(r.get("c_cgc")) or dig(r.get("c_cpf"))
    insc = dig(r.get("c_insc"))
    if insc:
        ind_ie, ie = "1", insc
    elif str(r.get("c_isento") or "").strip().upper() == "S":
        ind_ie, ie = "2", "ISENTO"
    else:
        ind_ie, ie = "9", ""
    end = {
        "xLgr": limpa(r.get("c_endereco"), 60), "nro": limpa(r.get("c_endnum"), 60) or "S/N",
        "xCpl": limpa(r.get("c_compl"), 60), "xBairro": limpa(r.get("c_bairro"), 60),
        "cMun": dig(r.get("c_codmun")), "xMun": limpa(r.get("c_cidade"), 60),
        "UF": str(r.get("c_uf") or "").strip(), "CEP": dig(r.get("c_cep")),
        "cPais": "1058", "xPais": "BRASIL",
        "fone": dig(r.get("c_fone")) if 6 <= len(dig(r.get("c_fone"))) <= 14 else "",
    }
    return {
        "codigo": str(r.get("c_codigo") or "").strip(),
        "nome": limpa(r.get("c_cliente"), 60), "fantasia": limpa(r.get("c_fantasia"), 60),
        "doc": doc, "doc_tipo": "CNPJ" if len(doc) == 14 else "CPF",
        "ie": ie, "ind_ie": ind_ie, "endereco": end,
        "cMun": end["cMun"], "uf": end["UF"],
    }


class ICompanyDB:
    def __init__(self, cfg):
        self.cfg = cfg

    @contextmanager
    def _cur(self):
        conn = psycopg2.connect(host=self.cfg["host"], port=int(self.cfg["port"]), database=self.cfg["database"],
                                user=self.cfg["user"], password=self.cfg["password"], connect_timeout=8,
                                cursor_factory=RealDictCursor)
        try:
            conn.set_session(readonly=True, autocommit=True)
            cur = conn.cursor()
            try:
                cur.execute("SET statement_timeout = '180s'")
            except Exception:
                pass
            yield cur
            cur.close()
        finally:
            conn.close()

    def listar_filiais(self):
        with self._cur() as cur:
            cur.execute("""SELECT c_codigo, c_razao, c_filial, c_cgc, c_insc, c_crt, c_endereco, c_endnum,
                                  c_compl, c_bairro, c_codmun, c_cidade, c_uf, c_cep, c_fone
                           FROM a_filial WHERE COALESCE(sr_deleted,'')<>'S' ORDER BY c_codigo""")
            return [normalizar_filial(dict(r)) for r in cur.fetchall()]

    def buscar_clientes(self, termo, filial, limite=30):
        t = (termo or "").strip()
        d = dig(t)
        conds = []
        params = [filial]
        if t:
            conds.append("(c_cliente ILIKE %s OR c_fantasia ILIKE %s)")
            params += [f"%{t}%", f"%{t}%"]
        if d:
            conds.append("""(regexp_replace(COALESCE(c_cgccpf,''),'[^0-9]','','g') LIKE %s
                            OR regexp_replace(COALESCE(c_cgc,''),'[^0-9]','','g') LIKE %s
                            OR regexp_replace(COALESCE(c_cpf,''),'[^0-9]','','g') LIKE %s)""")
            params += [f"%{d}%", f"%{d}%", f"%{d}%"]
        if not conds:
            return []
        params.append(limite)
        with self._cur() as cur:
            cur.execute("""SELECT c_codigo, c_cliente, c_fantasia, c_cgccpf, c_cgc, c_cpf, c_insc, c_isento,
                                  c_endereco, c_endnum, c_compl, c_bairro, c_codmun, c_cidade, c_uf, c_cep, c_fone
                           FROM a_client
                           WHERE c_fil=%s AND COALESCE(sr_deleted,'')<>'S' AND COALESCE(c_status,'A')='A'
                             AND """ + " OR ".join(conds) + """
                           ORDER BY c_cliente LIMIT %s""", params)
            return [normalizar_cliente(dict(r)) for r in cur.fetchall()]

    def cliente_por_codigo(self, filial, codigo):
        cod = dig(codigo)
        if not cod:
            return None
        with self._cur() as cur:
            cur.execute("""SELECT c_codigo, c_cliente, c_fantasia, c_cgccpf, c_cgc, c_cpf, c_insc, c_isento,
                                  c_endereco, c_endnum, c_compl, c_bairro, c_codmun, c_cidade, c_uf, c_cep, c_fone
                           FROM a_client
                           WHERE c_fil=%s AND COALESCE(sr_deleted,'')<>'S'
                             AND (c_codigo=%s OR c_codigo=lpad(%s,8,'0') OR btrim(c_codigo,'0 ')=btrim(%s,'0 '))
                           ORDER BY c_codigo LIMIT 1""", (filial, str(codigo).strip(), cod, cod))
            row = cur.fetchone()
            if row:
                return normalizar_cliente(dict(row))
            cur.execute("""SELECT c_codigo, c_cliente, c_fantasia, c_cgccpf, c_cgc, c_cpf, c_insc, c_isento,
                                  c_endereco, c_endnum, c_compl, c_bairro, c_codmun, c_cidade, c_uf, c_cep, c_fone
                           FROM a_client
                           WHERE COALESCE(sr_deleted,'')<>'S'
                             AND (c_codigo=%s OR c_codigo=lpad(%s,8,'0'))
                           ORDER BY c_fil, c_codigo LIMIT 1""", (str(codigo).strip(), cod))
            row = cur.fetchone()
            return normalizar_cliente(dict(row)) if row else None

    _PRODUTO_SQL = """
        SELECT p.c_codigo, p.c_descr, p.c_codbar, p.c_codncm, p.c_unidade, p.c_pis_cst, p.c_cof_cst,
               t.prcvenda, t.aliqdentro_j, t.aliq_j_fora AS aliqfora_j, t.cfop_dentro_j, t.cfopfora_j, t.orig, t.cst_dentro_j,
               (SELECT pp.c_preco FROM a_prod_precos pp WHERE pp.c_codprod=p.c_codigo AND pp.c_fil=%s
                ORDER BY pp.c_data DESC NULLS LAST LIMIT 1) AS preco_tab,
               (SELECT t2.prcvenda FROM vs_produto_x_tributacao t2
                WHERE t2.c_codigo=p.c_codigo AND t2.codloja='00' ORDER BY t2.tabicms LIMIT 1) AS prcvenda_00
        FROM a_produt p
        LEFT JOIN LATERAL (
            SELECT * FROM vs_produto_x_tributacao
            WHERE c_codigo=p.c_codigo AND codloja=%s ORDER BY tabicms LIMIT 1
        ) t ON true
    """

    def buscar_produtos(self, termo, filial, limite=30):
        t = (termo or "").strip()
        with self._cur() as cur:
            cur.execute(self._PRODUTO_SQL + """
                WHERE COALESCE(p.sr_deleted,'')<>'S'
                  AND (p.c_codigo=%s OR p.c_codbar LIKE %s OR p.c_descr ILIKE %s)
                ORDER BY p.c_descr LIMIT %s""", (filial, filial, t, f"%{t}%", f"%{t}%", limite))
            return [self._normalizar_produto(dict(r)) for r in cur.fetchall()]

    def produto_por_codigo(self, codigo, filial):
        with self._cur() as cur:
            cur.execute(self._PRODUTO_SQL + " WHERE p.c_codigo=%s LIMIT 1", (filial, filial, str(codigo).strip()))
            row = cur.fetchone()
            return self._normalizar_produto(dict(row)) if row else None

    @staticmethod
    def _normalizar_produto(r):
        preco = r.get("prcvenda")
        if preco is None:
            preco = r.get("preco_tab")
        if preco is None:
            preco = r.get("prcvenda_00")
        return {
            "codigo": str(r.get("c_codigo") or "").strip(),
            "descricao": limpa(r.get("c_descr"), 120),
            "codbar": limpa(r.get("c_codbar"), 14) or "SEM GTIN",
            "ncm": dig(r.get("c_codncm")),
            "unidade": limpa(r.get("c_unidade"), 6) or "UN",
            "pis_cst": str(r.get("c_pis_cst") or "99").strip() or "99",
            "cof_cst": str(r.get("c_cof_cst") or "99").strip() or "99",
            "preco": dec(preco), "aliq": dec(r.get("aliqdentro_j")),
            "cfop": str(r.get("cfop_dentro_j") or "5102").strip() or "5102",
            "cfop_fora": str(r.get("cfopfora_j") or "6102").strip() or "6102",
            "orig": str(r.get("orig") or "0").strip() or "0",
            "cst": cst00(r.get("cst_dentro_j") or "000"),
        }

    _FILTRO_FATURADA = """
          AND h.c_op IN ('10','25')
          AND COALESCE(h.c_cancel,false)=false AND COALESCE(h.c_cancel2,false)=false
          AND left(btrim(COALESCE(h.c_nop,'')),1) IN ('5','6')
          AND COALESCE(h.c_vldevol,0)=0
          AND NOT EXISTS (SELECT 1 FROM a_movime d WHERE d.c_chavedev=h.c_chave AND d.c_op='11'
                          AND COALESCE(d.c_cancel,false)=false AND COALESCE(d.sr_deleted,'')<>'S')
          AND ( btrim(COALESCE(h.c_modelo,'')) IN ('55','65')
                OR EXISTS (SELECT 1 FROM a_preve1 p WHERE p.c_chavefat=h.c_chave
                           AND COALESCE(p.c_sit,'')='F' AND COALESCE(p.sr_deleted,'')<>'S') )
    """

    def pesquisar_compras(self, filial, numero=None, termo_cliente=None, limite=60):
        num = re.sub(r"\D", "", numero or "").lstrip("0") or ("0" if dig(numero) else "")
        termo = (termo_cliente or "").strip()
        codigos = None
        if termo:
            clientes = self.buscar_clientes(termo, filial, limite=300)
            if not clientes:
                return []
            codigos = [c["codigo"] for c in clientes]
        candidatos = []
        with self._cur() as cur:
            chaves_extra = []
            if num:
                cur.execute("""SELECT c_chavefat FROM a_preve1
                               WHERE COALESCE(c_sit,'')='F' AND COALESCE(sr_deleted,'')<>'S'
                                 AND regexp_replace(c_numero,'^[[:space:]0]+','','g')=%s""", (num,))
                chaves_extra = [str(r["c_chavefat"]).strip() for r in cur.fetchall() if r["c_chavefat"]]
            sql = """SELECT h.c_chave, btrim(h.c_numero) AS numero, h.c_data AS data,
                            regexp_replace(COALESCE(h.c_codcf,''),'[^0-9]','','g') AS codcli,
                            h.c_vlnota AS valor, btrim(COALESCE(h.c_modelo,'')) AS modelo
                     FROM a_movime h
                     WHERE h.c_fil=%s AND h.c_op IN ('10','25') AND COALESCE(h.sr_deleted,'')<>'S'
                       AND COALESCE(h.c_cancel,false)=false AND COALESCE(h.c_cancel2,false)=false
                       AND left(btrim(COALESCE(h.c_nop,'')),1) IN ('5','6')
                       AND COALESCE(h.c_vldevol,0)=0"""
            params = [filial]
            if codigos:
                sql += " AND regexp_replace(COALESCE(h.c_codcf,''),'[^0-9]','','g') IN %s"
                params.append(tuple(codigos))
            if num:
                if chaves_extra:
                    sql += " AND (regexp_replace(h.c_numero,'^[[:space:]0]+','','g')=%s OR h.c_chave IN %s)"
                    params += [num, tuple(chaves_extra)]
                else:
                    sql += " AND regexp_replace(h.c_numero,'^[[:space:]0]+','','g')=%s"
                    params.append(num)
            sql += " ORDER BY h.c_data DESC NULLS LAST LIMIT %s"
            params.append(600)
            cur.execute(sql, params)
            candidatos = [dict(r) for r in cur.fetchall()]
            chaves = [str(r["c_chave"]) for r in candidatos]
            fat = set()
            anul = set()
            if chaves:
                cur.execute("""SELECT c_chavefat FROM a_preve1 WHERE c_chavefat IN %s
                                 AND COALESCE(c_sit,'')='F' AND COALESCE(sr_deleted,'')<>'S'""", (tuple(chaves),))
                fat = {str(r["c_chavefat"]).strip() for r in cur.fetchall()}
                cur.execute("""SELECT c_chavedev FROM a_movime WHERE c_chavedev IN %s AND c_op='11'
                                 AND COALESCE(c_cancel,false)=false AND COALESCE(sr_deleted,'')<>'S'""", (tuple(chaves),))
                anul = {str(r["c_chavedev"]).strip() for r in cur.fetchall()}
        selecionados = []
        vistos = set()
        for r in candidatos:
            ch = str(r["c_chave"]).strip()
            if ch in vistos or ch in anul:
                continue
            if r.get("modelo") not in ("55", "65") and ch not in fat:
                continue
            vistos.add(ch)
            selecionados.append(r)
            if len(selecionados) >= limite * 3:
                break
        nomes = {}
        codclis = list({str(r["codcli"]).strip() for r in selecionados if r.get("codcli")})
        if codclis:
            with self._cur() as cur:
                cur.execute("""SELECT c_codigo, c_cliente FROM a_client
                               WHERE c_fil=%s AND c_codigo IN %s AND COALESCE(sr_deleted,'')<>'S'""",
                            (filial, tuple(codclis)))
                for rr in cur.fetchall():
                    nomes[str(rr["c_codigo"]).strip()] = rr["c_cliente"]
            for cod in [c for c in codclis if c not in nomes][:50]:
                cli_fb = self.cliente_por_codigo(filial, cod)
                if cli_fb:
                    nomes[cod] = cli_fb["nome"]
        out = []
        for r in selecionados:
            nome = nomes.get(str(r.get("codcli") or "").strip(), "")
            if not (nome or "").strip():
                continue
            out.append({"fonte": "VENDA", "chave": str(r["c_chave"]).strip(),
                        "numero": str(r.get("numero") or "").strip(),
                        "data": r.get("data"), "codcli": str(r.get("codcli") or "").strip(),
                        "nome": nome, "valor": dec(r.get("valor")), "situacao": ""})
            if len(out) >= limite:
                break
        return out

    def carregar_compra(self, fonte, filial, numero, chave=None):
        num = re.sub(r"\D", "", str(numero or "")).lstrip("0") or "0"
        cache_prod = {}

        def produto(cod):
            cod = str(cod or "").strip()
            if cod not in cache_prod:
                cache_prod[cod] = self.produto_por_codigo(cod, filial)
            return cache_prod[cod]

        def item_unificado(codprod, quant, preco, desc_perc, cfop_item="", cst_item="", aliq_item=None):
            prod = produto(codprod) or {"codigo": str(codprod).strip(), "descricao": "", "codbar": "SEM GTIN",
                                        "ncm": "", "unidade": "UN", "pis_cst": "99", "cof_cst": "99",
                                        "preco": dec(preco), "aliq": dec(aliq_item), "cfop": "5102",
                                        "cfop_fora": "6102", "orig": "0", "cst": "000"}
            return {
                "codigo": prod["codigo"], "descricao": prod["descricao"], "ncm": prod["ncm"],
                "codbar": prod["codbar"], "unidade": prod["unidade"],
                "quant": dec(quant, "1"), "preco": dec(preco), "desconto_perc": dec(desc_perc),
                "cfop": str(cfop_item or "").strip() or prod["cfop"],
                "cst": str(cst_item or "").strip() or prod["cst"],
                "aliq": dec(aliq_item) if aliq_item is not None else prod["aliq"],
                "orig": prod["orig"], "pis_cst": prod["pis_cst"], "cof_cst": prod["cof_cst"],
            }

        with self._cur() as cur:
            if chave:
                cur.execute("""SELECT h.* FROM a_movime h
                               WHERE h.c_chave=%s AND COALESCE(h.sr_deleted,'')<>'S'""" + self._FILTRO_FATURADA, (str(chave).strip(),))
            else:
                cur.execute("""SELECT h.* FROM a_movime h
                               WHERE h.c_fil=%s AND COALESCE(h.sr_deleted,'')<>'S'""" + self._FILTRO_FATURADA + """
                                 AND (regexp_replace(h.c_numero,'^[[:space:]0]+','','g')=%s
                                      OR EXISTS (SELECT 1 FROM a_preve1 p WHERE p.c_chavefat=h.c_chave
                                                 AND regexp_replace(p.c_numero,'^[[:space:]0]+','','g')=%s))
                               ORDER BY h.c_data DESC NULLS LAST LIMIT 1""", (filial, num, num))
            hdr = cur.fetchone()
            if not hdr:
                return None
            hdr = dict(hdr)
            cur.execute("""SELECT c_codprod, c_quant, c_preco, c_desc, c_cfop, c_strib, c_icms
                           FROM a_lancam WHERE c_chave=%s AND COALESCE(c_cancel,false)=false
                             AND COALESCE(sr_deleted,'')<>'S' ORDER BY c_seq""", (hdr["c_chave"],))
            itens_raw = [dict(r) for r in cur.fetchall()]
        codcli = dig(hdr.get("c_codcf"))
        valor_hdr = dec(hdr.get("c_vlnota"))
        # O valor unitário/final da compra no iCompany já está com o abatimento do desconto.
        # Não preenchemos desconto_perc para evitar que o Emissor Sebrae subtraia o desconto novamente.
        itens = [item_unificado(r["c_codprod"], r["c_quant"], r["c_preco"], Decimal(0),
                                r.get("c_cfop"), r.get("c_strib"), r.get("c_icms")) for r in itens_raw]
        itens = [i for i in itens if dec(i["quant"]) > 0]
        cliente = self.cliente_por_codigo(filial, codcli) if codcli else None
        return {"fonte": "VENDA", "numero": str(numero).strip(), "data": hdr.get("c_data"),
                "valor": valor_hdr, "cliente": cliente, "itens": itens}

def _esc_texto(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "&#xD;")


def _esc_attr(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
            .replace("\t", "&#x9;").replace("\n", "&#xA;").replace("\r", "&#xD;"))


def _ns_declarados(el):
    out = {}
    if el.attributes:
        for nome, valor in el.attributes.items():
            if nome == "xmlns":
                out[""] = valor
            elif nome.startswith("xmlns:"):
                out[nome[6:]] = valor
    return out


def _ns_em_escopo(el):
    cadeia = []
    node = el
    while node is not None and node.nodeType == node.ELEMENT_NODE:
        cadeia.append(node)
        node = node.parentNode
    out = {}
    for e in reversed(cadeia):
        out.update(_ns_declarados(e))
    return out


def _canon(node, herdados, apex, out):
    if node.nodeType in (node.TEXT_NODE, node.CDATA_SECTION_NODE):
        out.append(_esc_texto(node.data))
    elif node.nodeType == node.ELEMENT_NODE:
        own = _ns_declarados(node)
        render = dict(herdados) if apex else {}
        for pfx, uri in own.items():
            if herdados.get(pfx) != uri:
                render[pfx] = uri
        merged = dict(herdados)
        merged.update(own)
        out.append("<" + node.tagName)
        for pfx in sorted(render.keys(), key=lambda p: (p != "", p)):
            nome = "xmlns" if pfx == "" else "xmlns:" + pfx
            out.append(f' {nome}="{_esc_attr(render[pfx])}"')
        attrs = [(n, v) for n, v in (node.attributes.items() if node.attributes else [])
                 if n != "xmlns" and not n.startswith("xmlns:")]
        for nome, valor in sorted(attrs, key=lambda x: x[0]):
            out.append(f' {nome}="{_esc_attr(valor)}"')
        out.append(">")
        for filho in node.childNodes:
            _canon(filho, merged, False, out)
        out.append(f"</{node.tagName}>")


def _canon_bytes(el):
    out = []
    _canon(el, _ns_em_escopo(el), True, out)
    return "".join(out).encode("utf-8")


def _signed_info_xml(id_recurso, digest_b64):
    return ("<SignedInfo>"
            f'<CanonicalizationMethod Algorithm="{C14N}"></CanonicalizationMethod>'
            '<SignatureMethod Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1"></SignatureMethod>'
            f'<Reference URI="#{id_recurso}">'
            "<Transforms>"
            '<Transform Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature"></Transform>'
            f'<Transform Algorithm="{C14N}"></Transform>'
            "</Transforms>"
            '<DigestMethod Algorithm="http://www.w3.org/2000/09/xmldsig#sha1"></DigestMethod>'
            f"<DigestValue>{digest_b64}</DigestValue>"
            "</Reference></SignedInfo>")


def _localizar_certificado(cnpj):
    cand = []
    base = dir_base()
    cand.append(os.path.join(base, "certificados", f"{cnpj}.p12"))
    cand.append(os.path.join(base, f"{cnpj}.p12"))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cand.append(os.path.join(meipass, "certificados", f"{cnpj}.p12"))
    cand.append(os.path.join(r"C:\Projeto_NFe_Sebrae\modelo_ficticio\certificados", f"{cnpj}.p12"))
    for p in cand:
        if os.path.exists(p):
            return p
    return None


def minificar_xml(xml):
    """Remove caracteres de edicao (espacos, tabs e quebras de linha) no inicio/fim
    e entre tags, preservando os espacos internos do conteudo textual."""
    s = str(xml or "").strip()
    s = re.sub(r">\s+<", "><", s)
    s = re.sub(r">\s+", ">", s)
    s = re.sub(r"\s+<", "<", s)
    return s


def assinar_xml(xml, cnpj, senha_cert="teste123"):
    xml = minificar_xml(xml)
    doc = minidom.parseString(xml.encode("utf-8"))
    inf = doc.getElementsByTagName("infNFe")[0]
    id_recurso = inf.getAttribute("Id")
    digest_b64 = base64.b64encode(hashlib.sha1(_canon_bytes(inf)).digest()).decode()
    si = _signed_info_xml(id_recurso, digest_b64)
    doc_si = minidom.parseString(f'<Signature xmlns="{DSIG}">{si}</Signature>'.encode("utf-8"))
    si_bytes = _canon_bytes(doc_si.getElementsByTagName("SignedInfo")[0])
    sig_b64 = cert_b64 = None
    p12 = _localizar_certificado(cnpj)
    if p12:
        try:
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.serialization import pkcs12 as pkcs12mod
            from cryptography.hazmat.primitives.asymmetric import padding
            with open(p12, "rb") as fh:
                priv, cert, _ = pkcs12mod.load_key_and_certificates(fh.read(), (senha_cert or "").encode())
            if priv is not None and cert is not None:
                assinatura = priv.sign(si_bytes, padding.PKCS1v15(), hashes.SHA1())
                sig_b64 = base64.b64encode(assinatura).decode()
                cert_b64 = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()
        except Exception:
            sig_b64 = cert_b64 = None
    if not sig_b64:
        sig_b64 = base64.b64encode(bytes(256)).decode()
        cert_b64 = base64.b64encode(bytes(800)).decode()
    bloco = (f'<Signature xmlns="{DSIG}">{si}'
             f"<SignatureValue>{sig_b64}</SignatureValue>"
             f"<KeyInfo><X509Data><X509Certificate>{cert_b64}</X509Certificate></X509Data></KeyInfo>"
             "</Signature>")
    pos = xml.index("</infNFe>") + len("</infNFe>")
    return minificar_xml(xml[:pos] + bloco + xml[pos:])


def _ender_xml(chave_tag, end):
    partes = []
    for k, v in end.items():
        if v != "" and v is not None:
            partes.append(f"<{k}>{esc(v)}</{k}>")
    return f"<{chave_tag}>" + "".join(partes) + f"</{chave_tag}>"


def total_item(item):
    bruto = dec(item.get("quant", 1)) * dec(item.get("preco", 0))
    desc = bruto * dec(item.get("desconto_perc", 0)) / Decimal(100)
    if desc > bruto:
        desc = bruto
    return bruto, desc, bruto - desc


def montar_xml(emitente, cliente, itens, pagamento_codigo="01", natop="VENDA DE MERCADORIA",
               infcpl="", ambiente=2, agora=None, senha_cert="teste123", infadfisco=""):
    agora = agora or datetime.now().astimezone()
    cuf = UF_COD.get(emitente["uf"], "21")
    cnpj_e = dig(emitente["cnpj"])
    cnf = int(agora.strftime("%H%M%S")) * 100 + agora.microsecond // 10000 % 100
    chave43 = f"{cuf}{agora.strftime('%y%m')}{cnpj_e}55{'001'}{'000000001'}1{cnf:08d}"
    dv = dv_chave43(chave43)
    chave = chave43 + str(dv)
    crt = str(emitente.get("crt") or "3")
    simples = crt in ("1", "2")
    id_dest = "1" if cliente["uf"] == emitente["uf"] else "2"
    dhemi = agora.isoformat(timespec="seconds")

    det_blocks = []
    vprod_tot = Decimal(0)
    vdesc_tot = Decimal(0)
    vbc_tot = Decimal(0)
    vicms_tot = Decimal(0)
    for n, item in enumerate(itens, start=1):
        bruto, _desc_v, liquido = total_item(item)
        # Não exporta tag <vDesc> para evitar subtração dupla no Emissor Gratuito Sebrae
        vprod_tot += bruto
        quant = dec(item.get("quant", 1))
        preco = dec(item.get("preco", 0))
        cfop = str(item.get("cfop") or "5102")
        if simples:
            icms_xml = f"<ICMSSN102><orig>{esc(item.get('orig', '0'))}</orig><CSOSN>102</CSOSN></ICMSSN102>"
        else:
            aliq = dec(item.get("aliq", 0))
            vicms = bruto * aliq / Decimal(100)
            vbc_tot += bruto
            vicms_tot += vicms
            cst = cst00(item.get("cst") or "000")
            icms_xml = (f"<ICMS00><orig>{esc(item.get('orig', '0'))}</orig><CST>{esc(cst)}</CST>"
                        f"<modBC>3</modBC><vBC>{money(bruto)}</vBC><pICMS>{money(aliq)}</pICMS>"
                        f"<vICMS>{money(vicms)}</vICMS></ICMS00>")
        det_blocks.append(
            f'<det nItem="{n}"><prod>'
            f"<cProd>{esc(item.get('codigo', ''))}</cProd><cEAN>{esc(item.get('codbar') or 'SEM GTIN')}</cEAN>"
            f"<xProd>{esc(item.get('descricao', ''))}</xProd><NCM>{esc(dig(item.get('ncm')) or '00000000')}</NCM>"
            f"<CFOP>{esc(cfop)}</CFOP>"
            f"<uCom>{esc(item.get('unidade') or 'UN')}</uCom><qCom>{quant.quantize(Decimal('0.0001'))}</qCom>"
            f"<vUnCom>{money(preco)}</vUnCom><vProd>{money(bruto)}</vProd>"
            f"<cEANTrib>{esc(item.get('codbar') or 'SEM GTIN')}</cEANTrib><uTrib>{esc(item.get('unidade') or 'UN')}</uTrib>"
            f"<qTrib>{quant.quantize(Decimal('0.0001'))}</qTrib><vUnTrib>{money(preco)}</vUnTrib>"
            f"<indTot>1</indTot></prod>"
            f"<imposto><ICMS>{icms_xml}</ICMS>"
            f"<PIS><PISOutr><CST>{esc(item.get('pis_cst') or '99')}</CST><vBC>{money(bruto)}</vBC>"
            f"<pPIS>0.00</pPIS><vPIS>0.00</vPIS></PISOutr></PIS>"
            f"<COFINS><COFINSOutr><CST>{esc(item.get('cof_cst') or '99')}</CST><vBC>{money(bruto)}</vBC>"
            f"<pCOFINS>0.00</pCOFINS><vCOFINS>0.00</vCOFINS></COFINSOutr></COFINS>"
            f"</imposto></det>"
        )
    vnf = vprod_tot
    vbc_t = Decimal(0) if simples else vbc_tot
    vicms_t = Decimal(0) if simples else vicms_tot
    doc_tag = cliente["doc_tipo"]
    ie_dest = f"<IE>{esc(cliente['ie'])}</IE>" if cliente.get("ie") else ""
    natop_limpo = re.sub(r"[\r\n\t]+", " ", str(natop or "VENDA DE MERCADORIA")).strip()
    infadfisco_limpo = re.sub(r"[\r\n\t]+", " ", str(infadfisco or "")).strip()
    infcpl_limpo = re.sub(r"[\r\n\t]+", " ", str(infcpl or "")).strip()
    inf_adic_partes = []
    if infadfisco_limpo:
        inf_adic_partes.append(f"<infAdFisco>{esc(infadfisco_limpo)}</infAdFisco>")
    if infcpl_limpo:
        inf_adic_partes.append(f"<infCpl>{esc(infcpl_limpo)}</infCpl>")
    inf_adic_xml = f"<infAdic>{''.join(inf_adic_partes)}</infAdic>" if inf_adic_partes else ""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'<infNFe versao="4.00" Id="NFe{chave}">'
        "<ide>"
        f"<cUF>{cuf}</cUF><cNF>{cnf:08d}</cNF><natOp>{esc(natop_limpo or 'VENDA DE MERCADORIA')}</natOp>"
        "<mod>55</mod><serie>1</serie><nNF>1</nNF>"
        f"<dhEmi>{dhemi}</dhEmi><tpNF>1</tpNF><idDest>{id_dest}</idDest>"
        f"<cMunFG>{esc(emitente['cMun'])}</cMunFG><tpImp>1</tpImp><tpEmis>1</tpEmis>"
        f"<cDV>{dv}</cDV><tpAmb>{int(ambiente)}</tpAmb><finNFe>1</finNFe>"
        f"<indFinal>0</indFinal><indPres>9</indPres><procEmi>0</procEmi><verProc>{VERPROC}</verProc>"
        "</ide>"
        "<emit>"
        f"<CNPJ>{esc(cnpj_e)}</CNPJ><xNome>{esc(emitente['xNome'])}</xNome><xFant>{esc(emitente['xFant'])}</xFant>"
        f"{_ender_xml('enderEmit', emitente['endereco'])}<IE>{esc(emitente['ie'])}</IE><CRT>{esc(crt)}</CRT>"
        "</emit>"
        "<dest>"
        f"<{doc_tag}>{esc(cliente['doc'])}</{doc_tag}><xNome>{esc(cliente['nome'])}</xNome>"
        f"{_ender_xml('enderDest', cliente['endereco'])}<indIEDest>{esc(cliente['ind_ie'])}</indIEDest>{ie_dest}"
        "</dest>"
        f"{''.join(det_blocks)}"
        "<total><ICMSTot>"
        f"<vBC>{money(vbc_t)}</vBC><vICMS>{money(vicms_t)}</vICMS><vICMSDeson>0.00</vICMSDeson>"
        "<vFCP>0.00</vFCP><vBCST>0.00</vBCST><vST>0.00</vST><vFCPST>0.00</vFCPST><vFCPSTRet>0.00</vFCPSTRet>"
        "<qBCMono>0.00</qBCMono><vICMSMono>0.00</vICMSMono><vICMSMonoReten>0.00</vICMSMonoReten>"
        "<qBCMonoRet>0.00</qBCMonoRet><vICMSMonoRet>0.00</vICMSMonoRet>"
        f"<vProd>{money(vprod_tot)}</vProd><vFrete>0.00</vFrete><vSeg>0.00</vSeg>"
        f"<vDesc>{money(vdesc_tot)}</vDesc><vII>0.00</vII><vIPI>0.00</vIPI><vIPIDevol>0.00</vIPIDevol>"
        "<vPIS>0.00</vPIS><vCOFINS>0.00</vCOFINS><vOutro>0.00</vOutro>"
        f"<vNF>{money(vnf)}</vNF><vTotTrib>{money(vicms_t)}</vTotTrib>"
        "</ICMSTot></total>"
        "<transp><modFrete>9</modFrete></transp>"
        f"<pag><detPag><indPag>0</indPag><tPag>{esc(pagamento_codigo)}</tPag><vPag>{money(vnf)}</vPag></detPag><vTroco>0.00</vTroco></pag>"
        f"{inf_adic_xml}"
        "</infNFe>"
        "</NFe>"
    )
    xml = minificar_xml(xml)
    return minificar_xml(assinar_xml(xml, cnpj_e, senha_cert)), chave


def nome_arquivo_xml(doc):
    return f"NFe_Sebrae_{dig(doc) or 'SEM_DOC'}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xml"
