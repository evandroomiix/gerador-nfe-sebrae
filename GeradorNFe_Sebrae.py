import ctypes
import os
import sys
import threading
import tkinter as tk
from datetime import datetime
from decimal import Decimal, InvalidOperation
from tkinter import messagebox, ttk

import customtkinter as ctk

import nfe_core as nc
import updater

FUNDO = "#0a1710"
QUADRO = "#12291c"
QUADRO2 = "#0f2117"
VERDE = "#1f9d55"
VERDE_HOVER = "#2bb673"
TEXTO = "#e6f4ec"
MUTED = "#9db8a9"
BORDA = "#1e4632"


def _recurso_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def _style_tree():
    st = ttk.Style()
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure("Treeview", background=QUADRO2, fieldbackground=QUADRO2, foreground=TEXTO,
                 rowheight=26, borderwidth=0, font=("Segoe UI", 10))
    st.configure("Treeview.Heading", background="#173a28", foreground=TEXTO, font=("Segoe UI", 10, "bold"),
                 relief="flat", padding=(6, 4))
    st.map("Treeview", background=[("selected", VERDE)], foreground=[("selected", "#ffffff")])
    st.map("Treeview.Heading", background=[("active", "#1d4d34")])


def _dec_entrada(s, padrao="0"):
    txt = str(s or "").strip().replace(".", "").replace(",", ".") if str(s or "").count(",") else str(s or "").strip().replace(",", ".")
    try:
        return Decimal(txt or padrao)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Valor inválido: {s!r}")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = nc.carregar_config()
        self.db = nc.ICompanyDB(self.cfg)
        self.filiais = []
        self.filial_por_label = {}
        self.cliente = None
        self.produto_sel = None
        self.itens = []
        self.compras_atual = []
        self.clientes_atual = []
        self.produtos_atual = []
        self._job_cliente = None
        self._job_produto = None
        self._update_info = None
        self._update_win = None

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")
        self.title(f"Gerador NF-e Sebrae v{nc.APP_VERSION} — iCompany")
        self.geometry("1180x800")
        self.minsize(1040, 700)
        self.configure(fg_color=FUNDO)
        _style_tree()
        self._win_icon_img = None
        self._logo_header_img = None
        self._montar_topo()
        self._montar_abas()
        self._montar_rodape()
        self._aplicar_icone_e_barra()
        # CustomTkinter reaplica o icone padrao ~200ms apos init no Windows
        self.after(250, self._aplicar_icone_e_barra)
        self.after(50, self._maximizar_janela)
        self.after(150, self._carregar_filiais)
        self.after(1800, lambda: self._verificar_atualizacao(silencioso=True))

    def _maximizar_janela(self):
        try:
            self.state("zoomed")
        except Exception:
            try:
                self.attributes("-zoomed", True)
            except Exception:
                pass

    def _aplicar_icone_e_barra(self):
        ico = _recurso_path(os.path.join("assets", "app_icon.ico"))
        if os.path.exists(ico):
            try:
                self.iconbitmap(ico)
            except Exception:
                pass
        png = _recurso_path(os.path.join("assets", "app_icon.png"))
        if os.path.exists(png):
            try:
                if self._win_icon_img is None:
                    self._win_icon_img = tk.PhotoImage(file=png)
                self.iconphoto(True, self._win_icon_img)
            except Exception:
                pass
        if sys.platform == "win32":
            try:
                hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                if hwnd:
                    # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
                    # DWMWA_CAPTION_COLOR = 35 (#12291c em COLORREF BGR = 0x001C2912)
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(ctypes.c_int(0x001C2912)), 4)
                    # DWMWA_TEXT_COLOR = 36 (#e6f4ec em COLORREF BGR = 0x00ECF4E6)
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(ctypes.c_int(0x00ECF4E6)), 4)
            except Exception:
                pass

    def _async(self, fn, on_ok, titulo_erro="Erro"):
        def worker():
            try:
                resultado = fn()
            except Exception as e:
                self.after(0, lambda exc=e: self._erro(titulo_erro, exc))
                return
            self.after(0, lambda: on_ok(resultado))
        threading.Thread(target=worker, daemon=True).start()

    def _erro(self, titulo, exc):
        self._status(f"{titulo}: {exc}", "#e5534b")
        messagebox.showerror(titulo, str(exc), parent=self)

    def _status(self, msg, cor=MUTED):
        if hasattr(self, "lbl_status"):
            self.lbl_status.configure(text=msg, text_color=cor)

    def _filial_atual(self):
        label = self.combo_filial.get()
        return self.filial_por_label.get(label)

    def _montar_topo(self):
        topo = ctk.CTkFrame(self, fg_color=QUADRO, corner_radius=0)
        topo.pack(fill="x")
        logo_path = _recurso_path(os.path.join("assets", "logo_header.png"))
        if os.path.exists(logo_path):
            try:
                self._logo_header_img = tk.PhotoImage(file=logo_path)
                tk.Label(topo, image=self._logo_header_img, bg=QUADRO, bd=0).pack(
                    side="left", padx=(16, 4), pady=8
                )
            except Exception:
                pass
        ctk.CTkLabel(topo, text="Gerador NF-e — Emissor Sebrae", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color=TEXTO).pack(side="left", padx=(10, 8), pady=10)
        ctk.CTkLabel(topo, text=f"v{nc.APP_VERSION}", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#7ee2a8", fg_color=QUADRO2, corner_radius=6,
                     padx=8, pady=2).pack(side="left", padx=(0, 8), pady=10)
        self.btn_update = ctk.CTkButton(topo, text="Verificar atualização", width=155, height=30,
                                        fg_color=QUADRO2, hover_color="#173a28",
                                        border_width=1, border_color=BORDA, text_color=MUTED,
                                        font=ctk.CTkFont(size=12),
                                        command=self._acao_botao_update)
        self.btn_update.pack(side="left", padx=(0, 10), pady=10)
        ctk.CTkLabel(topo, text="Filial / Emitente:", text_color=MUTED).pack(side="right", padx=(0, 6), pady=10)
        self.combo_filial = ctk.CTkComboBox(topo, width=430, height=34, values=["Carregando filiais..."],
                                            fg_color=QUADRO2, border_color=BORDA, button_color=VERDE,
                                            text_color=TEXTO, command=lambda _v: self._trocar_filial())
        self.combo_filial.pack(side="right", padx=(0, 18), pady=10)
        self.combo_filial.set("Carregando filiais...")

    def _acao_botao_update(self):
        if self._update_info and self._update_info.get("has_update"):
            self._abrir_dialogo_atualizacao(self._update_info)
        else:
            self._verificar_atualizacao(silencioso=False)

    def _verificar_atualizacao(self, silencioso=True):
        if not silencioso:
            self.btn_update.configure(state="disabled", text="Verificando...")
            self._status("Verificando atualizações no GitHub...")

        def worker():
            info = updater.verificar_atualizacao()
            self.after(0, lambda: self._ao_verificar_atualizacao(info, silencioso))

        threading.Thread(target=worker, daemon=True).start()

    def _ao_verificar_atualizacao(self, info, silencioso):
        if not info.get("ok"):
            self.btn_update.configure(state="normal", text="Verificar atualização")
            if not silencioso:
                self._status(info.get("error", "Erro ao verificar atualização."), "#e5534b")
                messagebox.showwarning("Atualização", info.get("error", "Não foi possível verificar atualizações."), parent=self)
            return

        if info.get("has_update"):
            self._update_info = info
            nova = info.get("latest_version", "")
            self.btn_update.configure(
                state="normal",
                text=f"Atualizar p/ v{nova}",
                fg_color="#d97706",
                hover_color="#f59e0b",
                border_color="#f59e0b",
                text_color="#ffffff",
            )
            self._status(f"Nova versão disponível: v{nova} (atual: v{nc.APP_VERSION}). Clique em Atualizar.", "#fbbf24")
            self._abrir_dialogo_atualizacao(info)
        else:
            self.btn_update.configure(
                state="normal",
                text="Verificar atualização",
                fg_color=QUADRO2,
                hover_color="#173a28",
                border_color=BORDA,
                text_color=MUTED,
            )
            if not silencioso:
                self._status(f"Você já está na versão mais recente (v{nc.APP_VERSION}).", "#7ee2a8")
                messagebox.showinfo(
                    "Atualização",
                    f"O Gerador NF-e Sebrae já está na versão mais recente (v{nc.APP_VERSION}).",
                    parent=self,
                )

    def _abrir_dialogo_atualizacao(self, info):
        if self._update_win is not None and self._update_win.winfo_exists():
            self._update_win.focus()
            return

        win = ctk.CTkToplevel(self)
        self._update_win = win
        win.title("Atualização Disponível")
        win.geometry("520x360")
        win.resizable(False, False)
        win.configure(fg_color=QUADRO)
        win.transient(self)
        win.grab_set()

        nova = info.get("latest_version", "")
        notas = (info.get("notes") or "Melhorias e correções de bugs.").strip()
        tamanho_mb = (info.get("asset_size") or 0) / (1024 * 1024)
        tam_txt = f" ({tamanho_mb:.1f} MB)" if tamanho_mb > 0 else ""

        ctk.CTkLabel(
            win,
            text=f"Nova versão disponível: v{nova}{tam_txt}",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#fbbf24",
        ).pack(anchor="w", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            win,
            text=f"Versão instalada: v{nc.APP_VERSION}",
            text_color=MUTED,
        ).pack(anchor="w", padx=20, pady=(0, 10))

        txt = ctk.CTkTextbox(win, height=150, fg_color=QUADRO2, border_width=1, border_color=BORDA, text_color=TEXTO)
        txt.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        txt.insert("1.0", notas)
        txt.configure(state="disabled")

        lbl_prog = ctk.CTkLabel(win, text="Clique em Atualizar agora para baixar e reiniciar automaticamente.", text_color=MUTED)
        lbl_prog.pack(anchor="w", padx=20, pady=(0, 4))
        barra = ctk.CTkProgressBar(win, fg_color=QUADRO2, progress_color=VERDE)
        barra.set(0)
        barra.pack(fill="x", padx=20, pady=(0, 12))

        botoes = ctk.CTkFrame(win, fg_color="transparent")
        botoes.pack(fill="x", padx=20, pady=(0, 16))
        btn_depois = ctk.CTkButton(
            botoes, text="Depois", width=110, fg_color=QUADRO2, hover_color="#173a28",
            border_width=1, border_color=BORDA, text_color=TEXTO, command=win.destroy,
        )
        btn_depois.pack(side="right")

        def iniciar_download():
            btn_atualizar.configure(state="disabled", text="Baixando...")
            btn_depois.configure(state="disabled")

            def on_progress(pct, downloaded, total, msg):
                def _ui():
                    if not win.winfo_exists():
                        return
                    barra.set(max(0.0, min(1.0, pct / 100.0)))
                    if total > 0:
                        lbl_prog.configure(
                            text=f"{msg} {pct}% ({downloaded / 1048576:.1f}/{total / 1048576:.1f} MB)",
                            text_color=TEXTO,
                        )
                    else:
                        lbl_prog.configure(text=msg, text_color=TEXTO)
                self.after(0, _ui)

            def on_done(vai_reiniciar, _path, msg):
                def _ui():
                    if not win.winfo_exists():
                        return
                    barra.set(1.0)
                    lbl_prog.configure(text=msg, text_color="#7ee2a8")
                    if not vai_reiniciar:
                        btn_depois.configure(state="normal", text="Fechar")
                        messagebox.showinfo("Download concluído", msg, parent=win)
                self.after(0, _ui)

            def on_error(err):
                def _ui():
                    if not win.winfo_exists():
                        return
                    lbl_prog.configure(text=err, text_color="#e5534b")
                    btn_atualizar.configure(state="normal", text="Tentar novamente")
                    btn_depois.configure(state="normal")
                self.after(0, _ui)

            updater.baixar_e_aplicar(
                download_url=info.get("download_url", ""),
                target_version=nova,
                expected_size=int(info.get("asset_size") or 0),
                on_progress=on_progress,
                on_done=on_done,
                on_error=on_error,
            )

        btn_atualizar = ctk.CTkButton(
            botoes, text="Atualizar agora", width=180, height=36,
            fg_color=VERDE, hover_color=VERDE_HOVER, text_color="#ffffff",
            font=ctk.CTkFont(weight="bold"), command=iniciar_download,
        )
        btn_atualizar.pack(side="right", padx=(0, 10))

    def _montar_abas(self):
        self.tabs = ctk.CTkTabview(self, fg_color=QUADRO, segmented_button_fg_color=QUADRO2,
                                   segmented_button_selected_color=VERDE,
                                   segmented_button_selected_hover_color=VERDE_HOVER,
                                   segmented_button_unselected_color=QUADRO2,
                                   segmented_button_unselected_hover_color="#173a28", text_color=TEXTO)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(12, 8))
        self.tab1 = self.tabs.add("Puxar Compra do iCompany")
        self.tab2 = self.tabs.add("Montar Nota Avulsa")
        self._montar_tab1()
        self._montar_tab2()

    def _nova_tree(self, parent, colunas):
        frame = ctk.CTkFrame(parent, fg_color=QUADRO2, corner_radius=10, border_width=1, border_color=BORDA)
        tree = ttk.Treeview(frame, columns=colunas, show="headings", selectmode="browse")
        for c in colunas:
            tree.heading(c, text=c)
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        return frame, tree

    def _montar_tab1(self):
        f = ctk.CTkFrame(self.tab1, fg_color="transparent")
        f.pack(fill="x", pady=(6, 8))
        ctk.CTkLabel(f, text="Nº da venda faturada:", text_color=MUTED).pack(side="left")
        self.ent_num = ctk.CTkEntry(f, width=170, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO)
        self.ent_num.pack(side="left", padx=8)
        ctk.CTkLabel(f, text="Cliente (nome ou CPF/CNPJ):", text_color=MUTED).pack(side="left", padx=(10, 0))
        self.ent_cli_busca = ctk.CTkEntry(f, width=280, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO)
        self.ent_cli_busca.pack(side="left", padx=8)
        self.ent_cli_busca.bind("<Return>", lambda _e: self._pesquisar_compras())
        self.ent_num.bind("<Return>", lambda _e: self._pesquisar_compras())
        ctk.CTkButton(f, text="Pesquisar", width=130, fg_color=VERDE, hover_color=VERDE_HOVER,
                      command=self._pesquisar_compras).pack(side="left", padx=4)
        ctk.CTkButton(f, text="Últimas vendas", width=140, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._pesquisar_ultimas).pack(side="left", padx=4)
        ctk.CTkButton(f, text="Limpar", width=90, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._limpar_busca_compras).pack(side="left", padx=4)

        frame, self.tree_compras = self._nova_tree(self.tab1, ("Fonte", "Número", "Data", "Cliente", "Valor"))
        frame.pack(fill="both", expand=True, pady=4)
        self.tree_compras.column("Fonte", width=110, stretch=False)
        self.tree_compras.column("Número", width=100, stretch=False)
        self.tree_compras.column("Data", width=100, stretch=False)
        self.tree_compras.column("Cliente", width=520)
        self.tree_compras.column("Valor", width=130, stretch=False, anchor="e")
        self.tree_compras.bind("<Double-1>", lambda _e: self._carregar_compra_selecionada())

        rodape1 = ctk.CTkFrame(self.tab1, fg_color="transparent")
        rodape1.pack(fill="x", pady=(8, 4))
        ctk.CTkButton(rodape1, text="Carregar compra selecionada", width=240, height=38,
                      fg_color=VERDE, hover_color=VERDE_HOVER, command=self._carregar_compra_selecionada).pack(side="left")
        ctk.CTkButton(rodape1, text="Editar itens (opcional)", width=180, height=38,
                      fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=lambda: self.tabs.set("Montar Nota Avulsa")).pack(side="left", padx=(8, 0))
        self.lbl_compra = ctk.CTkLabel(rodape1, text="Selecione uma compra e clique em Carregar.", text_color=MUTED)
        self.lbl_compra.pack(side="left", padx=14)

    def _montar_tab2(self):
        fcli = ctk.CTkFrame(self.tab2, fg_color="transparent")
        fcli.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(fcli, text="Cliente:", font=ctk.CTkFont(weight="bold"), text_color=TEXTO).pack(side="left")
        self.ent_cliente = ctk.CTkEntry(fcli, width=430, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO,
                                        placeholder_text="Buscar por nome, fantasia, CPF ou CNPJ...")
        self.ent_cliente.pack(side="left", padx=8, fill="x", expand=True)
        self.ent_cliente.bind("<KeyRelease>", self._agendar_busca_cliente)
        ctk.CTkButton(fcli, text="Buscar", width=100, fg_color=VERDE, hover_color=VERDE_HOVER,
                      command=self._buscar_clientes).pack(side="left", padx=4)
        ctk.CTkButton(fcli, text="Limpar cliente", width=120, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._limpar_cliente).pack(side="left", padx=4)

        frame_c, self.tree_clientes = self._nova_tree(self.tab2, ("Código", "Cliente", "Documento", "Município/UF"))
        frame_c.pack(fill="x", pady=2)
        self.tree_clientes.column("Código", width=100, stretch=False)
        self.tree_clientes.column("Cliente", width=480)
        self.tree_clientes.column("Documento", width=210, stretch=False)
        self.tree_clientes.column("Município/UF", width=260)
        self.tree_clientes.bind("<<TreeviewSelect>>", lambda _e: self._selecionar_cliente_tree())
        self.lbl_cliente = ctk.CTkLabel(self.tab2, text="Nenhum cliente selecionado.", text_color=MUTED, anchor="w")
        self.lbl_cliente.pack(fill="x", pady=(2, 6))

        fprod = ctk.CTkFrame(self.tab2, fg_color="transparent")
        fprod.pack(fill="x", pady=(4, 4))
        ctk.CTkLabel(fprod, text="Produto:", font=ctk.CTkFont(weight="bold"), text_color=TEXTO).pack(side="left")
        self.ent_produto = ctk.CTkEntry(fprod, width=430, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO,
                                        placeholder_text="Buscar por código, código de barras ou descrição...")
        self.ent_produto.pack(side="left", padx=8, fill="x", expand=True)
        self.ent_produto.bind("<KeyRelease>", self._agendar_busca_produto)
        ctk.CTkButton(fprod, text="Buscar", width=100, fg_color=VERDE, hover_color=VERDE_HOVER,
                      command=self._buscar_produtos).pack(side="left", padx=4)

        frame_p, self.tree_produtos = self._nova_tree(self.tab2, ("Código", "Descrição", "Cód. Barras", "NCM", "Preço (R$)"))
        frame_p.pack(fill="x", pady=2)
        self.tree_produtos.column("Código", width=100, stretch=False)
        self.tree_produtos.column("Descrição", width=520)
        self.tree_produtos.column("Cód. Barras", width=190, stretch=False)
        self.tree_produtos.column("NCM", width=110, stretch=False)
        self.tree_produtos.column("Preço (R$)", width=120, stretch=False, anchor="e")
        self.tree_produtos.bind("<<TreeviewSelect>>", lambda _e: self._selecionar_produto_tree())

        form = ctk.CTkFrame(self.tab2, fg_color=QUADRO2, corner_radius=10, border_width=1, border_color=BORDA)
        form.pack(fill="x", pady=(8, 4))
        campos = [("Código", "item_codigo", 90), ("Descrição", "item_descricao", 300), ("NCM", "item_ncm", 100),
                  ("Qtd", "item_quant", 70), ("Preço unit. (R$)", "item_preco", 120), ("Desconto %", "item_desconto", 90),
                  ("CFOP", "item_cfop", 80), ("CST/CSOSN", "item_cst", 100)]
        self.item_vars = {}
        for i, (titulo, nome, largura) in enumerate(campos):
            col = ctk.CTkFrame(form, fg_color="transparent")
            col.grid(row=0, column=i, padx=6, pady=(8, 2), sticky="nw")
            ctk.CTkLabel(col, text=titulo, text_color=MUTED, font=ctk.CTkFont(size=11)).pack(anchor="w")
            ent = ctk.CTkEntry(col, width=largura, fg_color=QUADRO, border_color=BORDA, text_color=TEXTO)
            ent.pack()
            self.item_vars[nome] = ent
        ctk.CTkButton(form, text="Adicionar Item", width=150, height=34, fg_color=VERDE, hover_color=VERDE_HOVER,
                      command=self._adicionar_item).grid(row=0, column=len(campos), padx=10, pady=(24, 8), sticky="sw")
        self.item_vars["item_quant"].insert(0, "1")
        self.item_vars["item_desconto"].insert(0, "0")

        frame_i, self.tree_itens = self._nova_tree(self.tab2, ("#", "Código", "Descrição", "Qtd", "Preço", "Desc %", "CFOP", "CST/CSOSN", "Total"))
        frame_i.pack(fill="both", expand=True, pady=4)
        larguras = {"#": 30, "Código": 90, "Descrição": 420, "Qtd": 70, "Preço": 100, "Desc %": 80, "CFOP": 80, "CST/CSOSN": 110, "Total": 120}
        for c, w in larguras.items():
            self.tree_itens.column(c, width=w, stretch=(c == "Descrição"))
        self.tree_itens.column("Total", anchor="e")
        self.tree_itens.column("Preço", anchor="e")

        fitem = ctk.CTkFrame(self.tab2, fg_color="transparent")
        fitem.pack(fill="x", pady=(2, 4))
        ctk.CTkButton(fitem, text="Remover item selecionado", width=220, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._remover_item).pack(side="left")
        ctk.CTkButton(fitem, text="Limpar itens", width=140, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._limpar_itens).pack(side="left", padx=8)
        self.lbl_total = ctk.CTkLabel(fitem, text="Total: R$ 0,00", font=ctk.CTkFont(size=17, weight="bold"), text_color=TEXTO)
        self.lbl_total.pack(side="right", padx=6)

    def _montar_rodape(self):
        rod = ctk.CTkFrame(self, fg_color=QUADRO, corner_radius=12, border_width=1, border_color=BORDA)
        rod.pack(fill="x", padx=14, pady=(0, 8))

        linha1 = ctk.CTkFrame(rod, fg_color="transparent")
        linha1.pack(fill="x", padx=12, pady=(8, 4))
        col1 = ctk.CTkFrame(linha1, fg_color="transparent")
        col1.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(col1, text="Forma de pagamento", text_color=MUTED).pack(anchor="w")
        self.combo_pag = ctk.CTkComboBox(col1, width=250, values=[n for n, _c in nc.FORMAS_PAGAMENTO],
                                         fg_color=QUADRO2, border_color=BORDA, button_color=VERDE, text_color=TEXTO)
        self.combo_pag.set("PIX")
        self.combo_pag.pack()
        col2 = ctk.CTkFrame(linha1, fg_color="transparent")
        col2.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(col2, text="Natureza da operação", text_color=MUTED).pack(anchor="w")
        self.ent_natop = ctk.CTkEntry(col2, width=250, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO)
        self.ent_natop.insert(0, "VENDA DE MERCADORIA")
        self.ent_natop.pack()
        col3 = ctk.CTkFrame(linha1, fg_color="transparent")
        col3.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(col3, text="Informações adicionais do fisco (infAdFisco)", text_color=MUTED).pack(anchor="w")
        self.ent_infadfisco = ctk.CTkEntry(col3, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO,
                                           placeholder_text="Opcional: informações de interesse do fisco...")
        self.ent_infadfisco.pack(fill="x")

        linha2 = ctk.CTkFrame(rod, fg_color="transparent")
        linha2.pack(fill="x", padx=12, pady=(2, 10))
        col4 = ctk.CTkFrame(linha2, fg_color="transparent")
        col4.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkLabel(col4, text="Informações complementares (infCpl)", text_color=MUTED).pack(anchor="w")
        self.ent_infcpl = ctk.CTkEntry(col4, fg_color=QUADRO2, border_color=BORDA, text_color=TEXTO,
                                       placeholder_text="Ex.: Venda balcão, pedido nº ...")
        self.ent_infcpl.pack(fill="x")
        ctk.CTkButton(linha2, text="Abrir pasta", width=120, height=42, fg_color=QUADRO2, hover_color="#173a28",
                      border_width=1, border_color=BORDA, text_color=TEXTO,
                      command=self._abrir_pasta).pack(side="left", padx=(0, 8), pady=(14, 0))
        ctk.CTkButton(linha2, text="GERAR XML PARA SEBRAE (1 CLIQUE)", width=320, height=44,
                      fg_color=VERDE, hover_color=VERDE_HOVER, text_color="#ffffff",
                      font=ctk.CTkFont(size=15, weight="bold"), command=self._gerar_xml).pack(side="left", pady=(14, 0))
        self.lbl_status = ctk.CTkLabel(self, text="Carregando filiais do iCompany...", text_color=MUTED, anchor="w")
        self.lbl_status.pack(fill="x", padx=18, pady=(0, 8))

    def _carregar_filiais(self):
        def ok(filiais):
            self.filiais = filiais
            self.filial_por_label = {}
            labels = []
            padrao = str(self.cfg.get("filial_padrao") or "").strip()
            escolhido = None
            for f in filiais:
                label = f"{f['codigo']} - {f['xFant'] or f['xNome']} ({nc.formatar_doc(f['cnpj'])})"
                self.filial_por_label[label] = f
                labels.append(label)
                if f["codigo"] == padrao:
                    escolhido = label
            self.combo_filial.configure(values=labels)
            if labels:
                self.combo_filial.set(escolhido or labels[0])
            emit = self._filial_atual()
            self._status(f"{len(filiais)} filiais carregadas. Emitente atual: {emit['codigo'] if emit else '-'} - {emit['xNome'] if emit else ''}",
                         "#7ee2a8" if emit else MUTED)
            self._pesquisar_ultimas()
        self._async(self.db.listar_filiais, ok, "Filiais")

    def _trocar_filial(self):
        self._limpar_cliente()
        self._limpar_itens()
        emit = self._filial_atual()
        if emit:
            self._status(f"Emitente: {emit['codigo']} - {emit['xNome']} (CNPJ {nc.formatar_doc(emit['cnpj'])}, IE {emit['ie'] or '-'}, CRT {emit['crt']})")
        self._pesquisar_ultimas()

    def _pesquisar_ultimas(self):
        emit = self._filial_atual()
        if not emit:
            return
        self._status("Carregando últimas vendas...")
        self._async(lambda: self.db.pesquisar_compras(emit["codigo"], limite=60),
                    self._mostrar_compras, "Compras")

    def _pesquisar_compras(self):
        emit = self._filial_atual()
        if not emit:
            messagebox.showwarning("Filial", "Aguarde o carregamento das filiais.", parent=self)
            return
        numero = self.ent_num.get().strip() or None
        termo = self.ent_cli_busca.get().strip() or None
        self._status("Pesquisando compras no iCompany...")
        self._async(lambda: self.db.pesquisar_compras(emit["codigo"], numero=numero, termo_cliente=termo, limite=60),
                    self._mostrar_compras, "Compras")

    def _mostrar_compras(self, rows):
        self.compras_atual = rows
        for iid in self.tree_compras.get_children():
            self.tree_compras.delete(iid)
        for i, r in enumerate(rows):
            data = r["data"].strftime("%d/%m/%Y") if r.get("data") else "-"
            nome = (r.get("nome") or r.get("codcli") or "").strip()
            self.tree_compras.insert("", "end", iid=str(i),
                                     values=(r["fonte"], r["numero"], data, nome, nc.money(r["valor"])))
        self._status(f"{len(rows)} compra(s) encontrada(s). Dê dois cliques ou clique em Carregar.", "#7ee2a8")

    def _limpar_busca_compras(self):
        self.ent_num.delete(0, "end")
        self.ent_cli_busca.delete(0, "end")
        self._pesquisar_ultimas()

    def _carregar_compra_selecionada(self):
        sel = self.tree_compras.selection()
        if not sel:
            messagebox.showwarning("Compra", "Selecione uma compra na lista.", parent=self)
            return
        compra_ref = self.compras_atual[int(sel[0])]
        emit = self._filial_atual()
        self._status("Carregando compra...")
        def ok(compra):
            if not compra:
                messagebox.showerror("Venda",
                                     "Venda não localizada ou não é uma venda faturada válida "
                                     "(cancelada, devolvida ou apenas pré-venda/orçamento).",
                                     parent=self)
                self._status("Venda não localizada ou inválida (cancelada/devolvida/não faturada).", "#e5534b")
                return
            if not compra.get("itens"):
                messagebox.showerror("Compra", "Compra sem itens válidos para importar.", parent=self)
                self._status("Compra sem itens.", "#e5534b")
                return
            if not compra.get("cliente"):
                messagebox.showerror("Compra", "Cliente da compra não localizado no cadastro (a_client).", parent=self)
                self._status("Cliente da compra não localizado.", "#e5534b")
                return
            self._definir_cliente(compra["cliente"])
            self.itens = [dict(i) for i in compra["itens"]]
            self._atualizar_itens()
            total = sum(nc.total_item(i)[2] for i in self.itens)
            self.lbl_compra.configure(
                text=f"✓ {compra['fonte']} nº {compra['numero']} carregada — {len(self.itens)} item(ns), R$ {nc.money(total)}. Pronta para gerar o XML!",
                text_color="#7ee2a8",
            )
            if not self.ent_infcpl.get().strip():
                self.ent_infcpl.insert(0, f"Compra {compra['fonte']} {compra['numero']} filial {emit['codigo']}")
            self._status(f"Compra carregada: {compra['cliente']['nome']} — total R$ {nc.money(total)}. Clique em GERAR XML PARA SEBRAE.", "#7ee2a8")
        self._async(lambda: self.db.carregar_compra(compra_ref["fonte"], emit["codigo"], compra_ref["numero"],
                                                    chave=compra_ref.get("chave")),
                    ok, "Compra")

    def _agendar_busca_cliente(self, _e=None):
        if self._job_cliente:
            try:
                self.after_cancel(self._job_cliente)
            except Exception:
                pass
        self._job_cliente = self.after(450, self._buscar_clientes)

    def _buscar_clientes(self):
        emit = self._filial_atual()
        termo = self.ent_cliente.get().strip()
        if not emit or len(termo) < 2:
            return
        self._async(lambda: self.db.buscar_clientes(termo, emit["codigo"]), self._mostrar_clientes, "Clientes")

    def _mostrar_clientes(self, rows):
        self.clientes_atual = rows
        for iid in self.tree_clientes.get_children():
            self.tree_clientes.delete(iid)
        for i, c in enumerate(rows):
            end = c["endereco"]
            mun = f"{end['xMun']}/{end['UF']} ({c['cMun']})" if c["cMun"] else "-"
            self.tree_clientes.insert("", "end", iid=str(i), values=(c["codigo"], c["nome"], nc.formatar_doc(c["doc"]), mun))

    def _selecionar_cliente_tree(self):
        sel = self.tree_clientes.selection()
        if sel:
            self._definir_cliente(self.clientes_atual[int(sel[0])])

    def _definir_cliente(self, cliente):
        self.cliente = cliente
        end = cliente["endereco"]
        doc_ok = nc.validar_cpf_cnpj(cliente["doc"])
        endereco = (f"{end['xLgr']}, {end['nro']} {end['xCpl']} - {end['xBairro']} - "
                    f"{end['xMun']}/{end['UF']} - CEP {end['CEP']} - IBGE {cliente['cMun'] or '-'}")
        self.lbl_cliente.configure(
            text=f"{cliente['nome']} | {cliente['doc_tipo']} {nc.formatar_doc(cliente['doc'])} "
                 f"({'válido' if doc_ok else 'DOC INVÁLIDO'}) | IE: {cliente['ie'] or '-'} (indIEDest {cliente['ind_ie']}) | {endereco}",
            text_color=TEXTO if doc_ok else "#e5534b")

    def _limpar_cliente(self):
        self.cliente = None
        self.lbl_cliente.configure(text="Nenhum cliente selecionado.", text_color=MUTED)

    def _agendar_busca_produto(self, _e=None):
        if self._job_produto:
            try:
                self.after_cancel(self._job_produto)
            except Exception:
                pass
        self._job_produto = self.after(450, self._buscar_produtos)

    def _buscar_produtos(self):
        emit = self._filial_atual()
        termo = self.ent_produto.get().strip()
        if not emit or len(termo) < 2:
            return
        self._async(lambda: self.db.buscar_produtos(termo, emit["codigo"]), self._mostrar_produtos, "Produtos")

    def _mostrar_produtos(self, rows):
        self.produtos_atual = rows
        for iid in self.tree_produtos.get_children():
            self.tree_produtos.delete(iid)
        for i, p in enumerate(rows):
            self.tree_produtos.insert("", "end", iid=str(i),
                                      values=(p["codigo"], p["descricao"], p["codbar"], p["ncm"] or "-", nc.money(p["preco"])))

    def _selecionar_produto_tree(self):
        sel = self.tree_produtos.selection()
        if not sel:
            return
        prod = self.produtos_atual[int(sel[0])]
        self.produto_sel = prod
        emit = self._filial_atual()
        v = self.item_vars
        v["item_codigo"].delete(0, "end"); v["item_codigo"].insert(0, prod["codigo"])
        v["item_descricao"].delete(0, "end"); v["item_descricao"].insert(0, prod["descricao"])
        v["item_ncm"].delete(0, "end"); v["item_ncm"].insert(0, prod["ncm"])
        v["item_preco"].delete(0, "end"); v["item_preco"].insert(0, str(prod["preco"]).replace(".", ","))
        v["item_cfop"].delete(0, "end"); v["item_cfop"].insert(0, prod["cfop"])
        v["item_cst"].delete(0, "end")
        v["item_cst"].insert(0, "102" if emit and emit["crt"] in ("1", "2") else prod["cst"])
        if not v["item_quant"].get().strip():
            v["item_quant"].insert(0, "1")

    def _adicionar_item(self):
        if not self.produto_sel:
            messagebox.showwarning("Item", "Busque e selecione um produto primeiro.", parent=self)
            return
        v = self.item_vars
        try:
            quant = _dec_entrada(v["item_quant"].get(), "1")
            preco = _dec_entrada(v["item_preco"].get(), "0")
            desc = _dec_entrada(v["item_desconto"].get(), "0")
        except ValueError as e:
            messagebox.showwarning("Item", str(e), parent=self)
            return
        if quant <= 0:
            messagebox.showwarning("Item", "Quantidade deve ser maior que zero.", parent=self)
            return
        emit = self._filial_atual()
        item = dict(self.produto_sel)
        item.update({
            "descricao": v["item_descricao"].get().strip() or self.produto_sel["descricao"],
            "ncm": nc.dig(v["item_ncm"].get()),
            "quant": quant, "preco": preco, "desconto_perc": desc,
            "cfop": nc.dig(v["item_cfop"].get()) or self.produto_sel["cfop"],
        })
        cst_txt = nc.dig(v["item_cst"].get())
        if emit and emit["crt"] in ("1", "2"):
            item["cst"] = cst_txt or "102"
        else:
            item["cst"] = nc.cst00(cst_txt or self.produto_sel["cst"])
        self.itens.append(item)
        self._atualizar_itens()
        self._status(f"Item {item['codigo']} adicionado. {len(self.itens)} item(ns) na nota.", "#7ee2a8")

    def _atualizar_itens(self):
        for iid in self.tree_itens.get_children():
            self.tree_itens.delete(iid)
        total = Decimal(0)
        for i, item in enumerate(self.itens, start=1):
            _bruto, _desc, liquido = nc.total_item(item)
            total += liquido
            self.tree_itens.insert("", "end", iid=str(i - 1),
                                   values=(i, item["codigo"], item["descricao"], nc.dec(item["quant"]),
                                           nc.money(item["preco"]), nc.money(item["desconto_perc"]),
                                           item["cfop"], item["cst"], nc.money(liquido)))
        self.lbl_total.configure(text=f"Total: R$ {nc.money(total)}")

    def _remover_item(self):
        sel = self.tree_itens.selection()
        if not sel:
            messagebox.showwarning("Item", "Selecione um item na lista para remover.", parent=self)
            return
        del self.itens[int(sel[0])]
        self._atualizar_itens()

    def _limpar_itens(self):
        self.itens = []
        self._atualizar_itens()

    def _abrir_pasta(self):
        pasta = self.cfg["pasta_saida"]
        try:
            os.makedirs(pasta, exist_ok=True)
            os.startfile(pasta)
        except Exception as e:
            messagebox.showerror("Pasta", str(e), parent=self)

    def _gerar_xml(self):
        emit = self._filial_atual()
        if not emit:
            messagebox.showwarning("Filial", "Selecione a filial/emitente.", parent=self)
            return
        if not self.cliente:
            messagebox.showwarning("Cliente", "Selecione um cliente (aba Montar Nota Avulsa ou carregue uma compra).", parent=self)
            self.tabs.set("Montar Nota Avulsa")
            return
        if not nc.validar_cpf_cnpj(self.cliente["doc"]):
            messagebox.showerror("Cliente", f"CPF/CNPJ inválido: {nc.formatar_doc(self.cliente['doc'])}", parent=self)
            return
        if len(nc.dig(self.cliente["cMun"])) != 7:
            messagebox.showerror("Cliente", "Código IBGE do município do cliente deve ter 7 dígitos.", parent=self)
            return
        if len(nc.dig(emit["cMun"])) != 7:
            messagebox.showerror("Emitente", "Código IBGE do município do emitente deve ter 7 dígitos. Verifique o cadastro da filial.", parent=self)
            return
        if not self.itens:
            messagebox.showerror("Itens", "Adicione pelo menos 1 item à nota.", parent=self)
            return
        sem_ncm = [i for i in self.itens if len(nc.dig(i.get("ncm"))) != 8]
        if sem_ncm:
            codigos = ", ".join(str(i["codigo"]) for i in sem_ncm)
            messagebox.showwarning("NCM",
                                   f"Itens sem NCM válido (8 dígitos): {codigos}.\nSerá preenchido 00000000 nesses itens.",
                                   parent=self)
        natop = self.ent_natop.get().strip() or "VENDA DE MERCADORIA"
        pag_nome = self.combo_pag.get()
        pag_cod = dict(nc.FORMAS_PAGAMENTO).get(pag_nome, "99")
        infcpl = self.ent_infcpl.get().strip()
        infadfisco = self.ent_infadfisco.get().strip()
        cliente = self.cliente
        itens = [dict(i) for i in self.itens]
        pasta = self.cfg["pasta_saida"]
        self._status("Gerando XML...")

        def gerar():
            os.makedirs(pasta, exist_ok=True)
            xml, chave = nc.montar_xml(emit, cliente, itens, pag_cod, natop, infcpl,
                                       int(self.cfg.get("ambiente", 2)),
                                       agora=datetime.now().astimezone(),
                                       senha_cert=self.cfg.get("certificado_senha", "teste123"),
                                       infadfisco=infadfisco)
            xml = nc.minificar_xml(xml)
            caminho = os.path.join(pasta, nc.nome_arquivo_xml(cliente["doc"]))
            with open(caminho, "w", encoding="utf-8", newline="") as fh:
                fh.write(xml)
            return caminho, chave

        def ok(resultado):
            caminho, chave = resultado
            self._status(f"XML gerado: {caminho}", "#7ee2a8")
            messagebox.showinfo("XML gerado", f"Arquivo salvo em:\n{caminho}\n\nChave: {chave}", parent=self)
            if messagebox.askyesno("Sebrae", "Abrir a pasta dos XMLs agora?", parent=self):
                self._abrir_pasta()

        self._async(gerar, ok, "Gerar XML")


if __name__ == "__main__":
    app = App()
    app.mainloop()
