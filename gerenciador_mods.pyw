# -*- coding: utf-8 -*-
"""
Gerenciador de Mods - The Sims 4
Lista, classifica, diagnostica e ajuda a atualizar os mods do The Sims 4.
Somente bibliotecas padrao do Python (tkinter, urllib, zipfile...).
"""
import os
import re
import sys
import csv
import json
import html
import time
import queue
import shutil
import struct
import ctypes
import hashlib
import zipfile
import threading
import subprocess
import webbrowser
import urllib.parse
import urllib.request
from datetime import datetime

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_NAME = "Gerenciador de Mods - The Sims 4"
APP_VERSION = "1.0"
if getattr(sys, "frozen", False):
    # Versao .exe (PyInstaller): recursos embutidos ficam em _MEIPASS e os dados do usuario em %APPDATA%
    RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "GerenciadorModsSims4")
    os.makedirs(APP_DIR, exist_ok=True)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    RES_DIR = APP_DIR
DATA_FILE = os.path.join(APP_DIR, "dados_mods.json")      # links, notas, verificacoes
CACHE_FILE = os.path.join(APP_DIR, "cache_analise.json")  # cache da analise dos .package
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
DISABLED_DIRNAME = "Mods_Desativados"

MOD_EXTS = {".package", ".ts4script"}
TRAY_EXTS = {".trayitem", ".blueprint", ".bpi", ".hhi", ".sgi", ".householdbinary", ".room", ".rmi"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z"}

# --------------------------------------------------------------------------------------
# Base de criadores conhecidos (prefixo do arquivo -> criador, site oficial)
# --------------------------------------------------------------------------------------
KNOWN_CREATORS = [
    (r"^mc_|mccmdcenter|mccc", "Deaderpool (MC Command Center)", "https://deaderpool-mccc.com/"),
    (r"littlemssam|^!?lms_", "LittleMsSam", "https://lms-mods.com/"),
    (r"lot51", "Lot 51", "https://lot51.cc/"),
    (r"wonderfulwhims|turbodriver|^ww_|turbolib", "TURBODRIVER (WonderfulWhims)", "https://wonderfulwhims.com/"),
    (r"basemental", "Basemental", "https://basementalcc.com/"),
    (r"twistedmexi|betterexceptions|^tmex", "TwistedMexi", "https://twistedmexi.com/"),
    (r"weerbesu|ui_?cheats", "weerbesu (UI Cheats Extension)", "https://www.patreon.com/weerbesu"),
    (r"zerbu", "Zerbu", "https://zerbu.tumblr.com/"),
]

# Tipos de recurso DBPF do The Sims 4
T_CASP = 0x034AEECB
T_OBJD = 0xC0DB5AE7
T_COBJ = 0x319E4F1D
T_CLIP = 0x6B20C4F3
T_STBL = 0x220557DA
T_SIMDATA = 0x545AC67A
T_SKINTONE = 0x0354796A
T_CASPRESET = 0xEAA32ADD
T_SIMPRESET = 0x105205BA
TUNING_TYPES = {
    0x0333406C, 0x03B33DDF, 0x0C772E27, 0xE882D22F, 0xCB5FDDC7, 0x6017E896,
    0x339BC5BD, 0x7DF2169C, 0x62E94D38, 0xB61DE6B4, 0xE5105066, 0x5B02819E,
    0x48C28979, 0xDEBAFB73, 0x0904DF10, 0x598F28E7, 0x9DB989FD, 0xC020FCAD,
}

CAS_KEYWORDS = [
    (("hair", "cabelo", "bangs", "updo", "ponytail", "braid"), "Cabelo"),
    (("eyebrow", "brows", "brow"), "Sobrancelha"),
    (("eyelash", "lashes", "eyelashes"), "Cílios"),
    (("lip",), "Lábios"),
    (("blush", "eyeliner", "makeup", "facepaint", "lipstick", "eyeshadow", "contour", "highlighter"), "Maquiagem"),
    (("eyes", "eye", "iris", "contacts"), "Olhos"),
    (("skin", "skintone", "overlay", "freckles", "puppyface", "nosemask", "mouth crease"), "Pele/Detalhes"),
    (("tattoo",), "Tatuagem"),
    (("preset", "body preset", "slider"), "Preset"),
    (("dress", "outfit", "jumpsuit", "fullbody", "costume", "set"), "Roupa completa"),
    (("top", "shirt", "tshirt", "t-shirt", "sweater", "jacket", "hoodie", "blouse", "polo", "turtleneck", "coat", "vest"), "Parte de cima"),
    (("bottom", "jeans", "pants", "trousers", "shorts", "skirt", "leggings"), "Parte de baixo"),
    (("shoes", "sneaker", "boots", "heels", "sandals", "socks"), "Sapatos"),
    (("earring", "necklace", "ring", "bracelet", "glasses", "hat", "acc", "piercing", "horns", "nails"), "Acessório"),
]


def win_documents_folder():
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # CSIDL_PERSONAL
        if buf.value:
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def detect_sims_folder():
    home = os.path.expanduser("~")
    bases = [win_documents_folder(), os.path.join(home, "Documents"), os.path.join(home, "Documentos"),
             os.path.join(home, "OneDrive", "Documents"), os.path.join(home, "OneDrive", "Documentos")]
    for b in bases:
        for name in ("The Sims 4", "Os Sims 4", "Los Sims 4", "Die Sims 4", "Les Sims 4"):
            p = os.path.join(b, "Electronic Arts", name)
            if os.path.isdir(os.path.join(p, "Mods")) or os.path.isfile(os.path.join(p, "Options.ini")):
                return p
    return ""


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0


def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def game_is_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TS4_x64.exe", "/NH"], capture_output=True,
                             text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "TS4_x64.exe".lower() in out.lower()
    except Exception:
        return False


# --------------------------------------------------------------------------------------
# Analise de arquivos
# --------------------------------------------------------------------------------------
def read_dbpf_types(path):
    """Le o indice de um .package (DBPF 2.x) e devolve {tipo: quantidade}. None se invalido."""
    with open(path, "rb") as f:
        h = f.read(96)
        if len(h) < 96 or h[:4] != b"DBPF":
            return None
        count = struct.unpack_from("<I", h, 36)[0]
        pos_low = struct.unpack_from("<I", h, 40)[0]
        size = struct.unpack_from("<I", h, 44)[0]
        pos = struct.unpack_from("<I", h, 64)[0] or pos_low
        if count == 0 or size == 0:
            return {}
        f.seek(pos)
        data = f.read(size)
    counts = {}
    try:
        flags = struct.unpack_from("<I", data, 0)[0]
        off = 4
        ctype = None
        if flags & 1:
            ctype = struct.unpack_from("<I", data, off)[0]
            off += 4
        if flags & 2:
            off += 4
        if flags & 4:
            off += 4
        for _ in range(count):
            if flags & 1:
                t = ctype
            else:
                t = struct.unpack_from("<I", data, off)[0]
                off += 4
            if not flags & 2:
                off += 4
            if not flags & 4:
                off += 4
            off += 8  # instance low + posicao
            fsize = struct.unpack_from("<I", data, off)[0]
            off += 8  # tamanho + tamanho descomprimido
            if fsize & 0x80000000:
                off += 4
            counts[t] = counts.get(t, 0) + 1
    except struct.error:
        pass
    return counts


def cas_subcategory(name):
    low = re.sub(r"[_\-\.]+", " ", name.lower())
    words = set(re.findall(r"[a-z]+", low))
    for keys, label in CAS_KEYWORDS:
        for k in keys:
            if (" " in k and k in low) or k in words:
                return label
    return ""


def classify_package(name, counts):
    low = name.lower()
    if counts is None:
        return "Inválido", "Arquivo não é um .package válido (corrompido ou incompleto)"
    casp = counts.get(T_CASP, 0)
    objd = counts.get(T_OBJD, 0) + counts.get(T_COBJ, 0)
    clip = counts.get(T_CLIP, 0)
    stbl = counts.get(T_STBL, 0)
    tuning = sum(v for k, v in counts.items() if k in TUNING_TYPES) + counts.get(T_SIMDATA, 0)
    presets = counts.get(T_SKINTONE, 0) + counts.get(T_CASPRESET, 0) + counts.get(T_SIMPRESET, 0)
    parts = []
    if casp: parts.append(f"{casp} itens de CAS")
    if objd: parts.append(f"{objd} objetos")
    if clip: parts.append(f"{clip} animações")
    if tuning: parts.append(f"{tuning} recursos de tuning")
    if stbl: parts.append(f"{stbl} tabelas de texto")
    if presets: parts.append(f"{presets} presets/tons de pele")
    total = sum(counts.values())
    summary = (", ".join(parts) or "sem recursos reconhecidos") + f" — {total} recursos no total"

    is_translation = bool(re.search(r"(_|\b)(por_br|pt_br|ptbr|spa_es|esp|fre_fr|ger_de|ita_it|translation|traducao)(_|\b)", low))
    if is_translation and stbl and not casp and not objd and not clip:
        return "Tradução", summary
    if clip and not casp and not objd:
        return "Poses / Animações", summary
    if "pose" in low and clip:
        return "Poses / Animações", summary
    if casp:
        sub = cas_subcategory(name)
        return ("CAS • " + sub) if sub else "CAS (aparência)", summary
    if presets:
        return "CAS • Preset/Pele", summary
    if objd:
        return "Objetos / Construção", summary
    if tuning:
        return "Gameplay (tuning)", summary
    if stbl:
        return "Tradução" if is_translation else "Textos (STBL)", summary
    return "Outro", summary


def analyze_script(path):
    try:
        if os.path.isdir(path):
            files = [f for _, _, fs in os.walk(path) for f in fs]
            return f"Script extraído em pasta ({len(files)} arquivos)"
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        pyc = sum(1 for n in names if n.endswith(".pyc"))
        py = sum(1 for n in names if n.endswith(".py"))
        tops = sorted({n.split("/")[0] for n in names if "/" in n})[:6]
        s = f"{pyc} .pyc, {py} .py"
        if tops:
            s += " — módulos: " + ", ".join(tops)
        return s
    except zipfile.BadZipFile:
        return "ERRO: arquivo .ts4script corrompido"
    except Exception as e:
        return f"Não foi possível ler ({e})"


VER_PATTERNS = [
    re.compile(r"(?i)(?:^|[\s_\-\.\(\[~])ver(?:sion|s[aã]o)?[\s_\-\.]?(\d+(?:[\._]\d+){0,3}[a-z]?)(?![\d])"),
    re.compile(r"(?i)(?:^|[\s_\-\.\(\[~])v[\s_\-\.]?(\d+(?:[\._]\d+){1,3}[a-z]?)(?![\d])"),
    re.compile(r"(?<![\d])(20\d{2}[\._]\d{1,2}[\._]\d{1,2})(?![\d])"),
    re.compile(r"(?<![\d\.A-Za-z])(\d+(?:\.\d+){1,3}[a-z]?)(?![\d\.])"),
]


def parse_version(rel_path):
    parts = rel_path.replace("\\", "/").split("/")
    candidates = [os.path.splitext(parts[-1])[0]] + list(reversed(parts[:-1]))
    for text in candidates:
        for pat in VER_PATTERNS:
            m = pat.search(text)
            if m:
                return m.group(1).replace("_", ".")
    return ""


def version_tuple(v):
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums)


