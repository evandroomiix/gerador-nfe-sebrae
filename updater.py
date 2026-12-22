# -*- coding: utf-8 -*-
"""
Auto-updater via GitHub Releases para o Gerador NF-e Sebrae.
Consulta a última release pública, baixa o novo .exe com progresso
e substitui/reinicia o executável em execução no Windows.
"""
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import nfe_core as nc


def parse_version(tag):
    """Converte tags como 'v1.1.0' ou '1.2' em tupla numérica comparável."""
    cleaned = str(tag or "").strip().lstrip("vV")
    nums = re.findall(r"\d+", cleaned)
    if not nums:
        return (0, 0, 0)
    parts = [int(n) for n in nums[:4]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(remote_tag, local_version=None):
    """Retorna True se remote_tag for estritamente maior que local_version."""
    local = local_version or nc.APP_VERSION
    return parse_version(remote_tag) > parse_version(local)


def _selecionar_asset_exe(assets):
    """Encontra o asset .exe principal da release (ignorando o instalador Setup-*)."""
    if not assets:
        return None
    alvo = nc.EXE_ASSET_NAME.lower()
    for a in assets:
        if str(a.get("name", "")).lower() == alvo:
            return a
    for a in assets:
        nome = str(a.get("name", "")).lower()
        if nome.endswith(".exe") and not nome.startswith("setup"):
            return a
    for a in assets:
        if str(a.get("name", "")).lower().endswith(".exe"):
            return a
    return None


def _criar_ssl_context():
    """Cria contexto SSL usando o bundle do certifi embutido no .exe e os certificados
    raiz do Windows, evitando erro CERTIFICATE_VERIFY_FAILED no PyInstaller."""
    ca_file = None
    try:
        import certifi
        ca_path = certifi.where()
        if ca_path and os.path.exists(ca_path):
            ca_file = ca_path
    except Exception:
        pass
    if not ca_file:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = os.path.join(meipass, "certifi", "cacert.pem")
            if os.path.exists(cand):
                ca_file = cand

    ctx = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()
    if os.name == "nt":
        pem_parts = []
        for store in ("ROOT", "CA"):
            try:
                for cert_bytes, enc, _trust in ssl.enum_certificates(store):
                    if enc == "x509_asn":
                        pem_parts.append(ssl.DER_cert_to_PEM_cert(cert_bytes))
            except Exception:
                pass
        if pem_parts:
            try:
                ctx.load_verify_locations(cadata="\n".join(pem_parts))
            except Exception:
                for pem in pem_parts:
                    try:
                        ctx.load_verify_locations(cadata=pem)
                    except Exception:
                        pass
    return ctx


def verificar_atualizacao(timeout=6.0):
    """Consulta a última release no GitHub e compara com nc.APP_VERSION."""
    url = f"https://api.github.com/repos/{nc.GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GeradorNFeSebrae/{nc.APP_VERSION}",
        },
    )
    try:
        ctx = _criar_ssl_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8")) or {}
        tag = str(data.get("tag_name") or "").strip()
        latest_clean = tag.lstrip("vV") or nc.APP_VERSION
        asset = _selecionar_asset_exe(data.get("assets") or [])
        has_update = is_newer_version(tag, nc.APP_VERSION) and asset is not None
        return {
            "ok": True,
            "has_update": has_update,
            "current_version": nc.APP_VERSION,
            "latest_version": latest_clean,
            "tag_name": tag,
            "release_name": str(data.get("name") or tag or f"v{latest_clean}"),
            "notes": str(data.get("body") or "").strip(),
            "html_url": str(data.get("html_url") or ""),
            "published_at": str(data.get("published_at") or ""),
            "download_url": str(asset.get("browser_download_url") or "") if asset else "",
            "asset_name": str(asset.get("name") or nc.EXE_ASSET_NAME) if asset else "",
            "asset_size": int(asset.get("size") or 0) if asset else 0,
            "is_frozen": bool(getattr(sys, "frozen", False)),
        }
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "has_update": False,
                "current_version": nc.APP_VERSION,
                "latest_version": nc.APP_VERSION,
                "message": "Nenhuma release publicada encontrada.",
            }
        return {
            "ok": False,
            "has_update": False,
            "current_version": nc.APP_VERSION,
            "error": f"Erro HTTP ao verificar atualizações: {exc.code}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "has_update": False,
            "current_version": nc.APP_VERSION,
            "error": (
                f"Não foi possível verificar atualizações: {exc}"
                + (" (verifique data/hora do Windows ou proxy da rede)" if "CERTIFICATE_VERIFY_FAILED" in str(exc) else "")
            ),
        }