def guess_creator(rel_path):
    name = os.path.basename(rel_path)
    low = rel_path.lower().replace("\\", "/")
    for pat, creator, url in KNOWN_CREATORS:
        for piece in low.split("/"):
            if re.search(pat, piece):
                return creator, url
    m = re.match(r"^[!\d_\s\-]*[\(\[]([^\)\]]{2,30})[\)\]]", name)
    if m:
        return m.group(1).strip(), ""
    m = re.match(r"^[!\d_\s\-]*([A-Za-z][A-Za-z0-9]{2,24})[_\-\s]", name)
    if m:
        return m.group(1), ""
    return "", ""


# --------------------------------------------------------------------------------------
# Verificacao de atualizacoes (heuristica sobre a pagina do mod)
# --------------------------------------------------------------------------------------
def fetch_page_text(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/131.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.8,pt-BR;q=0.6"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read(4_000_000)
        charset = r.headers.get_content_charset() or "utf-8"
    txt = raw.decode(charset, errors="replace")
    txt = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", txt)
    txt = re.sub(r"(?s)<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def find_versions_in_text(text, local_version):
    found = set()
    for m in re.finditer(r"(?i)(?:v(?:ersion)?\s?)?(\d+(?:\.\d+){1,3})", text):
        vt = version_tuple(m.group(1))
        if len(vt) >= 3 and vt[0] == 1 and vt[1] >= 90:
            continue  # parece versao do proprio jogo (ex.: 1.130.84), nao do mod
        found.add(m.group(1))
    lt = version_tuple(local_version)
    if not lt:
        return sorted(found, key=version_tuple)[-5:], None
    same_shape = [v for v in found
                  if version_tuple(v) and version_tuple(v)[0] == lt[0]
                  and abs(len(version_tuple(v)) - len(lt)) <= 1]
    same_shape.sort(key=version_tuple)
    newest = same_shape[-1] if same_shape else None
    return same_shape[-5:], newest


# --------------------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------------------
class ModItem:
    __slots__ = ("key", "rel", "name", "abs_path", "status", "ext", "kind", "summary", "size", "mtime",
                 "version", "creator", "known_url", "issues", "is_dir")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))
        if self.issues is None:
            self.issues = []


class Scanner:
    def __init__(self, sims_dir, cache, progress_cb=None):
        self.sims_dir = sims_dir
        self.mods_dir = os.path.join(sims_dir, "Mods")
        self.disabled_dir = os.path.join(sims_dir, DISABLED_DIRNAME)
        self.cache = cache
        self.progress_cb = progress_cb

    def _collect(self, base, status):
        entries = []
        if not os.path.isdir(base):
            return entries
        for root, dirs, files in os.walk(base):
            # pastas .ts4script extraidas contam como um mod so
            for d in list(dirs):
                if d.lower().endswith(".ts4script"):
                    entries.append((os.path.join(root, d), status, True))
                    dirs.remove(d)
            for fn in files:
                entries.append((os.path.join(root, fn), status, False))
        return entries

    def scan(self):
        entries = self._collect(self.mods_dir, "Ativo") + self._collect(self.disabled_dir, "Desativado")
        items, others = [], []
        seen_keys = set()
        total = len(entries)
        for i, (path, status, is_dir) in enumerate(entries):
            if self.progress_cb and i % 25 == 0:
                self.progress_cb(i, total)
            base = self.mods_dir if status == "Ativo" else self.disabled_dir
            rel = os.path.relpath(path, base)
            ext = ".ts4script" if is_dir else os.path.splitext(path)[1].lower()
            if ext not in MOD_EXTS:
                others.append((rel, ext, status, path))
                continue
            try:
                st = os.stat(path)
                size = dir_size(path) if is_dir else st.st_size
                mtime = st.st_mtime
            except OSError:
                continue
            ck = f"{path}|{size}|{int(mtime)}"
            cached = self.cache.get(ck)
            if cached:
                kind, summary = cached
            elif ext == ".ts4script":
                kind, summary = "Script mod", analyze_script(path)
            else:
                try:
                    counts = read_dbpf_types(path)
                except Exception:
                    counts = None
                kind, summary = classify_package(os.path.basename(path), counts)
            self.cache[ck] = [kind, summary]
            creator, url = guess_creator(rel)
            key = rel.replace("\\", "/").lower()
            if key in seen_keys:  # mesmo caminho em Mods e em Mods_Desativados
                key += "|desativado"
            seen_keys.add(key)
            items.append(ModItem(key=key, rel=rel, name=os.path.basename(path),
                                 abs_path=path, status=status, ext=ext, kind=kind, summary=summary, size=size,
                                 mtime=mtime, version=parse_version(rel), creator=creator, known_url=url,
                                 is_dir=is_dir))
        if self.progress_cb:
            self.progress_cb(total, total)
        diags = self.diagnose(items, others)
        return items, others, diags

    def diagnose(self, items, others):
        """Retorna lista de dicts: sev, title, detail, key, fix, data, fixdesc."""
        d = []

        def add(sev, title, detail, key=None, fix=None, data=None, fixdesc=""):
            d.append({"sev": sev, "title": title, "detail": detail, "key": key, "fix": fix, "data": data,
                      "fixdesc": fixdesc or ("Resolver manualmente (veja a descrição)." if not fix else "")})

        opt = os.path.join(self.sims_dir, "Options.ini")
        if os.path.isfile(opt):
            txt = open(opt, encoding="utf-8", errors="replace").read().lower()
            if re.search(r"modsdisabled\s*=\s*1", txt):
                add("ERRO", "Mods desativados nas opções do jogo",
                    "Ative em Opções do Jogo > Outros > 'Ativar conteúdo personalizado e mods'.",
                    fixdesc="Ativar dentro do jogo.")
            if re.search(r"scriptmodsenabled\s*=\s*0", txt):
                add("ERRO", "Mods de script desativados nas opções do jogo",
                    "Ative em Opções do Jogo > Outros > 'Mods de script permitidos'.", fixdesc="Ativar dentro do jogo.")
        if not os.path.isfile(os.path.join(self.mods_dir, "Resource.cfg")):
            add("INFO", "Resource.cfg ausente na pasta Mods",
                "O jogo costuma recriá-lo ao iniciar; normalmente não é problema.", fixdesc="Nada a fazer.")

        active = [it for it in items if it.status == "Ativo"]
        for it in active:
            rel = it.rel.replace("\\", "/")
            depth = rel.count("/")
            if it.ext == ".ts4script" and depth > 1:
                new_rel = rel.split("/")[0] + "/" + it.name
                it.issues.append("Script em subpasta profunda demais — NÃO será carregado")
                add("ERRO", f"Script não será carregado: {it.name}",
                    f"Mods/{rel}\nArquivos .ts4script só são carregados até 1 subpasta dentro de Mods.\n"
                    f"Correção: mover para Mods/{new_rel}", it.key, "move_mods", [(it.abs_path, new_rel)],
                    "Move o script 1 nível acima (para onde o jogo lê).")
            if it.ext == ".package" and depth > 5:
                new_rel = rel.split("/")[0] + "/" + it.name
                it.issues.append("Mais de 5 subpastas — o jogo não carrega")
                add("ERRO", f"Package profundo demais: {it.name}", f"Mods/{rel}\nO jogo lê no máximo 5 níveis de subpastas.",
                    it.key, "move_mods", [(it.abs_path, new_rel)], "Move o arquivo para um nível que o jogo lê.")
            if it.kind == "Inválido":
                it.issues.append("Arquivo inválido/corrompido")
                add("ERRO", f"Arquivo corrompido: {it.name}", f"Mods/{rel}\nBaixe de novo ou remova.", it.key,
                    "isolate", [(it.abs_path, it.rel)], "Isola (desativa) o arquivo corrompido.")
            elif it.size == 0:
                it.issues.append("Arquivo vazio (0 bytes)")
                add("ERRO", f"Arquivo vazio: {it.name}", f"Mods/{rel}", it.key, "isolate", [(it.abs_path, it.rel)],
                    "Isola (desativa) o arquivo vazio.")
            if it.is_dir:
                it.issues.append("Script extraído em pasta")
                add("AVISO", f"Script extraído: {it.name}",
                    f"Mods/{rel}\nUm .ts4script deve ser um arquivo, não uma pasta. Pode não funcionar; "
                    "o ideal é reinstalar a partir do download original.", it.key, "isolate", [(it.abs_path, it.rel)],
                    "Isola (desativa) a pasta — só faça isso se o mod não estiver funcionando.")
            if it.ext == ".ts4script" and "corrompido" in it.summary.lower():
                it.issues.append("Script corrompido")
                add("ERRO", f"Script corrompido: {it.name}", f"Mods/{rel}", it.key, "isolate",
                    [(it.abs_path, it.rel)], "Isola (desativa) o script corrompido.")

        # duplicados por nome
        by_name = {}
        for it in active:
            by_name.setdefault(it.name.lower(), []).append(it)
        dup_keys = set()
        for name, group in by_name.items():
            if len(group) > 1:
                group.sort(key=lambda g: (g.mtime, g.rel.count(os.sep)), reverse=True)
                locs = "\n".join("  • Mods/" + g.rel.replace("\\", "/") + "   (" +
                                 datetime.fromtimestamp(g.mtime).strftime("%d/%m/%Y") + (", MAIS NOVO — fica)" if i == 0 else ")")
                                 for i, g in enumerate(group))
                add("ERRO" if group[0].ext == ".ts4script" else "AVISO", f"Mod duplicado: {group[0].name}",
                    f"O mesmo arquivo está em {len(group)} lugares (conflito):\n{locs}", group[0].key,
                    "isolate", [(g.abs_path, g.rel) for g in group[1:]],
                    "Mantém a cópia mais nova e desativa as outras.")
                for g in group:
                    g.issues.append(f"Duplicado ({len(group)} cópias com o mesmo nome)")
                    dup_keys.add(g.key)
        # duplicados por conteudo (mesmo tamanho -> hash)
        by_size = {}
        for it in active:
            if it.key not in dup_keys and not it.is_dir and it.size > 0:
                by_size.setdefault(it.size, []).append(it)
        for size, group in by_size.items():
            if len(group) < 2:
                continue
            by_hash = {}
            for it in group:
                try:
                    h = hashlib.md5()
                    with open(it.abs_path, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 20), b""):
                            h.update(chunk)
                    by_hash.setdefault(h.hexdigest(), []).append(it)
                except OSError:
                    pass
            for hgroup in by_hash.values():
                if len(hgroup) > 1:
                    hgroup.sort(key=lambda g: g.mtime, reverse=True)
                    locs = "\n".join("  • Mods/" + g.rel.replace("\\", "/") for g in hgroup)
                    add("AVISO", f"Conteúdo idêntico: {hgroup[0].name}",
                        f"{len(hgroup)} arquivos com conteúdo idêntico e nomes diferentes:\n{locs}", hgroup[0].key,
                        "isolate", [(g.abs_path, g.rel) for g in hgroup[1:]], "Mantém um e desativa as cópias.")
                    for g in hgroup:
                        g.issues.append("Conteúdo idêntico a outro arquivo")

        tray = []
        for rel, ext, status, path in others:
            if status != "Ativo":
                continue
            if ext in ARCHIVE_EXTS:
                low = rel.lower()
                if ext == ".zip" and low.endswith(".ts4script.zip"):
                    desc = "Renomeia para .ts4script (é um script com '.zip' sobrando no nome)."
                    why = "Este arquivo é um script de mod que ficou com '.zip' no final do nome — o jogo não o carrega."
                else:
                    desc = "Extrai os mods (.package/.ts4script) para uma pasta e desativa o compactado."
                    why = "O jogo não lê arquivos .zip/.rar/.7z — os mods de dentro dele NÃO estão funcionando."
                add("ERRO", f"Compactado na pasta Mods: {os.path.basename(rel)}", f"Mods/{rel.replace(os.sep, '/')}\n{why}",
                    None, "archive", [(path, rel)], desc)
            elif ext in TRAY_EXTS:
                tray.append((path, rel))
        if tray:
            folders = sorted({os.path.dirname(r).replace("\\", "/") or "(raiz da pasta Mods)" for _, r in tray})
            add("AVISO", f"{len(tray)} arquivos de Galeria/Tray (casas, lotes, Sims) na pasta Mods",
                "Arquivos .trayitem/.blueprint/.bpi/.hhi/.sgi/.householdbinary/.room/.rmi pertencem à pasta "
                "'Tray' (Documentos\\Electronic Arts\\The Sims 4\\Tray). Na pasta Mods eles não aparecem na "
                "Galeria.\n\nLocais:\n" + "\n".join("  • " + f for f in folders), None, "tray", tray,
                "Move os arquivos para a pasta Tray (aparecem na Galeria/Biblioteca).")
        return d

def parse_exception_files(sims_dir):
    """Lê lastException*.txt e devolve lista de dicts."""
    res = []
    try:
        names = [n for n in os.listdir(sims_dir) if n.lower().startswith(("lastexception", "lastuiexception"))
                 and n.lower().endswith(".txt")]
    except OSError:
        return res
    for n in names:
        p = os.path.join(sims_dir, n)
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        plain = html.unescape(txt)
        when = re.search(r"<createtime>(.*?)</createtime>", plain)
        data = re.search(r"<desyncdata>(.*?)(?:</desyncdata>|$)", plain, re.S)
        body = (data.group(1) if data else plain).replace("\r", "")
        first = body.strip().split("\n")[0][:300]
        mods = sorted(set(m.strip() for m in re.findall(r"([^\\/:\"<>\n]+\.ts4script)", body, re.I)))
        hints = []
        for pat, label in [(r"turbolib|wonderfulwhims|\\ww\\", "WonderfulWhims/TurboLib"),
                           (r"mc_cmd|mccc|deaderpool", "MC Command Center"),
                           (r"lot51", "Lot 51"), (r"littlemssam", "LittleMsSam")]:
            if re.search(pat, body, re.I):
                hints.append(label)
        res.append({"file": n, "path": p, "when": when.group(1) if when else
                    datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M:%S"),
                    "first": first, "mods": mods, "hints": hints, "body": body})
    res.sort(key=lambda r: r["when"], reverse=True)
    return res


# --------------------------------------------------------------------------------------
# Categorias e operacoes com arquivos
# --------------------------------------------------------------------------------------
CAT_ESTETICA = "🎨 Estética (CC)"
CAT_GAMEPLAY = "⚙ Gameplay / Scripts"
CAT_OUTROS = "📄 Outros"


def category_of(kind):
    if kind.startswith("CAS") or kind in ("Objetos / Construção", "Poses / Animações"):
        return CAT_ESTETICA
    if kind in ("Script mod", "Gameplay (tuning)"):
        return CAT_GAMEPLAY
    return CAT_OUTROS


def send_to_recycle_bin(paths):
    """Envia arquivos/pastas para a Lixeira do Windows (recuperáveis). Retorna True se deu certo."""
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                    ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_void_p)]

    if not paths:
        return True
    buf = ctypes.create_unicode_buffer("\0".join(os.path.abspath(p) for p in paths) + "\0\0")
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, ctypes.cast(buf, ctypes.c_void_p), None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return r == 0 and not op.fAnyOperationsAborted


def unique_dst(dst):
    if not os.path.exists(dst):
        return dst
    root, ext = os.path.splitext(dst)
    if root.lower().endswith(".ts4script"):
        root, ext = root[:-10], root[-10:] + ext
    n = 2
    while os.path.exists(f"{root} ({n}){ext}"):
        n += 1
    return f"{root} ({n}){ext}"


def remove_empty_parents(path, stop):
    d = os.path.dirname(path)
    while os.path.normcase(os.path.abspath(d)) != os.path.normcase(os.path.abspath(stop)) \
            and os.path.isdir(d) and not os.listdir(d):
        os.rmdir(d)
        d = os.path.dirname(d)