def _pasta_gravavel(caminho_dir):
    teste = os.path.join(caminho_dir, f"._write_test_{os.getpid()}")
    try:
        with open(teste, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(teste)
        return True
    except OSError:
        return False


def _criar_script_substituicao(temp_exe, target_exe, pid):
    """Cria um .bat temporário silencioso que aguarda o .exe antigo liberar,
    substitui pelo novo (sem apagar em caso de falha) e reinicia com ambiente limpo."""
    bat_path = os.path.join(tempfile.gettempdir(), f"atualizar_gerador_nfe_{pid}.bat")
    log_path = os.path.join(tempfile.gettempdir(), "gerador_nfe_update.log")
    conteudo = f"""@echo off
chcp 65001 >nul
set "_MEIPASS2="
set "_PYI_APPLICATION_HOME_DIR="
set "_PYI_ARCHIVE_FILE="
set "_PYI_PARENT_PROCESS_LEVEL="
set "_PYI_SPLASH_IPC="
set "SRC={temp_exe}"
set "DST={target_exe}"
set "LOG={log_path}"
set /a TENTATIVAS=0

echo [%date% %time%] Iniciando troca: "%SRC%" -> "%DST%" > "%LOG%"
ping -n 3 127.0.0.1 >nul

:COPY_LOOP
set /a TENTATIVAS+=1
copy /Y "%SRC%" "%DST%" >> "%LOG%" 2>&1
if not errorlevel 1 goto COPY_OK
if %TENTATIVAS% LSS 20 (
    ping -n 2 127.0.0.1 >nul
    goto COPY_LOOP
)
echo [%date% %time%] FALHA ao substituir apos %TENTATIVAS% tentativas. >> "%LOG%"
start "" "%DST%"
(goto) 2>nul & del "%~f0"
exit /b 1

:COPY_OK
echo [%date% %time%] Atualizacao concluida com sucesso na tentativa %TENTATIVAS%! >> "%LOG%"
del /F /Q "%SRC%" >nul 2>&1
start "" "%DST%"
(goto) 2>nul & del "%~f0"
exit /b 0
"""
    with open(bat_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(conteudo)
    return bat_path


def validar_url_github(download_url):
    prefixo_ok = f"https://github.com/{nc.GITHUB_REPO}/"
    return bool(download_url and str(download_url).startswith(prefixo_ok))


def baixar_e_aplicar(download_url, target_version, expected_size=0, on_progress=None, on_done=None, on_error=None):
    """Baixa o novo executável em thread de fundo e aplica a troca automática (se frozen)."""
    if not validar_url_github(download_url):
        if on_error:
            on_error("URL de download inválida (não pertence ao repositório oficial).")
        return

    def worker():
        temp_exe = os.path.join(tempfile.gettempdir(), f"GeradorNFe_Sebrae_update_{target_version}.exe")
        try:
            if on_progress:
                on_progress(0, 0, expected_size or 0, "Conectando ao GitHub...")
            req = urllib.request.Request(
                download_url,
                headers={"User-Agent": f"GeradorNFeSebrae/{nc.APP_VERSION}"},
            )
            ctx = _criar_ssl_context()
            with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
                total = int(resp.headers.get("Content-Length") or expected_size or 0)
                downloaded = 0
                with open(temp_exe, "wb") as fh:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        pct = int((downloaded * 100) / total) if total > 0 else 0
                        if pct > 99 and total > 0 and downloaded < total:
                            pct = 99
                        if on_progress:
                            on_progress(min(pct, 100), downloaded, total, "Baixando nova versão...")

            if not os.path.exists(temp_exe) or os.path.getsize(temp_exe) < 1024 * 1024:
                raise RuntimeError("O arquivo baixado parece incompleto ou inválido.")

            if getattr(sys, "frozen", False):
                target_exe = os.path.abspath(sys.executable)
                bat_path = _criar_script_substituicao(temp_exe, target_exe, os.getpid())
                if on_done:
                    on_done(True, temp_exe, "Atualização baixada! Reiniciando aplicativo...")

                def executar_troca():
                    time.sleep(0.8)
                    precisa_admin = (os.name == "nt") and (not _pasta_gravavel(os.path.dirname(target_exe)))
                    if precisa_admin:
                        try:
                            import ctypes
                            # Eleva apenas o cmd.exe de troca quando instalado em Program Files sem permissao
                            rc = ctypes.windll.shell32.ShellExecuteW(
                                None, "runas", "cmd.exe", f'/c "{bat_path}"', None, 0
                            )
                            if rc > 32:
                                os._exit(0)
                        except Exception:
                            pass
                    env = dict(os.environ)
                    for k in list(env.keys()):
                        if k.startswith("_MEI") or k.startswith("_PYI"):
                            env.pop(k, None)
                    kwargs = {
                        "stdin": subprocess.DEVNULL,
                        "stdout": subprocess.DEVNULL,
                        "stderr": subprocess.DEVNULL,
                        "close_fds": True,
                        "env": env,
                    }
                    if os.name == "nt":
                        si = subprocess.STARTUPINFO()
                        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                        si.wShowWindow = 0  # SW_HIDE
                        kwargs["startupinfo"] = si
                        kwargs["creationflags"] = (
                            subprocess.CREATE_NO_WINDOW
                            | subprocess.CREATE_NEW_PROCESS_GROUP
                        )
                    subprocess.Popen(["cmd.exe", "/c", bat_path], **kwargs)
                    os._exit(0)

                threading.Thread(target=executar_troca, daemon=True).start()
            else:
                if on_done:
                    on_done(
                        False,
                        temp_exe,
                        f"Download concluído em:\n{temp_exe}\n\n"
                        "A substituição automática funciona apenas no executável (.exe) compilado.",
                    )
        except Exception as exc:
            try:
                if os.path.exists(temp_exe):
                    os.remove(temp_exe)
            except OSError:
                pass
            if on_error:
                on_error(f"Falha ao atualizar: {exc}")

    threading.Thread(target=worker, daemon=True).start()