def move_path(src, dst, src_base, overwrite_ok=False):
    """Move src -> dst (cria pastas). Se dst existir usa um nome livre. Retorna o destino final."""
    if not os.path.exists(src):
        raise FileNotFoundError(f"não encontrado: {src}")
    if not overwrite_ok:
        dst = unique_dst(dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(src, dst)
    remove_empty_parents(src, src_base)
    return dst


def _fix_garbled(name, archive_stem):
    """Nomes com acentos às vezes saem estragados ao extrair .rar; tenta recuperar pelo nome do compactado."""
    stem, ext = os.path.splitext(name)
    if all(ord(c) < 128 and c not in "?" for c in stem):
        return name
    norm = lambda s: "".join(c if ord(c) < 128 and c not in "?" else "." for c in s)
    a, b = norm(stem), norm(archive_stem)
    if len(a) == len(b) and all(x == y or "." in (x, y) for x, y in zip(a, b)):
        return archive_stem + ext
    return name


def extract_mod_archive(archive_path, mods_dir, tmp_root):
    """Extrai os arquivos de mod de um .zip/.rar/.7z para Mods/<pasta>. Retorna (lista de destinos, pasta)."""
    rel = os.path.relpath(archive_path, mods_dir)
    parts = rel.replace("\\", "/").split("/")
    stem = os.path.basename(archive_path)
    stem = re.sub(r"(?i)\.(zip|rar|7z)$", "", stem)
    low = os.path.basename(archive_path).lower()

    # caso 1: script com ".zip" sobrando no nome
    if low.endswith(".ts4script.zip"):
        with zipfile.ZipFile(archive_path) as z:
            if not any(n.endswith((".pyc", ".py")) for n in z.namelist()):
                raise ValueError("o .zip não contém um script válido")
        target_dir = os.path.join(mods_dir, parts[0]) if len(parts) > 1 else mods_dir
        dst = unique_dst(os.path.join(target_dir, stem))
        shutil.move(archive_path, dst)
        return [dst], target_dir

    # caso 2: compactado com mods dentro
    target_dir = os.path.join(mods_dir, parts[0]) if len(parts) > 1 else os.path.join(mods_dir, stem)
    tmp = os.path.join(tmp_root, f"extrair_{int(time.time() * 1000)}")
    os.makedirs(tmp, exist_ok=True)
    try:
        if low.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as z:
                z.extractall(tmp)
        else:
            tar = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
            r = subprocess.run([tar, "-xf", archive_path, "-C", tmp], capture_output=True, text=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if not any(fs for _, _, fs in os.walk(tmp)):
                raise RuntimeError("não foi possível extrair (" + (r.stderr.strip()[:200] or "formato não suportado") +
                                   "). Extraia manualmente com 7-Zip/WinRAR.")
        moved = []
        for root, _, files in os.walk(tmp):
            for fn in files:
                ext = os.path.splitext(fn)[1].lower()
                if ext in MOD_EXTS:
                    good = _fix_garbled(fn, stem)
                    dst = unique_dst(os.path.join(target_dir, good))
                    os.makedirs(target_dir, exist_ok=True)
                    shutil.move(os.path.join(root, fn), dst)
                    moved.append(dst)
        if not moved:
            raise RuntimeError("o compactado não tem arquivos .package/.ts4script")
        return moved, target_dir
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------------------
# Interface
# --------------------------------------------------------------------------------------
class App(tk.Tk):
    COLS = ("categoria", "tipo", "criador", "versao", "status", "atualizacao", "tamanho", "data")
    HEAD = {"categoria": "Categoria", "tipo": "Tipo", "criador": "Criador", "versao": "Versão", "status": "Status",
            "atualizacao": "Atualização", "tamanho": "Tamanho", "data": "Modificado em"}
    WIDTH = {"categoria": 140, "tipo": 150, "criador": 140, "versao": 80, "status": 85, "atualizacao": 150, "tamanho": 75, "data": 120}

    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME}  v{APP_VERSION}")
        self.geometry("1380x800")
        self.minsize(1000, 600)
        try:
            self.iconbitmap(os.path.join(RES_DIR, "icone.ico"))
        except Exception:
            pass
        self.config_data = load_json(CONFIG_FILE, {})
        self.data = load_json(DATA_FILE, {})
        self.cache = load_json(CACHE_FILE, {})
        self.sims_dir = self.config_data.get("sims_dir") or detect_sims_folder()
        self.items, self.others, self.diags, self.exceptions = [], [], [], []
        self.by_key = {}
        self.sort_state = ("#0", False)
        self.checked = set()
        self.q = queue.Queue()
        self.busy = False

        self._style()
        self._build()
        self.after(100, self._poll)
        if not self.sims_dir:
            self.after(300, self.choose_folder)
        else:
            self.after(200, self.rescan)

    # ---------------- estilo/layout ----------------
    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        self.configure(bg="#eef3f0")
        s.configure(".", font=("Segoe UI", 10), background="#eef3f0")
        s.configure("Treeview", rowheight=24, font=("Segoe UI", 10), fieldbackground="white")
        s.configure("Treeview.Heading", font=("Segoe UI Semibold", 10), background="#2e8b57", foreground="white")
        s.map("Treeview.Heading", background=[("active", "#3aa36a")])
        s.map("Treeview", background=[("selected", "#2e8b57")], foreground=[("selected", "white")])
        s.configure("Top.TFrame", background="#1f6f45")
        s.configure("Top.TLabel", background="#1f6f45", foreground="white", font=("Segoe UI Semibold", 15))
        s.configure("Sub.TLabel", background="#1f6f45", foreground="#d6f5e3", font=("Segoe UI", 10))
        s.configure("TButton", padding=(8, 4))
        s.configure("Accent.TButton", background="#2e8b57", foreground="white")
        s.map("Accent.TButton", background=[("active", "#3aa36a")])
        s.configure("TNotebook.Tab", padding=(14, 6), font=("Segoe UI Semibold", 10))

    def _build(self):
        top = ttk.Frame(self, style="Top.TFrame", padding=(14, 10))
        top.pack(fill="x")
        ttk.Label(top, text="◆ Gerenciador de Mods — The Sims 4", style="Top.TLabel").pack(side="left")
        self.lbl_info = ttk.Label(top, text="", style="Sub.TLabel")
        self.lbl_info.pack(side="right")

        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        buttons = [
            ("🔄 Reescanear", self.rescan),
            ("📂 Pasta Mods", lambda: self.open_path(os.path.join(self.sims_dir, "Mods"))),
            ("⏯ Ativar/Desativar", self.toggle_selected),
            ("🌐 Abrir link", self.open_link),
            ("🔎 Pesquisar online", self.search_online),
            ("⬆ Verificar atualizações", self.check_updates),
            ("📤 Exportar lista", self.export_csv),
            ("🧹 Limpar cache do jogo", self.clear_cache),
            ("⚙ Pasta do jogo", self.choose_folder),
        ]
        for txt, cmd in buttons:
            ttk.Button(bar, text=txt, command=cmd).pack(side="left", padx=2)

        flt = ttk.Frame(self, padding=(10, 0, 10, 6))
        flt.pack(fill="x")
        ttk.Label(flt, text="Buscar:").pack(side="left")
        self.var_search = tk.StringVar()
        e = ttk.Entry(flt, textvariable=self.var_search, width=34)
        e.pack(side="left", padx=(4, 12))
        self.var_search.trace_add("write", lambda *a: self._schedule_refresh())
        ttk.Label(flt, text="Tipo:").pack(side="left")
        self.var_kind = tk.StringVar(value="Todos")
        self.cb_kind = ttk.Combobox(flt, textvariable=self.var_kind, state="readonly", width=24, values=["Todos"])
        self.cb_kind.pack(side="left", padx=(4, 12))
        self.cb_kind.bind("<<ComboboxSelected>>", lambda e: self.refresh_tree())
        ttk.Label(flt, text="Mostrar:").pack(side="left")
        self.var_show = tk.StringVar(value="Todos")
        cb = ttk.Combobox(flt, textvariable=self.var_show, state="readonly", width=26,
                          values=["Todos", "Somente marcados", "Somente ativos", "Somente desativados", "Com problemas",
                                  "Com possível atualização", "Com link cadastrado", "Scripts (mods de gameplay)"])
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_tree())
        self.var_flat = tk.BooleanVar(value=False)
        ttk.Checkbutton(flt, text="Lista plana (sem pastas)", variable=self.var_flat,
                        command=self.refresh_tree).pack(side="left", padx=12)

        cat = ttk.Frame(self, padding=(10, 0, 10, 6))
        cat.pack(fill="x")
        ttk.Label(cat, text="Categoria:", font=("Segoe UI Semibold", 10)).pack(side="left")
        self.var_cat = tk.StringVar(value="Todas")
        self.cat_buttons = {}
        for c in ("Todas", CAT_ESTETICA, CAT_GAMEPLAY, CAT_OUTROS):
            b = ttk.Radiobutton(cat, text=c, value=c, variable=self.var_cat, style="Toolbutton",
                                command=self.refresh_tree)
            b.pack(side="left", padx=3)
            self.cat_buttons[c] = b

        batch = ttk.Frame(self, padding=(10, 0, 10, 6))
        batch.pack(fill="x")
        self.lbl_checked = ttk.Label(batch, text="☑ 0 marcados", font=("Segoe UI Semibold", 10), foreground="#1f6f45")
        self.lbl_checked.pack(side="left", padx=(0, 8))
        for txt, cmd in (("Marcar seleção", self.check_selection), ("Marcar todos visíveis", self.check_visible),
                         ("Desmarcar todos", self.uncheck_all)):
            ttk.Button(batch, text=txt, command=cmd).pack(side="left", padx=2)
        ttk.Separator(batch, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(batch, text="⏸ Desativar marcados", command=lambda: self.batch_move("Desativado")).pack(side="left", padx=2)
        ttk.Button(batch, text="▶ Ativar marcados", command=lambda: self.batch_move("Ativo")).pack(side="left", padx=2)
        ttk.Button(batch, text="🗑 Apagar marcados (Lixeira)", command=self.batch_delete).pack(side="left", padx=2)
        ttk.Label(batch, text="  Dica: clique no ☐ ao lado do nome ou tecle Espaço.",
                  foreground="#566573").pack(side="left")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(0, 4))

        # ---- aba mods
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="  Mods  ")
        pw = ttk.PanedWindow(tab, orient="horizontal")
        pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw)
        pw.add(left, weight=3)
        self.tree = ttk.Treeview(left, columns=self.COLS, selectmode="extended")
        self.tree.heading("#0", text="Nome", command=lambda: self.sort_by("#0"))
        self.tree.column("#0", width=380, minwidth=200)
        for c in self.COLS:
            self.tree.heading(c, text=self.HEAD[c], command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=self.WIDTH[c], minwidth=50, anchor="w")
        ys = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree.tag_configure("folder", font=("Segoe UI Semibold", 10), foreground="#1f6f45")
        self.tree.tag_configure("disabled", foreground="#9a9a9a")
        self.tree.tag_configure("problem", background="#ffe9e0")
        self.tree.tag_configure("update", background="#e3f6e9")
        self.img_off, self.img_on, self.img_part = self._make_check_images()
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", lambda e: (self.check_selection(toggle=True), "break")[1])
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_details())
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Button-3>", self._context_menu)

        right = ttk.Frame(pw, padding=(8, 0, 0, 0))
        pw.add(right, weight=2)
        self.txt_det = tk.Text(right, wrap="word", height=16, font=("Segoe UI", 10), relief="flat",
                               bg="white", padx=10, pady=8)
        self.txt_det.pack(fill="both", expand=True)
        self.txt_det.tag_configure("h", font=("Segoe UI Semibold", 13), foreground="#1f6f45")
        self.txt_det.tag_configure("b", font=("Segoe UI Semibold", 10))
        self.txt_det.tag_configure("err", foreground="#c0392b")
        self.txt_det.tag_configure("ok", foreground="#1e8449")
        self.txt_det.configure(state="disabled")

        edit = ttk.LabelFrame(right, text="Seus dados deste mod", padding=8)
        edit.pack(fill="x", pady=(8, 0))
        ttk.Label(edit, text="Link (página de download):").grid(row=0, column=0, sticky="w")
        self.var_link = tk.StringVar()
        ttk.Entry(edit, textvariable=self.var_link).grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        ttk.Label(edit, text="Versão mais recente conhecida (opcional):").grid(row=2, column=0, sticky="w")
        self.var_latest = tk.StringVar()
        ttk.Entry(edit, textvariable=self.var_latest, width=18).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(edit, text="Notas:").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.txt_notes = tk.Text(edit, height=3, font=("Segoe UI", 10), wrap="word")
        self.txt_notes.grid(row=4, column=0, columnspan=3, sticky="ew")
        bf = ttk.Frame(edit)
        bf.grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(bf, text="💾 Salvar", style="Accent.TButton", command=self.save_details).pack(side="left")
        ttk.Button(bf, text="Abrir link", command=self.open_link).pack(side="left", padx=4)
        ttk.Button(bf, text="Verificar este", command=lambda: self.check_updates(only_selected=True)).pack(side="left")
        ttk.Button(bf, text="Explorer", command=self.reveal_selected).pack(side="left", padx=4)
        edit.columnconfigure(0, weight=1)

        # ---- aba diagnostico
        tab2 = ttk.Frame(self.nb)
        self.nb.add(tab2, text="  Diagnóstico  ")
        pw2 = ttk.PanedWindow(tab2, orient="vertical")
        pw2.pack(fill="both", expand=True)
        f2 = ttk.Frame(pw2)
        pw2.add(f2, weight=3)
        dbar = ttk.Frame(tab2, padding=(0, 4))
        dbar.pack(fill="x", before=pw2)
        ttk.Button(dbar, text="🔧 Resolver selecionado(s)", style="Accent.TButton",
                   command=lambda: self.fix_diags(selected=True)).pack(side="left", padx=2)
        ttk.Button(dbar, text="🔧 Resolver todos", command=lambda: self.fix_diags(selected=False)).pack(side="left", padx=2)
        ttk.Button(dbar, text="🚫 Isolar o(s) mod(s) envolvido(s)", command=self.isolate_diag_mods).pack(side="left", padx=2)
        ttk.Button(dbar, text="☑ Marcar mod(s) na lista", command=self.check_diag_mods).pack(side="left", padx=2)
        ttk.Label(dbar, text="  Nada é apagado: \"isolar\" move para a pasta Mods_Desativados (dá para reativar).",
                  foreground="#566573").pack(side="left")
        self.tree_diag = ttk.Treeview(f2, columns=("grav", "titulo", "acao"), show="headings",
                                      selectmode="extended")
        self.tree_diag.heading("grav", text="Gravidade")
        self.tree_diag.heading("titulo", text="Problema")
        self.tree_diag.heading("acao", text="O que o botão Resolver faz")
        self.tree_diag.column("grav", width=90, stretch=False)
        self.tree_diag.column("titulo", width=520)
        self.tree_diag.column("acao", width=480)
        ys2 = ttk.Scrollbar(f2, orient="vertical", command=self.tree_diag.yview)
        self.tree_diag.configure(yscrollcommand=ys2.set)
        self.tree_diag.pack(side="left", fill="both", expand=True)
        ys2.pack(side="right", fill="y")
        self.tree_diag.tag_configure("ERRO", foreground="#c0392b")
        self.tree_diag.tag_configure("AVISO", foreground="#b9770e")
        self.tree_diag.tag_configure("INFO", foreground="#566573")
        self.tree_diag.bind("<<TreeviewSelect>>", self._diag_select)
        self.tree_diag.bind("<Double-1>", self._diag_goto)
        self.txt_diag = tk.Text(pw2, height=8, wrap="word", font=("Consolas", 10), bg="white", padx=8, pady=6)
        pw2.add(self.txt_diag, weight=1)
        ttk.Label(tab2, text="Dica: dê dois cliques num problema para localizar o mod na lista.",
                  foreground="#566573").pack(anchor="w", pady=2)

        # ---- aba erros do jogo
        tab3 = ttk.Frame(self.nb)
        self.nb.add(tab3, text="  Erros do jogo  ")
        pw3 = ttk.PanedWindow(tab3, orient="vertical")
        pw3.pack(fill="both", expand=True)
        f3 = ttk.Frame(pw3)
        pw3.add(f3, weight=1)
        self.tree_exc = ttk.Treeview(f3, columns=("quando", "arquivo", "mods", "erro"), show="headings")
        for c, t, w in (("quando", "Quando", 150), ("arquivo", "Arquivo", 200), ("mods", "Mods citados", 260),
                        ("erro", "Erro", 600)):
            self.tree_exc.heading(c, text=t)
            self.tree_exc.column(c, width=w)
        self.tree_exc.pack(fill="both", expand=True)
        self.tree_exc.bind("<<TreeviewSelect>>", self._exc_select)
        self.txt_exc = tk.Text(pw3, wrap="none", font=("Consolas", 9), bg="white", padx=8, pady=6)
        pw3.add(self.txt_exc, weight=2)
        ef = ttk.Frame(tab3)
        ef.pack(fill="x", pady=3)
        ttk.Button(ef, text="🚫 Isolar mods citados no erro", style="Accent.TButton",
                   command=self.isolate_exception_mods).pack(side="left", padx=(0, 4))
        ttk.Button(ef, text="🗄 Arquivar relatório selecionado", command=lambda: self.archive_exceptions(False)).pack(side="left", padx=2)
        ttk.Button(ef, text="🗄 Arquivar todos", command=lambda: self.archive_exceptions(True)).pack(side="left", padx=(2, 12))
        ttk.Button(ef, text="Abrir relatório do Better Exceptions",
                   command=lambda: self.open_path(os.path.join(self.sims_dir, "BE-ExceptionReport.html"))).pack(side="left")
        ttk.Button(ef, text="Abrir pasta do jogo", command=lambda: self.open_path(self.sims_dir)).pack(side="left", padx=4)

        # ---- barra de status
        sb = ttk.Frame(self, padding=(10, 2))
        sb.pack(fill="x", side="bottom")
        self.lbl_status = ttk.Label(sb, text="Pronto.")
        self.lbl_status.pack(side="left")
        self.pb = ttk.Progressbar(sb, length=260, mode="determinate")
        self.pb.pack(side="right")

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Marcar / desmarcar", command=lambda: self.check_selection(toggle=True))
        self.menu.add_command(label="Ativar / Desativar", command=self.toggle_selected)
        self.menu.add_command(label="Abrir link", command=self.open_link)
        self.menu.add_command(label="Pesquisar online", command=self.search_online)
        self.menu.add_command(label="Verificar atualização", command=lambda: self.check_updates(only_selected=True))
        self.menu.add_separator()
        self.menu.add_command(label="Mostrar no Explorer", command=self.reveal_selected)
        self.menu.add_command(label="Apagar (Lixeira)", command=self.delete_selected)

    # ---------------- infraestrutura ----------------
    def _poll(self):
        try:
            while True:
                fn = self.q.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def ui(self, fn):
        self.q.put(fn)

    def set_status(self, text):
        self.lbl_status.configure(text=text)

    def _schedule_refresh(self):
        if hasattr(self, "_rf_job"):
            self.after_cancel(self._rf_job)
        self._rf_job = self.after(250, self.refresh_tree)

    def open_path(self, p):
        if p and os.path.exists(p):
            os.startfile(p)
        else:
            messagebox.showwarning(APP_NAME, f"Não encontrado:\n{p}")

    # ---------------- escaneamento ----------------
    def rescan(self):
        if self.busy:
            return
        if not self.sims_dir or not os.path.isdir(self.sims_dir):
            self.choose_folder()
            return
        self.busy = True
        self.set_status("Analisando mods...")

        def prog(i, n):
            self.ui(lambda: (self.pb.configure(maximum=max(n, 1), value=i),
                             self.set_status(f"Analisando mods... {i}/{n}")))

        def work():
            try:
                items, others, diags = Scanner(self.sims_dir, self.cache, prog).scan()
                exc = parse_exception_files(self.sims_dir)
                live = {it.abs_path for it in items}
                self.cache = {k: v for k, v in self.cache.items() if k.split("|")[0] in live}
                save_json(CACHE_FILE, self.cache)
                self.ui(lambda: self._scan_done(items, others, diags, exc))
            except Exception as e:
                err = str(e)
                self.ui(lambda: (messagebox.showerror(APP_NAME, f"Erro ao analisar:\n{err}"),
                                 self.set_status("Erro na análise.")))
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, items, others, diags, exc):
        self.items, self.others, self.diags, self.exceptions = items, others, diags, exc
        self.by_key = {it.key: it for it in items}
        self.checked &= set(self.by_key)
        kinds = sorted({it.kind for it in items})
        self.cb_kind.configure(values=["Todos"] + kinds)
        if self.var_kind.get() not in ["Todos"] + kinds:
            self.var_kind.set("Todos")
        self.refresh_tree()
        self._fill_diag()
        self._fill_exc()
        self._update_info()
        n_err = sum(1 for d in diags if d["sev"] == "ERRO")
        self.set_status(f"Análise concluída: {len(items)} mods, {n_err} erro(s) e "
                        f"{sum(1 for d in diags if d['sev'] == 'AVISO')} aviso(s) no Diagnóstico.")

    def _update_info(self):
        ver = ""
        try:
            ver = open(os.path.join(self.sims_dir, "GameVersion.txt"), "rb").read().decode("latin-1")
            ver = re.search(r"\d+\.\d+\.\d+\.\d+", ver).group(0)
        except Exception:
            pass
        act = sum(1 for i in self.items if i.status == "Ativo")
        scripts = sum(1 for i in self.items if i.ext == ".ts4script" and i.status == "Ativo")
        total_size = sum(i.size for i in self.items if i.status == "Ativo")
        running = "   •   ⚠ JOGO ABERTO" if game_is_running() else ""
        self.lbl_info.configure(text=f"Jogo v{ver or '?'}   •   {act} ativos ({scripts} scripts)   •   "
                                     f"{len(self.items) - act} desativados   •   {human_size(total_size)}{running}")

    # ---------------- arvore ----------------
    def _entry(self, key):
        return self.data.get(key, {})

    def _update_label(self, it):
        e = self._entry(it.key)
        latest = e.get("latest", "")
        if latest and it.version and version_tuple(latest) > version_tuple(it.version):
            return f"⬆ Nova: {latest}"
        if e.get("page_changed"):
            return "⚠ Página mudou"
        if e.get("last_check"):
            return "✓ Verificado"
        return ""

    def _matches(self, it):
        q = self.var_search.get().strip().lower()
        if q and q not in it.rel.lower() and q not in (it.creator or "").lower() and q not in it.kind.lower() \
                and q not in self._entry(it.key).get("notes", "").lower():
            return False
        k = self.var_kind.get()
        if k != "Todos" and it.kind != k:
            return False
        c = self.var_cat.get()
        if c != "Todas" and category_of(it.kind) != c:
            return False
        s = self.var_show.get()
        if s == "Somente marcados" and it.key not in self.checked:
            return False
        if s == "Somente ativos" and it.status != "Ativo":
            return False
        if s == "Somente desativados" and it.status != "Desativado":
            return False
        if s == "Com problemas" and not it.issues:
            return False
        if s == "Com possível atualização" and not self._update_label(it).startswith(("⬆", "⚠")):
            return False
        if s == "Com link cadastrado" and not (self._entry(it.key).get("link") or it.known_url):
            return False
        if s == "Scripts (mods de gameplay)" and it.ext != ".ts4script":
            return False
        return True

    def refresh_tree(self):
        sel = set(self.tree.selection())
        open_nodes = {iid for iid in self._all_nodes() if self.tree.item(iid, "open")}
        self.tree.delete(*self.tree.get_children())
        flat = self.var_flat.get() or bool(self.var_search.get().strip())
        shown = 0
        folders = {}
        for it in sorted(self.items, key=lambda i: i.rel.lower()):
            if not self._matches(it):
                continue
            shown += 1
            parent = ""
            if not flat:
                parts = it.rel.replace("\\", "/").split("/")[:-1]
                path = ""
                for p in parts:
                    path = f"{path}/{p}" if path else p
                    iid = "dir:" + path.lower()
                    if iid not in folders:
                        self.tree.insert(parent, "end", iid=iid, text="📁 " + p, open=iid in open_nodes,
                                         image=self.img_off, values=("", "Pasta", "", "", "", "", "", ""),
                                         tags=("folder",))
                        folders[iid] = [0, 0]
                    folders[iid][0] += 1
                    folders[iid][1] += it.size
                    parent = iid
            icon = "🧩 " if it.ext == ".ts4script" else "📦 "
            tags = []
            if it.status == "Desativado":
                tags.append("disabled")
            upd = self._update_label(it)
            if it.issues:
                tags.append("problem")
            elif upd.startswith("⬆"):
                tags.append("update")
            text = icon + (it.rel.replace("\\", "/") if flat else it.name)
            if it.issues:
                text = "❗ " + text
            self.tree.insert(parent, "end", iid=it.key, text=text, tags=tuple(tags),
                             image=self.img_on if it.key in self.checked else self.img_off, values=(
                category_of(it.kind), it.kind, it.creator or "", it.version or "", it.status, upd, human_size(it.size),
                datetime.fromtimestamp(it.mtime).strftime("%d/%m/%Y %H:%M")))
        for iid, (n, size) in folders.items():
            self.tree.set(iid, "tipo", f"Pasta ({n} itens)")
            self.tree.set(iid, "tamanho", human_size(size))
        col, rev = self.sort_state
        if col != "#0" or rev:
            self._sort_children("", col, rev)
        keep = [s for s in sel if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)
        self._refresh_folder_checks()
        self._update_cat_counts()
        self.set_status(f"Mostrando {shown} de {len(self.items)} mods.")

    # ---------------- marcadores (checkbox) ----------------
    def _make_check_images(self):
        def box(kind):
            img = tk.PhotoImage(width=18, height=16)
            img.put("{" + " ".join(["#ffffff"] * 18) + "}", to=(0, 0, 18, 16))
            border = "#2e8b57"
            for i in range(1, 15):
                img.put(border, (1, i)); img.put(border, (14, i)); img.put(border, (i, 1)); img.put(border, (i, 14))
            if kind == "on":
                img.put("#2e8b57", to=(2, 2, 14, 14))
                for x, y in [(4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5)]:
                    img.put("#ffffff", to=(x, y, x + 1, y + 2))
            elif kind == "part":
                img.put("#2e8b57", to=(4, 7, 12, 9))
            return img
        return box("off"), box("on"), box("part")

    def _on_tree_click(self, event):
        elem = self.tree.identify_element(event.x, event.y)
        iid = self.tree.identify_row(event.y)
        if iid and "image" in str(elem):
            self._toggle_check_node(iid)
            return "break"

    def _node_items(self, iid):
        """Mods (visíveis) sob um nó da árvore."""
        if not iid.startswith("dir:"):
            return [iid] if iid in self.by_key else []
        out = []
        for c in self.tree.get_children(iid):
            out.extend(self._node_items(c))
        return out

    def _toggle_check_node(self, iid):
        keys = self._node_items(iid)
        if not keys:
            return
        if all(k in self.checked for k in keys):
            self.checked.difference_update(keys)
        else:
            self.checked.update(keys)
        self._apply_check_images(keys)

    def _apply_check_images(self, keys=None):
        for k in (keys if keys is not None else list(self.by_key)):
            if self.tree.exists(k):
                self.tree.item(k, image=self.img_on if k in self.checked else self.img_off)
        self._refresh_folder_checks()

    def _refresh_folder_checks(self, parent=""):
        state_all, state_any = True, False
        for c in self.tree.get_children(parent):
            if c.startswith("dir:"):
                a, n = self._refresh_folder_checks(c)
            else:
                a = n = c in self.checked
            state_all &= a
            state_any |= n
            if c.startswith("dir:"):
                self.tree.item(c, image=self.img_on if a else (self.img_part if n else self.img_off))
        if parent == "":
            self.lbl_checked.configure(text=f"☑ {len(self.checked)} marcado(s)")
        has_children = bool(self.tree.get_children(parent))
        return (state_all and has_children), state_any

    def check_selection(self, toggle=False):
        keys = []
        for iid in self.tree.selection():
            keys.extend(self._node_items(iid))
        if not keys:
            messagebox.showinfo(APP_NAME, "Selecione linhas na lista primeiro (Ctrl/Shift + clique para várias).")
            return
        if toggle and all(k in self.checked for k in keys):
            self.checked.difference_update(keys)
        else:
            self.checked.update(keys)
        self._apply_check_images(keys)

    def check_visible(self):
        keys = []
        for c in self.tree.get_children(""):
            keys.extend(self._node_items(c))
        self.checked.update(keys)
        self._apply_check_images(keys)

    def uncheck_all(self):
        self.checked.clear()
        self._apply_check_images()

    def checked_items(self):
        return [self.by_key[k] for k in self.checked if k in self.by_key]

    def _update_cat_counts(self):
        counts = {}
        for it in self.items:
            counts[category_of(it.kind)] = counts.get(category_of(it.kind), 0) + 1
        for c, b in self.cat_buttons.items():
            n = len(self.items) if c == "Todas" else counts.get(c, 0)
            b.configure(text=f"{c} ({n})")

    def _all_nodes(self, parent=""):
        out = []
        for c in self.tree.get_children(parent):
            out.append(c)
            out.extend(self._all_nodes(c))
        return out

    def sort_by(self, col):
        cur, rev = self.sort_state
        rev = not rev if cur == col else False
        self.sort_state = (col, rev)
        self._sort_children("", col, rev)
        for c in ("#0",) + self.COLS:
            base = "Nome" if c == "#0" else self.HEAD[c]
            arrow = (" ▼" if rev else " ▲") if c == col else ""
            self.tree.heading(c, text=base + arrow)

    def _sort_key(self, iid, col):
        if iid.startswith("dir:"):
            return (0, self.tree.item(iid, "text").lower())
        it = self.by_key.get(iid)
        if col == "#0":
            v = it.name.lower()
        elif col == "tamanho":
            v = it.size
        elif col == "data":
            v = it.mtime
        elif col == "versao":
            v = version_tuple(it.version)
        else:
            v = str(self.tree.set(iid, col)).lower()
        return (1, v)

    def _sort_children(self, parent, col, rev):
        kids = list(self.tree.get_children(parent))
        dirs = [k for k in kids if k.startswith("dir:")]
        files = [k for k in kids if not k.startswith("dir:")]
        dirs.sort(key=lambda k: self.tree.item(k, "text").lower())
        files.sort(key=lambda k: self._sort_key(k, col), reverse=rev)
        for i, k in enumerate(dirs + files):
            self.tree.move(k, parent, i)
        for d in dirs:
            self._sort_children(d, col, rev)

    # ---------------- detalhes ----------------
    def selected_items(self):
        out = []
        for iid in self.tree.selection():
            if iid.startswith("dir:"):
                prefix = iid[4:] + "/"
                out.extend(it for it in self.items if it.key.startswith(prefix))
            elif iid in self.by_key:
                out.append(self.by_key[iid])
        seen, res = set(), []
        for it in out:
            if it.key not in seen:
                seen.add(it.key)
                res.append(it)
        return res

    def current_item(self):
        sel = self.tree.selection()
        if len(sel) == 1 and sel[0] in self.by_key:
            return self.by_key[sel[0]]
        return None

    def show_details(self):
        t = self.txt_det
        t.configure(state="normal")
        t.delete("1.0", "end")
        it = self.current_item()
        sel = self.tree.selection()
        if not it:
            self.var_link.set("")
            self.var_latest.set("")
            self.txt_notes.delete("1.0", "end")
            if sel:
                items = self.selected_items()
                t.insert("end", f"{len(items)} mod(s) selecionado(s)\n", "h")
                t.insert("end", f"Tamanho total: {human_size(sum(i.size for i in items))}\n")
                kinds = {}
                for i in items:
                    kinds[i.kind] = kinds.get(i.kind, 0) + 1
                for k, n in sorted(kinds.items(), key=lambda x: -x[1]):
                    t.insert("end", f"  • {k}: {n}\n")
            t.configure(state="disabled")
            return
        e = self._entry(it.key)
        t.insert("end", it.name + "\n", "h")
        rows = [("Tipo", it.kind), ("Conteúdo", it.summary), ("Criador (estimado)", it.creator or "—"),
                ("Versão instalada", it.version or "não identificada no nome"),
                ("Status", it.status), ("Tamanho", human_size(it.size)),
                ("Modificado em", datetime.fromtimestamp(it.mtime).strftime("%d/%m/%Y %H:%M")),
                ("Local", ("Mods/" if it.status == "Ativo" else DISABLED_DIRNAME + "/") + it.rel.replace("\\", "/"))]
        rows.insert(1, ("Categoria", category_of(it.kind)))
        if it.known_url:
            rows.append(("Site oficial do criador", it.known_url))
        if e.get("isolado") and it.status == "Desativado":
            rows.append(("Isolado em", e["isolado"]))
        for k, v in rows:
            t.insert("end", f"{k}: ", "b")
            t.insert("end", f"{v}\n")
        if e.get("last_check"):
            t.insert("end", "\nÚltima verificação: ", "b")
            t.insert("end", e["last_check"] + "\n")
            if e.get("check_msg"):
                t.insert("end", e["check_msg"] + "\n", "ok" if "⬆" not in e["check_msg"] else "err")
        if it.issues:
            t.insert("end", "\nProblemas:\n", "b")
            for iss in it.issues:
                t.insert("end", f"  ❗ {iss}\n", "err")
        else:
            t.insert("end", "\nNenhum problema detectado.\n", "ok")
        t.configure(state="disabled")
        self.var_link.set(e.get("link") or it.known_url or "")
        self.var_latest.set(e.get("latest", ""))
        self.txt_notes.delete("1.0", "end")
        self.txt_notes.insert("1.0", e.get("notes", ""))

    def save_details(self):
        items = self.selected_items()
        if not items:
            return
        link = self.var_link.get().strip()
        latest = self.var_latest.get().strip()
        notes = self.txt_notes.get("1.0", "end").strip()
        if len(items) > 1 and not messagebox.askyesno(APP_NAME, f"Aplicar link/versão/notas a {len(items)} mods?"):
            return
        for it in items:
            e = self.data.setdefault(it.key, {})
            if link and link != it.known_url:
                e["link"] = link
            elif not link:
                e.pop("link", None)
            if latest:
                e["latest"] = latest
            else:
                e.pop("latest", None)
            e["notes"] = notes
        save_json(DATA_FILE, self.data)
        self.refresh_tree()
        self.show_details()
        self.set_status("Dados salvos.")

    # ---------------- acoes ----------------
    def _on_double(self, event):
        iid = self.tree.identify_row(event.y)
        if iid and iid in self.by_key:
            self.reveal_selected()

    def _context_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.menu.tk_popup(event.x_root, event.y_root)

    def reveal_selected(self):
        it = self.current_item()
        if it:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(it.abs_path)])
        else:
            sel = self.tree.selection()
            if sel and sel[0].startswith("dir:"):
                items = self.selected_items()
                if items:
                    self.open_path(os.path.dirname(items[0].abs_path))

    def link_for(self, it):
        return self._entry(it.key).get("link") or it.known_url

    def open_link(self):
        it = self.current_item()
        if not it:
            messagebox.showinfo(APP_NAME, "Selecione um mod.")
            return
        url = self.link_for(it)
        if url:
            webbrowser.open(url)
        elif messagebox.askyesno(APP_NAME, "Este mod não tem link cadastrado.\nPesquisar online?"):
            self.search_online()

    def search_online(self):
        it = self.current_item()
        if not it:
            messagebox.showinfo(APP_NAME, "Selecione um mod.")
            return
        base = os.path.splitext(it.name)[0]
        base = re.sub(r"[_\-]+", " ", base)
        base = re.sub(r"(?i)\b(por|br|spa|es|v?\d+(\.\d+)*)\b", " ", base)
        term = re.sub(r"\s+", " ", base).strip()
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(f"sims 4 {term} mod download"))

    # ---------------- mover / ativar / desativar / apagar ----------------
    @property
    def mods_dir(self):
        return os.path.join(self.sims_dir, "Mods")

    @property
    def disabled_dir(self):
        return os.path.join(self.sims_dir, DISABLED_DIRNAME)

    def _game_closed(self, action="fazer isso"):
        if game_is_running():
            messagebox.showwarning(APP_NAME, f"O The Sims 4 está aberto. Feche o jogo antes de {action}.")
            return False
        return True

    def _move_items(self, items, to_status, reason=""):
        """Move mods entre Mods e Mods_Desativados. Retorna (feitos, erros)."""
        errors, done = [], 0
        for it in items:
            if it.status == to_status:
                continue
            src_base, dst_base = (self.mods_dir, self.disabled_dir) if to_status == "Desativado" \
                else (self.disabled_dir, self.mods_dir)
            try:
                move_path(it.abs_path, os.path.join(dst_base, it.rel), src_base)
                done += 1
                if reason:
                    e = self.data.setdefault(it.key, {})
                    e["isolado"] = f"{datetime.now():%d/%m/%Y %H:%M} — {reason}"
                elif to_status == "Ativo":
                    self.data.get(it.key, {}).pop("isolado", None)
            except Exception as ex:
                errors.append(f"{it.rel}: {ex}")
        save_json(DATA_FILE, self.data)
        return done, errors

    def _report(self, done, errors, verb="movido(s)"):
        if errors:
            messagebox.showerror(APP_NAME, f"{done} {verb}. Problemas:\n" + "\n".join(errors[:15]))
        self.set_status(f"{done} {verb}.")

    def toggle_selected(self):
        items = self.selected_items()
        if not items:
            messagebox.showinfo(APP_NAME, "Selecione um ou mais mods (ou uma pasta).")
            return
        if not self._game_closed("ativar/desativar mods"):
            return
        to_disable = [i for i in items if i.status == "Ativo"]
        to_enable = [i for i in items if i.status == "Desativado"]
        msg = []
        if to_disable:
            msg.append(f"Desativar {len(to_disable)} mod(s) (mover para '{DISABLED_DIRNAME}')")
        if to_enable:
            msg.append(f"Reativar {len(to_enable)} mod(s) (voltar para 'Mods')")
        if not messagebox.askyesno(APP_NAME, "\n".join(msg) + "\n\nContinuar?"):
            return
        d1, e1 = self._move_items(to_disable, "Desativado")
        d2, e2 = self._move_items(to_enable, "Ativo")
        self._report(d1 + d2, e1 + e2)
        self.rescan()

    def batch_move(self, to_status):
        items = [i for i in self.checked_items() if i.status != to_status]
        if not self.checked:
            messagebox.showinfo(APP_NAME, "Nenhum mod marcado. Clique nos quadradinhos ☐ da lista para marcar.")
            return
        if not items:
            messagebox.showinfo(APP_NAME, f"Todos os mods marcados já estão {to_status.lower()}s.")
            return
        if not self._game_closed("ativar/desativar mods"):
            return
        verb = "Desativar" if to_status == "Desativado" else "Reativar"
        if not messagebox.askyesno(APP_NAME, f"{verb} {len(items)} mod(s) marcado(s)?\n\n" +
                                   "\n".join("• " + i.name for i in items[:12]) +
                                   (f"\n... e mais {len(items) - 12}" if len(items) > 12 else "")):
            return
        done, errors = self._move_items(items, to_status)
        self._report(done, errors)
        self.rescan()

    def _delete_items(self, items):
        if not items:
            return
        if not self._game_closed("apagar mods"):
            return
        size = human_size(sum(i.size for i in items))
        if not messagebox.askyesno(APP_NAME, f"Apagar {len(items)} mod(s) ({size})?\n\n" +
                                   "\n".join("• " + i.name for i in items[:12]) +
                                   (f"\n... e mais {len(items) - 12}" if len(items) > 12 else "") +
                                   "\n\nOs arquivos vão para a LIXEIRA do Windows (dá para restaurar de lá).",
                                   icon="warning"):
            return
        paths = [i.abs_path for i in items if os.path.exists(i.abs_path)]
        ok = send_to_recycle_bin(paths)
        for i in items:
            if not os.path.exists(i.abs_path):
                base = self.mods_dir if i.status == "Ativo" else self.disabled_dir
                try:
                    remove_empty_parents(i.abs_path, base)
                except OSError:
                    pass
                self.checked.discard(i.key)
        left = [i.name for i in items if os.path.exists(i.abs_path)]
        if not ok or left:
            messagebox.showerror(APP_NAME, "Alguns arquivos não foram apagados:\n" + "\n".join(left[:15]))
        self.set_status(f"{len(items) - len(left)} mod(s) enviado(s) para a Lixeira.")
        self.rescan()

    def batch_delete(self):
        if not self.checked:
            messagebox.showinfo(APP_NAME, "Nenhum mod marcado. Clique nos quadradinhos ☐ da lista para marcar.")
            return
        self._delete_items(self.checked_items())

    def delete_selected(self):
        self._delete_items(self.selected_items())

    # ---------------- resolver problemas do diagnostico ----------------
    def _selected_diags(self):
        out = []
        for iid in self.tree_diag.selection():
            if iid.startswith("d"):
                out.append(self._diag_sorted[int(iid[1:])])
        return out

    def _apply_fix(self, dg):
        """Executa a correção de um problema. Retorna (feitos, erros, mensagens)."""
        fix, data = dg["fix"], dg["data"]
        done, errors, msgs = 0, [], []
        if fix == "isolate":
            for path, rel in data:
                try:
                    move_path(path, os.path.join(self.disabled_dir, rel), self.mods_dir)
                    key = rel.replace("\\", "/").lower()
                    self.data.setdefault(key, {})["isolado"] = f"{datetime.now():%d/%m/%Y %H:%M} — {dg['title']}"
                    done += 1
                except Exception as ex:
                    errors.append(f"{rel}: {ex}")
        elif fix == "move_mods":
            for path, new_rel in data:
                try:
                    dst = move_path(path, os.path.join(self.mods_dir, new_rel), self.mods_dir)
                    msgs.append(f"Movido para Mods/{os.path.relpath(dst, self.mods_dir).replace(os.sep, '/')}")
                    done += 1
                except Exception as ex:
                    errors.append(f"{new_rel}: {ex}")
        elif fix == "tray":
            tray_dir = os.path.join(self.sims_dir, "Tray")
            for path, rel in data:
                try:
                    dst = os.path.join(tray_dir, os.path.basename(path))
                    if os.path.exists(dst):
                        # já existe na Tray: o da pasta Mods é sobra -> isola
                        move_path(path, os.path.join(self.disabled_dir, rel), self.mods_dir)
                    else:
                        move_path(path, dst, self.mods_dir, overwrite_ok=True)
                    done += 1
                except Exception as ex:
                    errors.append(f"{rel}: {ex}")
            if done:
                msgs.append(f"{done} arquivo(s) movidos para a pasta Tray.")
        elif fix == "archive":
            tmp_root = os.path.join(self.sims_dir, "_gerenciador_tmp")
            for path, rel in data:
                try:
                    moved, target = extract_mod_archive(path, self.mods_dir, tmp_root)
                    msgs.append(f"{os.path.basename(path)} → " +
                                ", ".join(os.path.relpath(m, self.mods_dir).replace(os.sep, "/") for m in moved))
                    if os.path.exists(path):  # compactado original vai para Mods_Desativados
                        move_path(path, os.path.join(self.disabled_dir, rel), self.mods_dir)
                    done += 1
                except Exception as ex:
                    errors.append(f"{os.path.basename(path)}: {ex}")
            shutil.rmtree(tmp_root, ignore_errors=True)
        else:
            errors.append(f"'{dg['title']}': precisa ser resolvido manualmente — {dg['detail'].splitlines()[-1]}")
        return done, errors, msgs

    def fix_diags(self, selected=True):
        diags = self._selected_diags() if selected else list(self.diags)
        if selected and not diags:
            messagebox.showinfo(APP_NAME, "Selecione um ou mais problemas na lista (Ctrl + clique para vários).")
            return
        fixable = [d for d in diags if d["fix"]]
        if not fixable:
            messagebox.showinfo(APP_NAME, "Nenhum dos problemas selecionados tem correção automática.\n"
                                          "Veja a descrição de cada um para resolver manualmente.")
            return
        if not self._game_closed("corrigir mods"):
            return
        txt = "\n".join(f"• {d['title']}\n     → {d['fixdesc']}" for d in fixable[:14])
        if len(fixable) > 14:
            txt += f"\n... e mais {len(fixable) - 14}"
        if not messagebox.askyesno(APP_NAME, f"Resolver {len(fixable)} problema(s)?\n\n{txt}\n\n"
                                             "Nada é apagado: arquivos removidos vão para 'Mods_Desativados'."):
            return
        total, errors, msgs = 0, [], []
        for d in fixable:
            n, e, m = self._apply_fix(d)
            total += n
            errors += e
            msgs += m
        save_json(DATA_FILE, self.data)
        summary = f"Pronto! {total} correção(ões) aplicada(s)."
        if msgs:
            summary += "\n\n" + "\n".join(msgs[:12])
        if errors:
            summary += "\n\nNão foi possível:\n" + "\n".join(errors[:12])
        summary += "\n\nDica: limpe o cache do jogo (botão 🧹) antes de jogar."
        (messagebox.showwarning if errors else messagebox.showinfo)(APP_NAME, summary)
        self.rescan()

    def _diag_mod_items(self, diags):
        keys = set()
        for d in diags:
            if d["key"]:
                keys.add(d["key"])
            if d["fix"] == "isolate":
                keys.update(rel.replace("\\", "/").lower() for _, rel in d["data"])
        return [self.by_key[k] for k in keys if k in self.by_key]

    def isolate_diag_mods(self):
        items = [i for i in self._diag_mod_items(self._selected_diags()) if i.status == "Ativo"]
        if not items:
            messagebox.showinfo(APP_NAME, "Selecione um problema que envolva um mod (ex.: duplicado, script).")
            return
        if not self._game_closed("isolar mods"):
            return
        if not messagebox.askyesno(APP_NAME, f"Isolar (desativar) {len(items)} mod(s)?\n\n" +
                                   "\n".join("• " + i.rel for i in items[:15])):
            return
        done, errors = self._move_items(items, "Desativado", reason="isolado pelo Diagnóstico")
        self._report(done, errors, "isolado(s)")
        self.rescan()

    def check_diag_mods(self):
        items = self._diag_mod_items(self._selected_diags())
        if not items:
            messagebox.showinfo(APP_NAME, "Selecione um problema que envolva um mod.")
            return
        self.checked.update(i.key for i in items)
        self.var_show.set("Somente marcados")
        self.nb.select(0)
        self.refresh_tree()

    # ---------------- erros do jogo ----------------
    HINT_PATTERNS = {"WonderfulWhims/TurboLib": r"wonderfulwhims|turbodriver|turbolib|^ww_",
                     "MC Command Center": r"^mc_|mccmdcenter", "Lot 51": r"lot51", "LittleMsSam": r"littlemssam"}

    def _exception_items(self, ex):
        out = []
        names = {m.lower() for m in ex["mods"]}
        for it in self.items:
            if it.status != "Ativo":
                continue
            low = it.rel.lower().replace("\\", "/")
            if it.name.lower() in names:
                out.append(it)
                continue
            for h in ex["hints"]:
                pat = self.HINT_PATTERNS.get(h)
                if pat and any(re.search(pat, piece) for piece in low.split("/")):
                    out.append(it)
                    break
        return out

    def isolate_exception_mods(self):
        sel = self.tree_exc.selection()
        if not sel:
            messagebox.showinfo(APP_NAME, "Selecione um erro na lista.")
            return
        ex = self.exceptions[int(sel[0][1:])]
        items = self._exception_items(ex)
        if not items:
            messagebox.showinfo(APP_NAME, "Este erro não cita nenhum mod instalado específico.\n\n"
                                          "Dica: erros sem mod citado costumam vir de mods desatualizados. "
                                          "Use '⬆ Verificar atualizações' nos mods de script.")
            return
        if not self._game_closed("isolar mods"):
            return
        size = human_size(sum(i.size for i in items))
        if not messagebox.askyesno(APP_NAME, f"Isolar (desativar) {len(items)} mod(s) ligado(s) a este erro ({size})?\n\n" +
                                   "\n".join("• " + i.rel for i in items[:15]) +
                                   (f"\n... e mais {len(items) - 15}" if len(items) > 15 else "") +
                                   "\n\nDepois, teste o jogo. Se o erro sumir, atualize esses mods e reative-os."):
            return
        done, errors = self._move_items(items, "Desativado", reason=f"isolado pelo erro de {ex['when']}")
        self._report(done, errors, "isolado(s)")
        self.rescan()

    def archive_exceptions(self, all_files):
        if all_files:
            targets = list(self.exceptions)
        else:
            sel = self.tree_exc.selection()
            targets = [self.exceptions[int(s[1:])] for s in sel]
        if not targets:
            messagebox.showinfo(APP_NAME, "Selecione um erro na lista.")
            return
        if not messagebox.askyesno(APP_NAME, f"Arquivar {len(targets)} relatório(s) de erro?\n\n"
                                             "Eles vão para a pasta 'Relatorios_de_Erro_Antigos' (não são apagados). "
                                             "Assim, só erros novos aparecem aqui."):
            return
        dst_dir = os.path.join(self.sims_dir, "Relatorios_de_Erro_Antigos")
        done, errors = 0, []
        for ex in targets:
            try:
                move_path(ex["path"], os.path.join(dst_dir, f"{ex['when'][:10]}_{ex['file']}".replace(":", "-")),
                          self.sims_dir)
                done += 1
            except Exception as e:
                errors.append(f"{ex['file']}: {e}")
        self._report(done, errors, "relatório(s) arquivado(s)")
        self.rescan()

    def check_updates(self, only_selected=False):
        if self.busy:
            return
        items = self.selected_items() if only_selected else [i for i in self.items if self.link_for(i)]
        targets = [i for i in items if self.link_for(i)]
        if not targets:
            messagebox.showinfo(APP_NAME, "Nenhum mod com link cadastrado para verificar.\n\n"
                                          "Cadastre o link da página de download do mod no painel à direita "
                                          "(os mods de criadores conhecidos já vêm com o site preenchido).")
            return
        urls = {}
        for it in targets:
            urls.setdefault(self.link_for(it), []).append(it)
        if not only_selected and not messagebox.askyesno(
                APP_NAME, f"Verificar {len(urls)} página(s) de {len(targets)} mod(s) na internet?"):
            return
        self.busy = True

        def work():
            results = []
            for n, (url, its) in enumerate(urls.items(), 1):
                self.ui(lambda n=n: (self.pb.configure(maximum=len(urls), value=n),
                                     self.set_status(f"Verificando {n}/{len(urls)}: {url}")))
                try:
                    text = fetch_page_text(url)
                    h = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()
                    results.append((url, its, text, h, None))
                except Exception as ex:
                    results.append((url, its, None, None, str(ex)))
            self.ui(lambda: self._updates_done(results))
            self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def _updates_done(self, results):
        now = datetime.now().strftime("%d/%m/%Y %H:%M")
        n_new, n_fail = 0, 0
        report = []
        for url, its, text, h, err in results:
            for it in its:
                e = self.data.setdefault(it.key, {})
                e["last_check"] = now
                if err:
                    n_fail += 1
                    e["check_msg"] = f"Não foi possível acessar a página ({err[:120]}). Abra o link manualmente."
                    continue
                changed = bool(e.get("page_hash")) and e["page_hash"] != h
                e["page_hash"] = h
                e["page_changed"] = changed
                versions, newest = find_versions_in_text(text, it.version)
                msg = []
                if newest and it.version and version_tuple(newest) > version_tuple(it.version):
                    e["latest"] = newest
                    msg.append(f"⬆ Possível nova versão na página: {newest} (instalada: {it.version})")
                    n_new += 1
                    report.append(f"{it.name}: {it.version} → {newest}")
                elif it.version and newest:
                    msg.append(f"Parece atualizado (maior versão na página: {newest}).")
                elif versions:
                    msg.append("Versões citadas na página: " + ", ".join(versions))
                if changed:
                    msg.append("A página mudou desde a última verificação — vale conferir.")
                if not msg:
                    msg.append("Página acessada; nenhuma versão identificada. Confira manualmente.")
                e["check_msg"] = " ".join(msg)
        save_json(DATA_FILE, self.data)
        self.refresh_tree()
        self.show_details()
        self.pb.configure(value=0)
        self.set_status(f"Verificação concluída: {n_new} possível(is) atualização(ões), {n_fail} falha(s).")
        txt = f"Verificação concluída.\n\nPossíveis atualizações: {n_new}\nPáginas que falharam: {n_fail}"
        if report:
            txt += "\n\n" + "\n".join(report[:20])
        txt += ("\n\nObs.: a detecção de versão é automática e aproximada (lê os números de versão "
                "da página). Sites como Patreon/CurseForge costumam bloquear robôs — nesses casos abra o link.")
        messagebox.showinfo(APP_NAME, txt)

    def export_csv(self):
        p = filedialog.asksaveasfilename(title="Exportar lista de mods", defaultextension=".csv",
                                         initialfile=f"mods_sims4_{datetime.now():%Y%m%d}.csv",
                                         filetypes=[("CSV (Excel)", "*.csv")])
        if not p:
            return
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Arquivo", "Caminho", "Tipo", "Conteúdo", "Criador", "Versão", "Status", "Tamanho (bytes)",
                        "Modificado", "Link", "Versão mais recente", "Problemas", "Notas"])
            for it in sorted(self.items, key=lambda i: i.rel.lower()):
                e = self._entry(it.key)
                w.writerow([it.name, it.rel, it.kind, it.summary, it.creator, it.version, it.status, it.size,
                            datetime.fromtimestamp(it.mtime).strftime("%d/%m/%Y %H:%M"), self.link_for(it) or "",
                            e.get("latest", ""), " | ".join(it.issues), e.get("notes", "")])
        self.set_status(f"Lista exportada para {p}")
        if messagebox.askyesno(APP_NAME, "Lista exportada. Abrir o arquivo agora?"):
            os.startfile(p)

    def clear_cache(self):
        p = os.path.join(self.sims_dir, "localthumbcache.package")
        if game_is_running():
            messagebox.showwarning(APP_NAME, "Feche o The Sims 4 antes de limpar o cache.")
            return
        if not os.path.isfile(p):
            messagebox.showinfo(APP_NAME, "O cache (localthumbcache.package) já está limpo.")
            return
        if messagebox.askyesno(APP_NAME, "Apagar 'localthumbcache.package'?\n\nÉ seguro: o jogo recria o arquivo. "
                                         "Recomendado depois de instalar, atualizar ou remover mods."):
            try:
                os.remove(p)
                messagebox.showinfo(APP_NAME, "Cache limpo!")
            except OSError as ex:
                messagebox.showerror(APP_NAME, f"Não foi possível apagar:\n{ex}")

    def choose_folder(self):
        d = filedialog.askdirectory(title="Selecione a pasta 'The Sims 4' (Documentos\\Electronic Arts\\The Sims 4)",
                                    initialdir=self.sims_dir or win_documents_folder())
        if not d:
            return
        if not os.path.isdir(os.path.join(d, "Mods")):
            if os.path.basename(d).lower() == "mods":
                d = os.path.dirname(d)
            else:
                messagebox.showwarning(APP_NAME, "Essa pasta não tem uma subpasta 'Mods'.")
                return
        self.sims_dir = d
        self.config_data["sims_dir"] = d
        save_json(CONFIG_FILE, self.config_data)
        self.rescan()

    # ---------------- abas diagnostico / erros ----------------
    def _fill_diag(self):
        self.tree_diag.delete(*self.tree_diag.get_children())
        order = {"ERRO": 0, "AVISO": 1, "INFO": 2}
        self._diag_sorted = sorted(self.diags, key=lambda d: order[d["sev"]])
        for i, d in enumerate(self._diag_sorted):
            acao = ("🔧 " + d["fixdesc"]) if d["fix"] else d["fixdesc"]
            self.tree_diag.insert("", "end", iid=f"d{i}", values=(d["sev"], d["title"], acao), tags=(d["sev"],))
        n = sum(1 for d in self.diags if d["sev"] == "ERRO")
        self.nb.tab(1, text=f"  Diagnóstico ({len(self.diags)})  " if not n else f"  ⚠ Diagnóstico ({n} erros)  ")
        if not self.diags:
            self.tree_diag.insert("", "end", values=("OK", "Nenhum problema encontrado. 🎉"))

    def _diag_select(self, _e=None):
        sel = self.tree_diag.selection()
        if not sel or not sel[0].startswith("d"):
            return
        d = self._diag_sorted[int(sel[0][1:])]
        self.txt_diag.delete("1.0", "end")
        how = ("Botão 🔧 Resolver: " + d["fixdesc"]) if d["fix"] else ("Como resolver: " + d["fixdesc"])
        self.txt_diag.insert("end", f"[{d['sev']}] {d['title']}\n\n{d['detail']}\n\n{how}")

    def _diag_goto(self, _e=None):
        sel = self.tree_diag.selection()
        if not sel or not sel[0].startswith("d"):
            return
        key = self._diag_sorted[int(sel[0][1:])]["key"]
        if not key:
            return
        self.var_search.set("")
        self.var_kind.set("Todos")
        self.var_show.set("Todos")
        self.var_cat.set("Todas")
        self.refresh_tree()
        if self.tree.exists(key):
            self.nb.select(0)
            self.tree.see(key)
            self.tree.selection_set(key)

    def _fill_exc(self):
        self.tree_exc.delete(*self.tree_exc.get_children())
        for i, ex in enumerate(self.exceptions):
            mods = ", ".join(ex["mods"] + ex["hints"]) or "—"
            self.tree_exc.insert("", "end", iid=f"e{i}", values=(ex["when"], ex["file"], mods, ex["first"]))
        self.nb.tab(2, text=f"  Erros do jogo ({len(self.exceptions)})  ")

    def _exc_select(self, _e=None):
        sel = self.tree_exc.selection()
        if not sel:
            return
        ex = self.exceptions[int(sel[0][1:])]
        self.txt_exc.delete("1.0", "end")
        head = f"{ex['file']}  —  {ex['when']}\n"
        if ex["mods"] or ex["hints"]:
            head += "Mods possivelmente envolvidos: " + ", ".join(ex["mods"] + ex["hints"]) + "\n"
        self.txt_exc.insert("end", head + "\n" + ex["body"])


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
