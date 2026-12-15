#!/usr/bin/env python3
"""
Pokemon: Cidade Arceus - Marco 1 Definitivo (Jardim Magikarpas)
Alvo: pokeemerald-expansion (v1.18.0, branch master)

Planta oficial do Marco 1:
- Canto Superior Esquerdo: 6 Casas bem proximas (incluindo Casa do Protagonista)
- Canto Inferior Esquerdo: Day Care da Familia (com cercado de Pokemon)
- Faixa Central Vertical: Matagal (grama alta selvagem dividindo o bairro)
- Canto Inferior Direito: Escola (cercada por matos)
- Canto Superior Direito: Saida para a Primeira Rota

Fluxo jogavel completo:
1. Abertura de Cidade Arceus em portugues.
2. Quarto (2F): Pai (cuidador estilo Brock) entrega Tenis de Corrida + 3 Pocoes
   e manda ir ao Day Care da familia falar com a Mae.
3. Day Care (interior real de Day Care): Mae apresenta 4 Pokebolas fisicas
   (Elekid, Magby, Togepi com Pound, Budew) com sprite e cry na escolha.
4. 1a Batalha contra a Mae (Meowth Nv. 5, sem whiteout, cura automatica).
5. Mae entrega 10 Pokebolas e libera a travessia do Matagal ate a Escola.
6. Matagal + matos em volta da Escola com encontros selvagens reais (Nv. 2-4).
7. Escola (interior real de sala de aula): encontro com Rafael e encerramento do Marco 1.
"""

from __future__ import annotations

import json
import re
import struct
import sys
import unicodedata
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Dimensoes do bairro Jardim Magikarpas (compacto e denso)
MAP_W = 42
MAP_H = 30

# =============================================================================
# METATILES 100% VERIFICADOS DE gTileset_General + gTileset_Rustboro (v1.18.0)
# =============================================================================
T_GRASS = 0x001
T_FLOWER = 0x004
T_TALL_GRASS = 0x00D
T_TREE_2X2 = [
    [0x1D4, 0x1D5],
    [0x1DC, 0x1DD],
]
T_ROAD = 0x2BB      # Asfalto/pavimento cinza (combina com fundo dos telhados!)
T_SIDEWALK = 0x2C3  # Calcada clara de pedra

# Casa residencial 5x4 (porta em dx=2, dy=3 -> 0x21F)
HOUSE_5X4 = [
    [0x224, 0x225, 0x225, 0x225, 0x226],
    [0x22C, 0x22D, 0x22D, 0x22D, 0x22E],
    [0x214, 0x242, 0x217, 0x242, 0x216],
    [0x21C, 0x21D, 0x21F, 0x21D, 0x21E],
]

# Day Care da familia 6x4 (porta em dx=2, dy=3 -> 0x21F)
DAYCARE_6X4 = [
    [0x224, 0x225, 0x225, 0x225, 0x225, 0x226],
    [0x22C, 0x22D, 0x22D, 0x22D, 0x22D, 0x22E],
    [0x214, 0x242, 0x217, 0x242, 0x242, 0x216],
    [0x21C, 0x21D, 0x21F, 0x21D, 0x21D, 0x21E],
]

# Escola do bairro 7x5 (porta em dx=3, dy=4 -> 0x22F)
SCHOOL_7X5 = [
    [0x220, 0x221, 0x221, 0x221, 0x221, 0x221, 0x222],
    [0x228, 0x229, 0x229, 0x229, 0x229, 0x229, 0x22A],
    [0x230, 0x231, 0x231, 0x231, 0x231, 0x231, 0x233],
    [0x238, 0x23A, 0x23A, 0x227, 0x23A, 0x23A, 0x23B],
    [0x240, 0x241, 0x241, 0x22F, 0x241, 0x241, 0x243],
]


def read_text(rel_path: str) -> str:
    p = ROOT / rel_path
    if not p.exists():
        raise RuntimeError(f"Arquivo obrigatorio nao encontrado: {rel_path}")
    return p.read_text(encoding="utf-8")


def write_text(rel_path: str, content: str) -> None:
    p = ROOT / rel_path
    p.write_text(content, encoding="utf-8")
    print(f"[OK] Atualizado: {rel_path}")


def load_charmap_chars() -> set[str]:
    text = read_text("charmap.txt")
    chars: set[str] = set()
    for match in re.finditer(r"'([^'\\])'\s*=", text):
        chars.add(match.group(1))
    for code in range(32, 127):
        chars.add(chr(code))
    return chars


def sanitize_gba_text(text: str, allowed_chars: set[str]) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if ch in allowed_chars or ch in "\r\n\t":
            out.append(ch)
        else:
            decomposed = unicodedata.normalize("NFD", ch)
            stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
            if stripped and all(c in allowed_chars for c in stripped):
                out.append(stripped)
            else:
                out.append(" ")
        i += 1
    return "".join(out)


def detect_player_local_id() -> str:
    ev_objs = read_text("include/constants/event_objects.h")
    if re.search(r"#define\s+LOCALID_PLAYER\b", ev_objs):
        return "LOCALID_PLAYER"
    if re.search(r"#define\s+OBJ_EVENT_ID_PLAYER\b", ev_objs):
        return "OBJ_EVENT_ID_PLAYER"
    return "0xFF"


def pick_existing_gfx(candidates: list[str]) -> str:
    ev_objs = read_text("include/constants/event_objects.h")
    for c in candidates:
        if re.search(rf"#define\s+{re.escape(c)}\b", ev_objs):
            return c
    return "OBJ_EVENT_GFX_BOY_1"


def pick_existing_species(candidates: list[str], fallback: str = "SPECIES_ZIGZAGOON") -> str:
    p = ROOT / "include/constants/species.h"
    if not p.exists():
        return candidates[0]
    text = p.read_text(encoding="utf-8")
    for c in candidates:
        if re.search(rf"#define\s+{re.escape(c)}\b", text):
            return c
    return fallback


def pick_song(candidates: list[str]) -> str:
    p = ROOT / "include/constants/songs.h"
    if not p.exists():
        return candidates[0]
    text = p.read_text(encoding="utf-8")
    for c in candidates:
        if re.search(rf"#define\s+{re.escape(c)}\b", text):
            return c
    return "MUS_RUSTBORO"


def has_heal_location(name: str) -> bool:
    p = ROOT / "include/constants/heal_locations.h"
    if not p.exists():
        return False
    return bool(re.search(rf"\b{re.escape(name)}\b", p.read_text(encoding="utf-8")))


def detect_script_features() -> dict[str, object]:
    event_inc = read_text("asm/macros/event.inc")

    m_goto = re.search(r"^\s*\.macro\s+goto_if_eq\b([^\n]*)", event_inc, re.MULTILINE)
    goto_args = [a.strip() for a in m_goto.group(1).split(",") if a.strip()] if m_goto else []
    goto_3_args = len(goto_args) >= 3

    has_setmonmove = bool(re.search(r"^\s*\.macro\s+setmonmove\b", event_inc, re.MULTILINE))
    has_showmonpic = bool(re.search(r"^\s*\.macro\s+showmonpic\b", event_inc, re.MULTILINE))
    has_hidemonpic = bool(re.search(r"^\s*\.macro\s+hidemonpic\b", event_inc, re.MULTILINE))
    has_playmoncry = bool(re.search(r"^\s*\.macro\s+playmoncry\b", event_inc, re.MULTILINE))
    has_waitmoncry = bool(re.search(r"^\s*\.macro\s+waitmoncry\b", event_inc, re.MULTILINE))
    has_giveitem = bool(re.search(r"^\s*\.macro\s+giveitem\b", event_inc, re.MULTILINE))

    if not re.search(r"^\s*\.macro\s+trainerbattle_no_intro\b", event_inc, re.MULTILINE):
        raise RuntimeError("Macro trainerbattle_no_intro nao encontrada em asm/macros/event.inc")

    cry_const = "CRY_MODE_NORMAL"
    cries_h = ROOT / "include/constants/cries.h"
    if cries_h.exists():
        ctext = cries_h.read_text(encoding="utf-8")
        if "CRY_MODE_NORMAL" not in ctext:
            cry_const = "0"

    feats = {
        "goto_3_args": goto_3_args,
        "has_setmonmove": has_setmonmove,
        "has_showmonpic": has_showmonpic and has_hidemonpic,
        "has_playmoncry": has_playmoncry and has_waitmoncry,
        "cry_const": cry_const,
        "has_giveitem": has_giveitem,
    }
    print(f"[INFO] Features detectadas: {feats}")
    return feats


def make_if_eq(var_name: str, val: str, label: str, goto_3_args: bool) -> str:
    if goto_3_args:
        return f"\tgoto_if_eq {var_name}, {val}, {label}"
    return f"\tcompare {var_name}, {val}\n\tgoto_if_eq {label}"


def make_if_ge(var_name: str, val: str, label: str, goto_3_args: bool) -> str:
    if goto_3_args:
        return f"\tgoto_if_ge {var_name}, {val}, {label}"
    return f"\tcompare {var_name}, {val}\n\tgoto_if_ge {label}"


def make_if_lt(var_name: str, val: str, label: str, goto_3_args: bool) -> str:
    if goto_3_args:
        return f"\tgoto_if_lt {var_name}, {val}, {label}"
    return f"\tcompare {var_name}, {val}\n\tgoto_if_lt {label}"


def replace_map_scripts_table(scripts_text: str, map_scripts_label: str, new_table: str) -> str:
    pattern = re.compile(
        rf"^{re.escape(map_scripts_label)}::[\s\S]*?^\s*\.byte\s+0\s*$",
        re.MULTILINE,
    )
    if not pattern.search(scripts_text):
        raise RuntimeError(f"Tabela '{map_scripts_label}::' nao encontrada no scripts.inc")
    return pattern.sub(new_table.strip(), scripts_text, count=1)


def hide_existing_objects(map_data: dict) -> list[dict]:
    objs = map_data.get("object_events", [])
    cleaned = []
    for obj in objs:
        if str(obj.get("local_id", "")).startswith("LOCALID_CA_"):
            continue
        oc = dict(obj)
        oc["flag"] = "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE"
        oc["x"] = 0
        oc["y"] = 0
        cleaned.append(oc)
    return cleaned


def make_npc(
    local_id: str,
    gfx: str,
    x: int,
    y: int,
    movement: str,
    script: str,
    flag: str = "0",
    rx: int = 0,
    ry: int = 0,
) -> dict:
    return {
        "local_id": local_id,
        "graphics_id": gfx,
        "x": x,
        "y": y,
        "elevation": 3,
        "movement_type": movement,
        "movement_range_x": rx,
        "movement_range_y": ry,
        "trainer_type": "TRAINER_TYPE_NONE",
        "trainer_sight_or_berry_tree_id": "0",
        "script": script,
        "flag": flag,
    }


def get_reachable_floor_tiles(map_data: dict, layouts_by_id: dict[str, dict]) -> tuple[set[tuple[int, int]], int, int]:
    """Le o map.bin real de um interior e faz BFS a partir da porta para achar piso livre."""
    lid = map_data["layout"]
    lentry = layouts_by_id.get(lid)
    if not lentry:
        return set(), 10, 10
    w, h = int(lentry["width"]), int(lentry["height"])
    bp = ROOT / lentry["blockdata_filepath"]
    if not bp.exists():
        return set(), w, h
    raw = bp.read_bytes()
    vals = struct.unpack(f"<{w * h}H", raw[: w * h * 2])

    def is_walkable(x: int, y: int) -> bool:
        if not (0 <= x < w and 0 <= y < h):
            return False
        return ((vals[y * w + x] >> 10) & 0x3) == 0

    starts: list[tuple[int, int]] = []
    for we in map_data.get("warp_events", []):
        wx, wy = int(we["x"]), int(we["y"])
        for dx, dy in ((0, -1), (0, 0), (-1, 0), (1, 0)):
            if is_walkable(wx + dx, wy + dy):
                starts.append((wx + dx, wy + dy))
    if not starts:
        for y in range(h):
            for x in range(w):
                if is_walkable(x, y):
                    starts.append((x, y))
                    break
            if starts:
                break

    visited: set[tuple[int, int]] = set(starts)
    q = deque(starts)
    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if (nx, ny) not in visited and is_walkable(nx, ny):
                visited.add((nx, ny))
                q.append((nx, ny))
    return visited, w, h


def patch_flags_and_battle_config() -> None:
    flags_text = read_text("include/constants/flags.h")
    if "FLAG_CIDADE_ARCEUS_HIDE_BALLS" in flags_text:
        print("[SKIP] Flags Cidade Arceus ja presentes em include/constants/flags.h")
        m_hex = re.search(r"#define\s+FLAG_CIDADE_ARCEUS_NO_WHITEOUT\s+(0x[0-9A-Fa-f]+)", flags_text)
        no_whiteout_hex = m_hex.group(1) if m_hex else "FLAG_CIDADE_ARCEUS_NO_WHITEOUT"
    else:
        unused = re.findall(
            r"^(#define\s+(FLAG_UNUSED_0x[0-9A-Fa-f]+)\s+(0x[0-9A-Fa-f]+).*)$",
            flags_text,
            re.MULTILINE,
        )
        if len(unused) < 4:
            raise RuntimeError("Nao encontrei 4 flags FLAG_UNUSED_0x... livres em include/constants/flags.h")

        (_, _, hex1), (_, _, hex2), (_, _, hex3), (line4, _, hex4) = unused[0], unused[1], unused[2], unused[3]
        no_whiteout_hex = hex1
        addition = (
            f"{line4}\n"
            f"\n// Pokemon: Cidade Arceus (Marco 1)\n"
            f"#define FLAG_CIDADE_ARCEUS_NO_WHITEOUT  {hex1}\n"
            f"#define FLAG_CIDADE_ARCEUS_ALWAYS_HIDE  {hex2}\n"
            f"#define FLAG_CIDADE_ARCEUS_HIDE_PAI_2F  {hex3}\n"
            f"#define FLAG_CIDADE_ARCEUS_HIDE_BALLS   {hex4}"
        )
        flags_text = flags_text.replace(line4, addition, 1)
        write_text("include/constants/flags.h", flags_text)

    battle_h = read_text("include/config/battle.h")
    pattern = re.compile(r"(#define\s+B_FLAG_NO_WHITEOUT\s+)0\b")
    if pattern.search(battle_h):
        battle_h = pattern.sub(rf"\g<1>{no_whiteout_hex}", battle_h, count=1)
        write_text("include/config/battle.h", battle_h)
    elif no_whiteout_hex not in battle_h:
        raise RuntimeError("Nao encontrei '#define B_FLAG_NO_WHITEOUT 0' em include/config/battle.h")


def patch_vars() -> None:
    vars_text = read_text("include/constants/vars.h")
    if "VAR_CIDADE_ARCEUS_STORY" in vars_text:
        print("[SKIP] Vars Cidade Arceus ja presentes em include/constants/vars.h")
        return

    m1 = re.search(r"^(#define\s+\w+\s+0x4083\b.*)$", vars_text, re.MULTILINE)
    m2 = re.search(r"^(#define\s+\w+\s+0x4091\b.*)$", vars_text, re.MULTILINE)
    if not m1 or not m2:
        raise RuntimeError("Nao encontrei as variaveis 0x4083 e 0x4091 em include/constants/vars.h")

    vars_text = vars_text.replace(
        m1.group(1),
        f"{m1.group(1)}\n#define VAR_CIDADE_ARCEUS_STORY   0x4083",
        1,
    )
    vars_text = vars_text.replace(
        m2.group(1),
        f"{m2.group(1)}\n#define VAR_CIDADE_ARCEUS_STARTER 0x4091",
        1,
    )
    write_text("include/constants/vars.h", vars_text)


def patch_new_game() -> None:
    text = read_text("src/new_game.c")
    if "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE" in text:
        print("[SKIP] src/new_game.c ja atualizado")
        return

    if '#include "event_data.h"' not in text:
        text = text.replace('#include "global.h"', '#include "global.h"\n#include "event_data.h"', 1)
    if '#include "constants/flags.h"' not in text:
        text = text.replace('#include "global.h"', '#include "global.h"\n#include "constants/flags.h"', 1)

    old_warp = "SetWarpDestination(MAP_GROUP(MAP_INSIDE_OF_TRUCK), MAP_NUM(MAP_INSIDE_OF_TRUCK), WARP_ID_NONE, -1, -1);"
    new_warp = "SetWarpDestination(MAP_GROUP(MAP_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F), MAP_NUM(MAP_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F), WARP_ID_NONE, 4, 4);"
    if old_warp not in text:
        raise RuntimeError("Nao encontrei SetWarpDestination de MAP_INSIDE_OF_TRUCK em src/new_game.c")
    text = text.replace(old_warp, new_warp, 1)

    old_reset = "RunScriptImmediately(EventScript_ResetAllMapFlags);"
    new_reset = (
        "RunScriptImmediately(EventScript_ResetAllMapFlags);\n"
        "    if (!IS_FRLG)\n"
        "    {\n"
        "        FlagSet(FLAG_CIDADE_ARCEUS_ALWAYS_HIDE);\n"
        "    }"
    )
    if old_reset not in text:
        raise RuntimeError("Nao encontrei EventScript_ResetAllMapFlags em src/new_game.c")
    text = text.replace(old_reset, new_reset, 1)
    write_text("src/new_game.c", text)


def patch_birch_intro(allowed_chars: set[str]) -> None:
    rel = "data/text/birch_speech.inc"
    if not (ROOT / rel).exists():
        print(f"[SKIP] {rel} nao encontrado")
        return

    text = read_text(rel)
    replacements = {
        "gText_Birch_Welcome": (
            'Oi! Bem-vindo ao mundo de\\n'
            'Pok\u00e9mon: CIDADE ARCEUS!\\p'
            'Uma cidade onde humanos e Pok\u00e9mon\\n'
            'vivem e trabalham lado a lado.\\p'
        ),
        "gText_Birch_Pokemon": (
            'Aqui, cada bairro tem sua hist\u00f3ria\\n'
            'e o circuito competitivo \u00e9 levado\\l'
            'muito a s\u00e9rio.\\p'
        ),
        "gText_Birch_MainSpeech": (
            'Sua jornada come\u00e7a no Jardim\\n'
            'Magikarpas, perto da sua fam\u00edlia\\l'
            'e da Escola do bairro.\\p'
        ),
        "gText_Birch_AndYouAre": "Antes de come\u00e7ar, quem \u00e9 voc\u00ea?$",
        "gText_Birch_BoyOrGirl": "Voc\u00ea \u00e9 garoto ou garota?$",
        "gText_Birch_WhatsYourName": "Qual \u00e9 o seu nome?$",
        "gText_Birch_SoItsPlayer": "Ent\u00e3o seu nome \u00e9 {PLAYER}?$",
        "gText_Birch_YourePlayer": (
            'Muito bem, {PLAYER}!\\n'
            'As f\u00e9rias est\u00e3o come\u00e7ando hoje.\\p'
        ),
        "gText_Birch_AreYouReady": (
            'Tudo pronto para escrever sua\\n'
            'hist\u00f3ria em Cidade Arceus?\\p'
        ),
    }

    changed = False
    for label, new_str in replacements.items():
        clean_str = sanitize_gba_text(new_str, allowed_chars)
        if not clean_str.endswith("$"):
            clean_str += "$"
        pat = re.compile(
            rf"^({re.escape(label)}::\s*\n)((?:\s*\.string\s+\"[^\"]*\"\s*\n)+)",
            re.MULTILINE,
        )
        if pat.search(text):
            text = pat.sub(lambda m, s=clean_str: f'{m.group(1)}\t.string "{s}"\n', text, count=1)
            changed = True

    if changed:
        write_text(rel, text)


def patch_mapsec_names(allowed_chars: set[str]) -> None:
    name_by_sec = {
        "MAPSEC_LITTLEROOT_TOWN": sanitize_gba_text("JARDIM MAGIKARPAS", allowed_chars),
        "MAPSEC_ROUTE_117": sanitize_gba_text("DAY CARE DA FAM\u00cdLIA", allowed_chars),
        "MAPSEC_RUSTBORO_CITY": sanitize_gba_text("ESCOLA DO BAIRRO", allowed_chars),
    }

    json_rel = "src/data/region_map/region_map_sections.json"
    if (ROOT / json_rel).exists():
        data = json.loads(read_text(json_rel))
        updated = 0
        for sec in data.get("map_sections", []):
            ms_id = sec.get("id") or sec.get("map_section")
            if ms_id in name_by_sec and "name" in sec:
                sec["name"] = name_by_sec[ms_id]
                updated += 1
        if updated > 0:
            write_text(json_rel, json.dumps(data, indent=2) + "\n")
            return

    hdr_rel = "src/data/region_map/region_map_entries.h"
    if (ROOT / hdr_rel).exists():
        text = read_text(hdr_rel)
        updated = 0
        for ms_id, new_name in name_by_sec.items():
            pat_inline = re.compile(
                rf"(\[{re.escape(ms_id)}\]\s*=\s*\{{[\s\S]*?\.name\s*=\s*_\(\")([^\"]*)(\"\))",
                re.MULTILINE,
            )
            if pat_inline.search(text):
                text = pat_inline.sub(lambda m, s=new_name: f"{m.group(1)}{s}{m.group(3)}", text, count=1)
                updated += 1
        if updated > 0:
            write_text(hdr_rel, text)


def patch_trainer_mae() -> None:
    opp_text = read_text("include/constants/opponents.h")
    if "TRAINER_MAE_MEOWTH" not in opp_text:
        m_count = re.search(r"^(#define\s+TRAINERS_COUNT_EMERALD\s+)(\d+)\b", opp_text, re.MULTILINE)
        if not m_count:
            raise RuntimeError("Nao encontrei TRAINERS_COUNT_EMERALD em include/constants/opponents.h")
        base_id = int(m_count.group(2))
        new_count = base_id + 1
        m_max = re.search(r"#define\s+MAX_TRAINERS_COUNT_EMERALD\s+(\d+)\b", opp_text)
        if m_max and new_count > int(m_max.group(1)):
            raise RuntimeError(f"Limite MAX_TRAINERS_COUNT_EMERALD excedido ({new_count} > {m_max.group(1)})")
        new_defs = f"#define TRAINER_MAE_MEOWTH                  {base_id}\n\n{m_count.group(1)}{new_count}"
        opp_text = opp_text[: m_count.start()] + new_defs + opp_text[m_count.end() :]
        write_text("include/constants/opponents.h", opp_text)

    party_text = read_text("src/data/trainers.party")
    if "=== TRAINER_MAE_MEOWTH ===" in party_text:
        print("[SKIP] TRAINER_MAE_MEOWTH ja presente em src/data/trainers.party")
        return

    # Extrai template feminino valido do proprio trainers.party
    cls_val, pic_val, music_val, ai_val = "Lady", "Lady", "Female", "Basic Trainer"
    for cand in ["TRAINER_CINDY_1", "TRAINER_ROSE_1", "TRAINER_MAY_ROUTE_103_TREECKO", "TRAINER_LASS_1", "TRAINER_SAWYER_1"]:
        m_block = re.search(rf"===\s*{cand}\s*===([\s\S]*?)(?=\n===|\Z)", party_text)
        if m_block:
            blk = m_block.group(1)
            mc = re.search(r"^Class:\s*(.+)$", blk, re.MULTILINE)
            mp = re.search(r"^Pic:\s*(.+)$", blk, re.MULTILINE)
            mm = re.search(r"^Music:\s*(.+)$", blk, re.MULTILINE)
            ma = re.search(r"^AI:\s*(.+)$", blk, re.MULTILINE)
            if mc and mp and mm:
                cls_val = mc.group(1).strip()
                pic_val = mp.group(1).strip()
                music_val = mm.group(1).strip()
                if ma:
                    ai_val = ma.group(1).strip()
                print(f"[INFO] Template da Mae extraido de {cand}: Class={cls_val}, Pic={pic_val}, Music={music_val}")
                break

    mae_block = (
        "\n\n=== TRAINER_MAE_MEOWTH ===\n"
        "Name: MAE\n"
        f"Class: {cls_val}\n"
        f"Pic: {pic_val}\n"
        "Gender: Female\n"
        f"Music: {music_val}\n"
        "Double Battle: No\n"
        f"AI: {ai_val}\n\n"
        "Meowth\n"
        "Level: 5\n"
        "IVs: 12 HP / 12 Atk / 12 Def / 12 SpA / 12 SpD / 12 Spe\n"
        "- Scratch\n"
        "- Growl\n"
    )
    party_text = party_text.rstrip() + mae_block
    write_text("src/data/trainers.party", party_text)


def patch_wild_encounters() -> None:
    rel = "src/data/wild_encounters.json"
    if not (ROOT / rel).exists():
        print(f"[SKIP] {rel} nao encontrado")
        return

    data = json.loads(read_text(rel))
    target_group = None
    for grp in data.get("wild_encounter_groups", []):
        if grp.get("for_maps"):
            target_group = grp
            break
    if not target_group:
        print("[WARN] Grupo for_maps nao encontrado em wild_encounters.json")
        return

    encounters = target_group.get("encounters", [])
    # Descobre quantos slots land_mons usa (padrao = 12)
    slot_count = 12
    for enc in encounters:
        lm = enc.get("land_mons")
        if lm and isinstance(lm.get("mons"), list) and len(lm["mons"]) > 0:
            slot_count = len(lm["mons"])
            break

    sp_bird = pick_existing_species(["SPECIES_PIDOVE", "SPECIES_PIDGEY", "SPECIES_TAILLOW"])
    sp_rodent = pick_existing_species(["SPECIES_RATTATA", "SPECIES_ZIGZAGOON", "SPECIES_SENTRET"])
    sp_dog = pick_existing_species(["SPECIES_LILLIPUP", "SPECIES_POOCHYENA", "SPECIES_GROWLITHE"])
    sp_bug = pick_existing_species(["SPECIES_CATERPIE", "SPECIES_WURMPLE", "SPECIES_WEEDLE"])
    sp_cat = pick_existing_species(["SPECIES_MEOWTH", "SPECIES_SKITTY", "SPECIES_PURRLOIN"])
    sp_plant = pick_existing_species(["SPECIES_ODDISH", "SPECIES_SEEDOT", "SPECIES_HOPPIP"])

    base_12 = [
        {"min_level": 2, "max_level": 3, "species": sp_bird},
        {"min_level": 2, "max_level": 3, "species": sp_rodent},
        {"min_level": 2, "max_level": 4, "species": sp_dog},
        {"min_level": 2, "max_level": 4, "species": sp_bug},
        {"min_level": 3, "max_level": 4, "species": sp_bird},
        {"min_level": 3, "max_level": 4, "species": sp_rodent},
        {"min_level": 3, "max_level": 4, "species": sp_cat},
        {"min_level": 3, "max_level": 4, "species": sp_plant},
        {"min_level": 3, "max_level": 4, "species": sp_dog},
        {"min_level": 3, "max_level": 4, "species": sp_cat},
        {"min_level": 4, "max_level": 4, "species": sp_plant},
        {"min_level": 4, "max_level": 4, "species": sp_cat},
    ]
    mons = [base_12[i % len(base_12)] for i in range(slot_count)]

    existing = None
    for enc in encounters:
        if enc.get("map") == "MAP_LITTLEROOT_TOWN":
            existing = enc
            break

    if existing is not None:
        existing["land_mons"] = {"encounter_rate": 20, "mons": mons}
    else:
        encounters.append(
            {
                "map": "MAP_LITTLEROOT_TOWN",
                "base_label": "gLittlerootTown",
                "land_mons": {"encounter_rate": 20, "mons": mons},
            }
        )

    write_text(rel, json.dumps(data, indent=2) + "\n")


def patch_jardim_magikarpas_map(
    allowed_chars: set[str],
    player_id: str,
    features: dict[str, object],
    layouts_data: dict,
    layouts_by_id: dict[str, dict],
) -> None:
    """
    Constroi Jardim Magikarpas (42x30) exatamente conforme a planta desenhada:
    - Top-Left:  6 Casas bem proximas (2 fileiras de 3)
    - Bot-Left:  Day Care da familia + cercado de Pokemon
    - Center:    Matagal vertical (grama alta selvagem + arvores)
    - Bot-Right: Escola cercada por matos
    - Top-Right: Saida para a Primeira Rota (seta norte)
    """
    map_rel = "data/maps/LittlerootTown/map.json"
    inc_rel = "data/maps/LittlerootTown/scripts.inc"

    mdata = json.loads(read_text(map_rel))
    lid = mdata["layout"]
    lentry = layouts_by_id[lid]
    lentry["width"] = MAP_W
    lentry["height"] = MAP_H
    lentry["primary_tileset"] = "gTileset_General"
    lentry["secondary_tileset"] = "gTileset_Rustboro"

    grid = [[T_GRASS for _ in range(MAP_W)] for _ in range(MAP_H)]
    solid = [[False for _ in range(MAP_W)] for _ in range(MAP_H)]

    def fill_rect(x0: int, y0: int, x1: int, y1: int, mt: int, is_solid: bool = False) -> None:
        for y in range(max(0, y0), min(MAP_H, y1)):
            for x in range(max(0, x0), min(MAP_W, x1)):
                grid[y][x] = mt
                solid[y][x] = is_solid

    def fill_trees(x0: int, y0: int, x1: int, y1: int) -> None:
        for y in range(max(0, y0), min(MAP_H, y1)):
            for x in range(max(0, x0), min(MAP_W, x1)):
                grid[y][x] = T_TREE_2X2[y % 2][x % 2]
                solid[y][x] = True

    def place_building(blueprint: list[list[int]], x0: int, y0: int, door_dx: int | None = None) -> None:
        bh = len(blueprint)
        bw = len(blueprint[0])
        # Garante pavimento T_ROAD embaixo do telhado para zero halo visual
        fill_rect(x0, y0, x0 + bw, y0 + bh, T_ROAD, False)
        for dy, row in enumerate(blueprint):
            for dx, mt in enumerate(row):
                is_door = (door_dx is not None and dy == bh - 1 and dx == door_dx)
                grid[y0 + dy][x0 + dx] = mt
                solid[y0 + dy][x0 + dx] = not is_door

    # 1. Borda de arvores 2 tiles ao redor de todo o bairro
    fill_trees(0, 0, MAP_W, 2)
    fill_trees(0, MAP_H - 2, MAP_W, MAP_H)
    fill_trees(0, 0, 2, MAP_H)
    fill_trees(MAP_W - 2, 0, MAP_W, MAP_H)

    # 2. LADO OESTE - TOP-LEFT: 6 CASAS BEM PROXIMAS (x=2..20, y=2..17)
    # Pavimento urbano unico (sem sobreposicao de calcada sobre asfalto!)
    fill_rect(2, 2, 21, 17, T_ROAD, False)
    # Calcadas organizadas na frente das duas fileiras de casas
    fill_rect(2, 7, 21, 9, T_SIDEWALK, False)
    fill_rect(2, 14, 21, 16, T_SIDEWALK, False)

    # Fileira 1 (3 casas lado a lado, apenas 1 tile entre cada)
    place_building(HOUSE_5X4, 3, 3, door_dx=2)   # Casa 1 = SUA CASA! Porta em (5, 6)
    place_building(HOUSE_5X4, 9, 3, door_dx=None)
    place_building(HOUSE_5X4, 15, 3, door_dx=None)

    # Fileira 2 (3 casas logo abaixo, bem proximas)
    place_building(HOUSE_5X4, 3, 10, door_dx=None)
    place_building(HOUSE_5X4, 9, 10, door_dx=None)
    place_building(HOUSE_5X4, 15, 10, door_dx=None)

    # 3. LADO OESTE - BOT-LEFT: DAY CARE DA FAMILIA (x=2..20, y=17..27)
    # Corredor pavimentado descendo das casas ate a frente do Day Care
    fill_rect(2, 17, 11, 26, T_ROAD, False)
    fill_rect(3, 23, 21, 25, T_SIDEWALK, False)
    # Predio do Day Care em (4, 19) -> Porta em (6, 22)
    place_building(DAYCARE_6X4, 4, 19, door_dx=2)

    # Patio/jardim do Day Care logo ao lado (x=11..20, y=17..23) com flores e grama
    fill_rect(11, 17, 21, 23, T_GRASS, False)
    for fx, fy in ((12, 18), (13, 18), (18, 18), (19, 18), (12, 21), (18, 21)):
        grid[fy][fx] = T_FLOWER
    # Arvorezinha decorativa no canto inferior esquerdo
    fill_trees(2, 26, 21, 28)

    # 4. FAIXA CENTRAL VERTICAL: MATAGAL (x=21..28, y=2..27)
    # Parte norte e sul fechadas por arvores para concentrar travessia pelo matagal
    fill_trees(21, 2, 29, 12)
    fill_trees(21, 25, 29, 28)
    # Faixa densa de grama alta (Matagal!) de y=12 ate y=24: obriga pisar no mato!
    fill_rect(21, 12, 29, 25, T_TALL_GRASS, False)
    # Alguns blocos de arvore dentro das bordas do matagal para dar cara organica
    fill_trees(23, 12, 27, 14)
    fill_trees(24, 23, 28, 25)

    # 5. LADO LESTE - BOT-RIGHT: ESCOLA CERCADA POR MATOS (x=29..39, y=14..27)
    # Matos em volta de toda a Escola!
    fill_rect(29, 14, 40, 28, T_TALL_GRASS, False)
    # Patio limpo sob a Escola + caminho de entrada ate a porta
    fill_rect(31, 17, 38, 24, T_ROAD, False)
    fill_rect(29, 22, 38, 24, T_SIDEWALK, False)
    # Predio da Escola (7x5) em (31, 17) -> Porta em (34, 21)
    place_building(SCHOOL_7X5, 31, 17, door_dx=3)
    # Matos extras na frente/sul e laterais da Escola
    fill_rect(29, 25, 40, 28, T_TALL_GRASS, False)
    fill_rect(38, 14, 40, 25, T_TALL_GRASS, False)
    fill_rect(29, 14, 38, 17, T_TALL_GRASS, False)

    # 6. LADO LESTE - TOP-RIGHT: SAIDA PARA A PRIMEIRA ROTA (x=29..39, y=0..14)
    # Arvores emoldurando a estrada de saida ao norte
    fill_trees(29, 2, 32, 14)
    fill_trees(37, 2, 40, 14)
    # Estrada asfaltada limpa ligando a Escola ate a saida norte (x=32..36, y=0..17)
    fill_rect(32, 0, 37, 17, T_SIDEWALK, False)
    fill_rect(33, 0, 36, 17, T_ROAD, False)
    # Faixa de calcada ligando o patio da Escola a estrada de saida norte
    fill_rect(33, 14, 36, 17, T_ROAD, False)
    # Abertura limpa na borda superior para a Saida Norte (y=0..1)
    for y in (0, 1):
        for x in range(32, 37):
            solid[y][x] = False
        # Trava no topo y=0 para nao sair do limite do mapa
        for x in range(32, 37):
            solid[0][x] = True

    # Grava map.bin com colisao NORMAL (0x0400 para solidos, 0x0000 para livres, elev=3)
    words: list[int] = []
    for y in range(MAP_H):
        for x in range(MAP_W):
            col_bit = 0x0400 if solid[y][x] else 0x0000
            words.append((grid[y][x] & 0x03FF) | col_bit | 0x3000)

    (ROOT / lentry["blockdata_filepath"]).write_bytes(struct.pack(f"<{len(words)}H", *words))

    # Border 2x2 arvores bloqueadas
    bw = int(lentry.get("border_width", 2))
    bh = int(lentry.get("border_height", 2))
    b_words = [
        (T_TREE_2X2[y % 2][x % 2] & 0x03FF) | 0x0400 | 0x3000
        for y in range(bh)
        for x in range(bw)
    ]
    (ROOT / lentry["border_filepath"]).write_bytes(struct.pack(f"<{len(b_words)}H", *b_words))

    # Atualiza map.json de Jardim Magikarpas (warps reais + NPCs + travas)
    mdata["music"] = pick_song(["MUS_VERDANTURF", "MUS_OLDALE", "MUS_RUSTBORO"])
    mdata["region_map_section"] = "MAPSEC_LITTLEROOT_TOWN"
    mdata["show_map_name"] = True
    mdata["map_type"] = "MAP_TYPE_TOWN"
    mdata["allow_cycling"] = True
    mdata["allow_running"] = True
    mdata["connections"] = []

    objs = hide_existing_objects(mdata)
    gfx_pkm1 = pick_existing_gfx(["OBJ_EVENT_GFX_AZURILL", "OBJ_EVENT_GFX_ZIGZAGOON_1", "OBJ_EVENT_GFX_SKITTY", "OBJ_EVENT_GFX_PIKACHU"])
    gfx_pkm2 = pick_existing_gfx(["OBJ_EVENT_GFX_SKITTY", "OBJ_EVENT_GFX_POOCHYENA", "OBJ_EVENT_GFX_MARILL", "OBJ_EVENT_GFX_ZIGZAGOON_1"])

    objs.extend(
        [
            make_npc(
                "LOCALID_CA_VIZINHO",
                pick_existing_gfx(["OBJ_EVENT_GFX_MAN_3", "OBJ_EVENT_GFX_FAT_MAN"]),
                12,
                8,
                "MOVEMENT_TYPE_WANDER_LEFT_AND_RIGHT",
                "CidadeArceus_Bairro_EventScript_Vizinho",
                rx=2,
                ry=0,
            ),
            make_npc(
                "LOCALID_CA_MORADORA",
                pick_existing_gfx(["OBJ_EVENT_GFX_WOMAN_2", "OBJ_EVENT_GFX_TWIN"]),
                8,
                15,
                "MOVEMENT_TYPE_FACE_DOWN",
                "CidadeArceus_Bairro_EventScript_Moradora",
            ),
            make_npc(
                "LOCALID_CA_ESTUDANTE",
                pick_existing_gfx(["OBJ_EVENT_GFX_SCHOOL_KID_M", "OBJ_EVENT_GFX_BOY_2"]),
                30,
                23,
                "MOVEMENT_TYPE_FACE_LEFT",
                "CidadeArceus_Bairro_EventScript_Estudante",
            ),
            make_npc(
                "LOCALID_CA_DAYCARE_PKM1",
                gfx_pkm1,
                14,
                19,
                "MOVEMENT_TYPE_WANDER_AROUND",
                "CidadeArceus_Bairro_EventScript_PkmDayCare",
                rx=2,
                ry=1,
            ),
            make_npc(
                "LOCALID_CA_DAYCARE_PKM2",
                gfx_pkm2,
                17,
                20,
                "MOVEMENT_TYPE_WANDER_AROUND",
                "CidadeArceus_Bairro_EventScript_PkmDayCare",
                rx=1,
                ry=1,
            ),
        ]
    )
    mdata["object_events"] = objs

    # 3 Portas oficiais: 0 = Sua Casa, 1 = Day Care, 2 = Escola
    mdata["warp_events"] = [
        {"x": 5, "y": 6, "elevation": 0, "dest_map": "MAP_LITTLEROOT_TOWN_BRENDANS_HOUSE_1F", "dest_warp_id": "0"},
        {"x": 6, "y": 22, "elevation": 0, "dest_map": "MAP_ROUTE117_POKEMON_DAY_CARE", "dest_warp_id": "0"},
        {"x": 34, "y": 21, "elevation": 0, "dest_map": "MAP_RUSTBORO_CITY_POKEMON_SCHOOL", "dest_warp_id": "0"},
    ]

    # Coord events:
    # 1) Trava na entrada do Matagal (x=21, y=12..24) antes de pegar o inicial no Day Care (var == 1)
    # 2) Saida para a Primeira Rota no canto superior direito (x=32..36, y=2)
    coord_evs = []
    for ty in range(12, 25):
        coord_evs.append(
            {
                "type": "trigger",
                "x": 21,
                "y": ty,
                "elevation": 0,
                "var": "VAR_CIDADE_ARCEUS_STORY",
                "var_value": "1",
                "script": "CidadeArceus_Bairro_EventScript_TravaMatagal",
            }
        )
    for tx in range(32, 37):
        coord_evs.append(
            {
                "type": "trigger",
                "x": tx,
                "y": 2,
                "elevation": 0,
                "var": "VAR_TEMP_0",
                "var_value": "0",
                "script": "CidadeArceus_Bairro_EventScript_SaidaRota1",
            }
        )
    mdata["coord_events"] = coord_evs
    mdata["bg_events"] = []
    write_text(map_rel, json.dumps(mdata, indent=2) + "\n")

    # Scripts do Jardim Magikarpas
    scripts = read_text(inc_rel)
    if "CidadeArceus_Bairro_EventScript_TravaMatagal::" in scripts:
        print("[SKIP] Scripts do Jardim Magikarpas ja presentes")
        return

    scripts = replace_map_scripts_table(scripts, "LittlerootTown_MapScripts", "LittlerootTown_MapScripts::\n\t.byte 0")
    goto_3 = bool(features["goto_3_args"])

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (JARDIM MAGIKARPAS) ===

CidadeArceus_Bairro_EventScript_TravaMatagal::
\tlockall
\tmsgbox CidadeArceus_Bairro_Text_TravaMatagal, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement {player_id}, CidadeArceus_Bairro_Movement_WalkLeft
\twaitmovement 0
\treleaseall
\tend

CidadeArceus_Bairro_EventScript_SaidaRota1::
\tlockall
{make_if_ge('VAR_CIDADE_ARCEUS_STORY', '3', 'CidadeArceus_Bairro_SaidaMarco1Concluido', goto_3)}
\tmsgbox CidadeArceus_Bairro_Text_SaidaAntesEscola, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement {player_id}, CidadeArceus_Bairro_Movement_WalkDown
\twaitmovement 0
\treleaseall
\tend

CidadeArceus_Bairro_SaidaMarco1Concluido:
\tmsgbox CidadeArceus_Bairro_Text_SaidaFimMarco1, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement {player_id}, CidadeArceus_Bairro_Movement_WalkDown
\twaitmovement 0
\treleaseall
\tend

CidadeArceus_Bairro_EventScript_Vizinho::
\tmsgbox CidadeArceus_Bairro_Text_Vizinho, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_Moradora::
\tmsgbox CidadeArceus_Bairro_Text_Moradora, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_Estudante::
\tmsgbox CidadeArceus_Bairro_Text_Estudante, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_PkmDayCare::
\tmsgbox CidadeArceus_Bairro_Text_PkmDayCare, MSGBOX_NPC
\tend

CidadeArceus_Bairro_Movement_WalkLeft:
\twalk_left
\tstep_end

CidadeArceus_Bairro_Movement_WalkDown:
\twalk_down
\tstep_end

CidadeArceus_Bairro_Text_TravaMatagal:
\t.string "Ei! O matagal a frente tem Pok\u00e9mon\\n"
\t.string "selvagens!\\p"
\t.string "Passa primeiro no Day Care da sua\\n"
\t.string "fam\u00edlia ali embaixo para falar com\\l"
\t.string "a sua M\u00c3E.$"

CidadeArceus_Bairro_Text_SaidaAntesEscola:
\t.string "Esta \u00e9 a sa\u00edda para a Primeira Rota!\\p"
\t.string "Passa na Escola aqui embaixo antes\\n"
\t.string "de sair do bairro.$"

CidadeArceus_Bairro_Text_SaidaFimMarco1:
\t.string "Sa\u00edda para a Primeira Rota!\\p"
\t.string "Voc\u00ea concluiu o Marco 1 de Pok\u00e9mon:\\n"
\t.string "Cidade Arceus! A Primeira Rota ser\u00e1\\l"
\t.string "aberta na pr\u00f3xima etapa.$"

CidadeArceus_Bairro_Text_Vizinho:
\t.string "Aqui no Jardim Magikarpas as casas\\n"
\t.string "s\u00e3o bem juntinhas, todo mundo se\\l"
\t.string "conhece.\\p"
\t.string "Seu PAI cuida de Pok\u00e9mon como\\n"
\t.string "ningu\u00e9m nesse bairro!$"

CidadeArceus_Bairro_Text_Moradora:
\t.string "O Day Care da sua fam\u00edlia fica logo\\n"
\t.string "aqui embaixo.\\p"
\t.string "Sua M\u00c3E estava te esperando l\u00e1\\n"
\t.string "dentro com quatro Pok\u00e9bolas!$"

CidadeArceus_Bairro_Text_Estudante:
\t.string "Atravessar o matagal at\u00e9 a Escola \u00e9\\n"
\t.string "um \u00f3timo treino para quem acabou de\\l"
\t.string "pegar o primeiro Pok\u00e9mon.\\p"
\t.string "O Rafael j\u00e1 est\u00e1 l\u00e1 dentro da Escola!$"

CidadeArceus_Bairro_Text_PkmDayCare:
\t.string "O Pok\u00e9mon do Day Care parece super\\n"
\t.string "bem cuidado e feliz!$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_rel, scripts)


def patch_casa_protagonista(allowed_chars: set[str], player_id: str, features: dict[str, object]) -> None:
    """
    Quarto 2F: Pai (cuidador estilo Brock) acorda o jogador, entrega Tenis de
    Corrida + 3 Pocoes e manda ir ao Day Care da familia falar com a Mae.
    Sala 1F: Pai fica em casa com dicas e porta volta para warp 0 de Jardim Magikarpas.
    """
    # --- QUARTO 2F ---
    m2_rel = "data/maps/LittlerootTown_BrendansHouse_2F/map.json"
    i2_rel = "data/maps/LittlerootTown_BrendansHouse_2F/scripts.inc"
    m2 = json.loads(read_text(m2_rel))
    objs2 = hide_existing_objects(m2)
    objs2.append(
        make_npc(
            "LOCALID_CA_PAI_2F",
            pick_existing_gfx(["OBJ_EVENT_GFX_NORMAN", "OBJ_EVENT_GFX_MAN_3"]),
            4,
            3,
            "MOVEMENT_TYPE_FACE_DOWN",
            "CidadeArceus_Quarto_EventScript_PaiFala",
            flag="FLAG_CIDADE_ARCEUS_HIDE_PAI_2F",
        )
    )
    m2["object_events"] = objs2
    m2["coord_events"] = []
    m2["bg_events"] = []
    write_text(m2_rel, json.dumps(m2, indent=2) + "\n")

    s2 = read_text(i2_rel)
    if "CidadeArceus_Quarto_CenaPai::" not in s2:
        s2 = replace_map_scripts_table(
            s2,
            "LittlerootTown_BrendansHouse_2F_MapScripts",
            "LittlerootTown_BrendansHouse_2F_MapScripts::\n\tmap_script MAP_SCRIPT_ON_FRAME_TABLE, CidadeArceus_Quarto_OnFrame\n\t.byte 0",
        )
        respawn_line = (
            "\tsetrespawn HEAL_LOCATION_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F\n"
            if has_heal_location("HEAL_LOCATION_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F")
            else ""
        )
        give_potions = "\tgiveitem ITEM_POTION, 3\n" if features["has_giveitem"] else ""

        extra2 = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (QUARTO 2F - PAI CUIDADOR) ===

CidadeArceus_Quarto_OnFrame:
\tmap_script_2 VAR_CIDADE_ARCEUS_STORY, 0, CidadeArceus_Quarto_CenaPai
\t.2byte 0

CidadeArceus_Quarto_CenaPai::
\tlockall
{respawn_line}\tapplymovement {player_id}, CidadeArceus_Quarto_Movement_FaceUp
\twaitmovement 0
\tmsgbox CidadeArceus_Quarto_Text_PaiAcorda, MSGBOX_DEFAULT
\tsetflag FLAG_SYS_B_DASH
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_Quarto_Text_RecebeuTenis
\twaitfanfare
\twaitmessage
{give_potions}\tmsgbox CidadeArceus_Quarto_Text_PaiMandaDayCare, MSGBOX_DEFAULT
\tclosemessage
\tfadescreen FADE_TO_BLACK
\tremoveobject LOCALID_CA_PAI_2F
\tsetflag FLAG_CIDADE_ARCEUS_HIDE_PAI_2F
\tfadescreen FADE_FROM_BLACK
\tsetvar VAR_CIDADE_ARCEUS_STORY, 1
\treleaseall
\tend

CidadeArceus_Quarto_EventScript_PaiFala::
\tmsgbox CidadeArceus_Quarto_Text_PaiCurto, MSGBOX_NPC
\tend

CidadeArceus_Quarto_Movement_FaceUp:
\tface_up
\tstep_end

CidadeArceus_Quarto_Text_PaiAcorda:
\t.string "PAI: Bom dia! Acorda que hoje \u00e9\\n"
\t.string "um grande dia!\\p"
\t.string "Eu j\u00e1 preparei a ra\u00e7\u00e3o dos Pok\u00e9mon\\n"
\t.string "do nosso Day Care e deixei um kit\\l"
\t.string "de cuidados separado para voc\u00ea.\\p"
\t.string "Toma este presente: um par de T\u00eanis\\n"
\t.string "de Corrida e algumas Po\u00e7\u00f5es para\\l"
\t.string "cuidar bem do seu futuro parceiro!$"

CidadeArceus_Quarto_Text_RecebeuTenis:
\t.string "Voc\u00ea recebeu T\u00eanis de Corrida do PAI!\\n"
\t.string "(Segure B para correr)$"

CidadeArceus_Quarto_Text_PaiMandaDayCare:
\t.string "PAI: Cuidar de Pok\u00e9mon vai muito\\n"
\t.string "al\u00e9m de batalhar: \u00e9 alimenta\u00e7\u00e3o,\\l"
\t.string "descanso e confian\u00e7a.\\p"
\t.string "Agora desce e vai at\u00e9 o Day Care da\\n"
\t.string "fam\u00edlia ali embaixo no bairro.\\p"
\t.string "Sua M\u00c3E est\u00e1 te esperando l\u00e1 com\\n"
\t.string "o seu primeiro Pok\u00e9mon!$"

CidadeArceus_Quarto_Text_PaiCurto:
\t.string "PAI: Vai l\u00e1 no Day Care da fam\u00edlia,\\n"
\t.string "sua M\u00c3E est\u00e1 te esperando!$"
"""
        s2 = s2.rstrip() + "\n" + sanitize_gba_text(extra2, allowed_chars)
        write_text(i2_rel, s2)

    # --- SALA 1F ---
    m1_rel = "data/maps/LittlerootTown_BrendansHouse_1F/map.json"
    i1_rel = "data/maps/LittlerootTown_BrendansHouse_1F/scripts.inc"
    m1 = json.loads(read_text(m1_rel))
    # Ajusta os warps de saida da casa para voltar na porta 0 (5, 6) do Jardim Magikarpas
    for we in m1.get("warp_events", []):
        if we.get("dest_map") == "MAP_LITTLEROOT_TOWN":
            we["dest_warp_id"] = "0"
    objs1 = hide_existing_objects(m1)
    objs1.append(
        make_npc(
            "LOCALID_CA_PAI_1F",
            pick_existing_gfx(["OBJ_EVENT_GFX_NORMAN", "OBJ_EVENT_GFX_MAN_3"]),
            5,
            6,
            "MOVEMENT_TYPE_FACE_DOWN",
            "CidadeArceus_Sala_EventScript_Pai",
        )
    )
    m1["object_events"] = objs1
    m1["coord_events"] = []
    write_text(m1_rel, json.dumps(m1, indent=2) + "\n")

    s1 = read_text(i1_rel)
    if "CidadeArceus_Sala_EventScript_Pai::" not in s1:
        s1 = replace_map_scripts_table(
            s1,
            "LittlerootTown_BrendansHouse_1F_MapScripts",
            "LittlerootTown_BrendansHouse_1F_MapScripts::\n\t.byte 0",
        )
        goto_3 = bool(features["goto_3_args"])
        extra1 = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (SALA 1F) ===

CidadeArceus_Sala_EventScript_Pai::
\tlock
\tfaceplayer
{make_if_ge('VAR_CIDADE_ARCEUS_STORY', '2', 'CidadeArceus_Sala_PaiCura', goto_3)}
\tmsgbox CidadeArceus_Sala_Text_PaiAntes, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_PaiCura:
\tmsgbox CidadeArceus_Sala_Text_PaiCuraAntes, MSGBOX_DEFAULT
\tclosemessage
\tfadescreen FADE_TO_BLACK
\tplayfanfare MUS_HEAL
\twaitfanfare
\tspecial HealPlayerParty
\tfadescreen FADE_FROM_BLACK
\tmsgbox CidadeArceus_Sala_Text_PaiCuraDepois, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_Text_PaiAntes:
\t.string "PAI: O Day Care da fam\u00edlia fica\\n"
\t.string "descendo a rua, no canto de baixo\\l"
\t.string "do bairro. Sua M\u00c3E est\u00e1 l\u00e1!$"

CidadeArceus_Sala_Text_PaiCuraAntes:
\t.string "PAI: Opa! Deixa eu preparar um lanche\\n"
\t.string "e dar uma geral no seu time!$"

CidadeArceus_Sala_Text_PaiCuraDepois:
\t.string "PAI: Prontinho! Seus Pok\u00e9mon est\u00e3o\\n"
\t.string "com a energia no m\u00e1ximo!$"
"""
        s1 = s1.rstrip() + "\n" + sanitize_gba_text(extra1, allowed_chars)
        write_text(i1_rel, s1)


def patch_day_care(
    allowed_chars: set[str],
    features: dict[str, object],
    layouts_by_id: dict[str, dict],
) -> None:
    """
    Day Care da Familia (MAP_ROUTE117_POKEMON_DAY_CARE):
    - 4 Pokebolas fisicas (Elekid, Magby, Togepi com Pound, Budew) com sprite + cry
    - Logo apos escolher: 1a batalha contra a Mae (Meowth Nv. 5, sem whiteout)
    - Cura automatica + entrega de 10 Pokebolas + libera Matagal rumo a Escola
    """
    map_rel = "data/maps/Route117_PokemonDayCare/map.json"
    inc_rel = "data/maps/Route117_PokemonDayCare/scripts.inc"

    mdata = json.loads(read_text(map_rel))
    # Garante que a porta do Day Care volta para o warp 1 (porta do Day Care em Jardim Magikarpas)
    for we in mdata.get("warp_events", []):
        we["dest_map"] = "MAP_LITTLEROOT_TOWN"
        we["dest_warp_id"] = "1"

    reachable, w, h = get_reachable_floor_tiles(mdata, layouts_by_id)
    # Posicoes preferidas no salao aberto do Day Care (y=4..6, com porta em y=7)
    # Verifica via BFS se todas sao alcancaveis; se nao, escolhe linha livre automaticamente
    preferred_mom = (3, 4)
    preferred_balls = [(5, 4), (6, 4), (7, 4), (8, 4)]

    def can_use_layout(mom_pos: tuple[int, int], balls: list[tuple[int, int]]) -> bool:
        if not reachable:
            return True
        if mom_pos not in reachable:
            return False
        for bx, by in balls:
            if (bx, by) not in reachable or (bx, by + 1) not in reachable:
                return False
        return True

    mom_pos = preferred_mom
    ball_pos = preferred_balls
    if not can_use_layout(mom_pos, ball_pos):
        # Procura uma linha livre com pelo menos 5 tiles continuos alcancaveis + linha livre abaixo
        found = False
        for y in range(2, max(3, h - 2)):
            for x in range(1, max(2, w - 5)):
                cand_mom = (x, y)
                cand_balls = [(x + 1, y), (x + 2, y), (x + 3, y), (x + 4, y)]
                if can_use_layout(cand_mom, cand_balls):
                    mom_pos = cand_mom
                    ball_pos = cand_balls
                    found = True
                    break
            if found:
                break
        if not found and reachable:
            pts = sorted(reachable, key=lambda p: (p[1], p[0]))
            if len(pts) >= 5:
                mom_pos = pts[0]
                ball_pos = pts[1:5]

    print(f"[INFO] Day Care posicoes validadas: Mae={mom_pos}, 4 Pokebolas={ball_pos}")

    objs = hide_existing_objects(mdata)
    objs.append(
        make_npc(
            "LOCALID_CA_MAE_DC",
            "OBJ_EVENT_GFX_MOM",
            mom_pos[0],
            mom_pos[1],
            "MOVEMENT_TYPE_FACE_DOWN",
            "CidadeArceus_DayCare_EventScript_Mae",
        )
    )
    ball_specs = [
        ("LOCALID_CA_BALL_ELEKID", "CidadeArceus_DayCare_EventScript_BallElekid"),
        ("LOCALID_CA_BALL_MAGBY", "CidadeArceus_DayCare_EventScript_BallMagby"),
        ("LOCALID_CA_BALL_TOGEPI", "CidadeArceus_DayCare_EventScript_BallTogepi"),
        ("LOCALID_CA_BALL_BUDEW", "CidadeArceus_DayCare_EventScript_BallBudew"),
    ]
    for (lid, scr), (bx, by) in zip(ball_specs, ball_pos):
        objs.append(
            make_npc(
                lid,
                "OBJ_EVENT_GFX_ITEM_BALL",
                bx,
                by,
                "MOVEMENT_TYPE_FACE_DOWN",
                scr,
                flag="FLAG_CIDADE_ARCEUS_HIDE_BALLS",
            )
        )

    mdata["object_events"] = objs
    mdata["coord_events"] = []
    mdata["bg_events"] = []
    mdata["region_map_section"] = "MAPSEC_ROUTE_117"
    write_text(map_rel, json.dumps(mdata, indent=2) + "\n")

    scripts = read_text(inc_rel)
    if "CidadeArceus_DayCare_EventScript_Mae::" in scripts:
        print("[SKIP] Scripts do Day Care ja presentes")
        return

    scripts = replace_map_scripts_table(
        scripts,
        "Route117_PokemonDayCare_MapScripts",
        "Route117_PokemonDayCare_MapScripts::\n\t.byte 0",
    )

    goto_3 = bool(features["goto_3_args"])
    has_pic = bool(features["has_showmonpic"])
    has_cry = bool(features["has_playmoncry"])
    cry_const = str(features["cry_const"])
    has_setmonmove = bool(features["has_setmonmove"])
    give_balls = "\tgiveitem ITEM_POKE_BALL, 10\n" if features["has_giveitem"] else ""

    def mon_preview(species: str) -> tuple[str, str]:
        pre = ""
        post = ""
        if has_pic:
            pre += f"\tshowmonpic {species}, 10, 3\n"
            post += "\thidemonpic\n"
        if has_cry:
            pre += f"\tplaymoncry {species}, {cry_const}\n\twaitmoncry\n"
        return pre, post

    p_ele, h_ele = mon_preview("SPECIES_ELEKID")
    p_mag, h_mag = mon_preview("SPECIES_MAGBY")
    p_tog, h_tog = mon_preview("SPECIES_TOGEPI")
    p_bud, h_bud = mon_preview("SPECIES_BUDEW")

    togepi_give = (
        "\tgivemon SPECIES_TOGEPI, 5\n\tsetmonmove 0, 0, MOVE_POUND\n\tsetmonmove 0, 1, MOVE_GROWL"
        if has_setmonmove
        else "\tgivemon SPECIES_TOGEPI, 5, move1=MOVE_POUND, move2=MOVE_GROWL"
    )

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (DAY CARE DA FAMILIA) ===

CidadeArceus_DayCare_EventScript_Mae::
\tlock
\tfaceplayer
{make_if_ge('VAR_CIDADE_ARCEUS_STORY', '2', 'CidadeArceus_DayCare_MaeCura', goto_3)}
\tmsgbox CidadeArceus_DayCare_Text_MaeBoasVindas, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_DayCare_MaeCura:
\tmsgbox CidadeArceus_DayCare_Text_MaeCuraAntes, MSGBOX_DEFAULT
\tclosemessage
\tfadescreen FADE_TO_BLACK
\tplayfanfare MUS_HEAL
\twaitfanfare
\tspecial HealPlayerParty
\tfadescreen FADE_FROM_BLACK
\tmsgbox CidadeArceus_DayCare_Text_MaeCuraDepois, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_DayCare_EventScript_BallElekid::
\tlockall
{p_ele}\tmsgbox CidadeArceus_DayCare_Text_PerguntaElekid, MSGBOX_YESNO
{h_ele}{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_DayCare_PegarElekid', goto_3)}
\treleaseall
\tend

CidadeArceus_DayCare_EventScript_BallMagby::
\tlockall
{p_mag}\tmsgbox CidadeArceus_DayCare_Text_PerguntaMagby, MSGBOX_YESNO
{h_mag}{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_DayCare_PegarMagby', goto_3)}
\treleaseall
\tend

CidadeArceus_DayCare_EventScript_BallTogepi::
\tlockall
{p_tog}\tmsgbox CidadeArceus_DayCare_Text_PerguntaTogepi, MSGBOX_YESNO
{h_tog}{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_DayCare_PegarTogepi', goto_3)}
\treleaseall
\tend

CidadeArceus_DayCare_EventScript_BallBudew::
\tlockall
{p_bud}\tmsgbox CidadeArceus_DayCare_Text_PerguntaBudew, MSGBOX_YESNO
{h_bud}{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_DayCare_PegarBudew', goto_3)}
\treleaseall
\tend

CidadeArceus_DayCare_PegarElekid:
\tgivemon SPECIES_ELEKID, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 1
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_DayCare_Text_RecebeuElekid
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_DayCare_PosEscolhaBatalhaMae

CidadeArceus_DayCare_PegarMagby:
\tgivemon SPECIES_MAGBY, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 2
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_DayCare_Text_RecebeuMagby
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_DayCare_PosEscolhaBatalhaMae

CidadeArceus_DayCare_PegarTogepi:
{togepi_give}
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 3
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_DayCare_Text_RecebeuTogepi
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_DayCare_PosEscolhaBatalhaMae

CidadeArceus_DayCare_PegarBudew:
\tgivemon SPECIES_BUDEW, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 4
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_DayCare_Text_RecebeuBudew
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_DayCare_PosEscolhaBatalhaMae

CidadeArceus_DayCare_PosEscolhaBatalhaMae:
\tsetflag FLAG_SYS_POKEMON_GET
\tsetflag FLAG_CIDADE_ARCEUS_HIDE_BALLS
\tremoveobject LOCALID_CA_BALL_ELEKID
\tremoveobject LOCALID_CA_BALL_MAGBY
\tremoveobject LOCALID_CA_BALL_TOGEPI
\tremoveobject LOCALID_CA_BALL_BUDEW
\tmsgbox CidadeArceus_DayCare_Text_MaeChamaBatalha, MSGBOX_DEFAULT
\tclosemessage
\tsetflag FLAG_CIDADE_ARCEUS_NO_WHITEOUT
\ttrainerbattle_no_intro TRAINER_MAE_MEOWTH, CidadeArceus_DayCare_Text_MaeDerrota
\tclearflag FLAG_CIDADE_ARCEUS_NO_WHITEOUT
\tspecial HealPlayerParty
\tmsgbox CidadeArceus_DayCare_Text_MaePosBatalha, MSGBOX_DEFAULT
{give_balls}\tmsgbox CidadeArceus_DayCare_Text_MaeMandaEscola, MSGBOX_DEFAULT
\tsetvar VAR_CIDADE_ARCEUS_STORY, 2
\treleaseall
\tend

CidadeArceus_DayCare_Text_MaeBoasVindas:
\t.string "M\u00c3E: Oi, querido! Que bom que voc\u00ea\\n"
\t.string "veio at\u00e9 o nosso Day Care.\\p"
\t.string "Seu PAI cuidou com muito carinho\\n"
\t.string "destes quatro filhotes aqui.\\p"
\t.string "Eu j\u00e1 vivi o circuito profissional\\n"
\t.string "por dentro... sei o quanto o meio\\l"
\t.string "pode ser duro, mas confio em voc\u00ea.\\p"
\t.string "Vai ali nas 4 Pok\u00e9bolas e escolhe\\n"
\t.string "o parceiro que mais combinar contigo!$"

CidadeArceus_DayCare_Text_PerguntaElekid:
\t.string "Esta Pok\u00e9bola tem ELEKID (El\u00e9trico)!\\n"
\t.string "Quer escolher o ELEKID?$"

CidadeArceus_DayCare_Text_PerguntaMagby:
\t.string "Esta Pok\u00e9bola tem MAGBY (Fogo)!\\n"
\t.string "Quer escolher o MAGBY?$"

CidadeArceus_DayCare_Text_PerguntaTogepi:
\t.string "Esta Pok\u00e9bola tem TOGEPI (Fada)!\\n"
\t.string "Quer escolher o TOGEPI?$"

CidadeArceus_DayCare_Text_PerguntaBudew:
\t.string "Esta Pok\u00e9bola tem BUDEW (Planta)!\\n"
\t.string "Quer escolher o BUDEW?$"

CidadeArceus_DayCare_Text_RecebeuElekid:
\t.string "Voc\u00ea recebeu ELEKID da sua M\u00c3E!$"

CidadeArceus_DayCare_Text_RecebeuMagby:
\t.string "Voc\u00ea recebeu MAGBY da sua M\u00c3E!$"

CidadeArceus_DayCare_Text_RecebeuTogepi:
\t.string "Voc\u00ea recebeu TOGEPI da sua M\u00c3E!$"

CidadeArceus_DayCare_Text_RecebeuBudew:
\t.string "Voc\u00ea recebeu BUDEW da sua M\u00c3E!$"

CidadeArceus_DayCare_Text_MaeChamaBatalha:
\t.string "M\u00c3E: Excelente escolha! Mas antes de\\n"
\t.string "encarar o matagal l\u00e1 fora, vamos\\l"
\t.string "fazer sua primeira batalha de teste!\\p"
\t.string "Vai, MEOWTH! Mostra como se luta!$"

CidadeArceus_DayCare_Text_MaeDerrota:
\t.string "Muito bem! Voc\u00ea tem instinto de\\n"
\t.string "treinador de verdade!$"

CidadeArceus_DayCare_Text_MaePosBatalha:
\t.string "M\u00c3E: \u00d3tima primeira batalha! J\u00e1\\n"
\t.string "curei seu parceiro para ele ficar\\l"
\t.string "novinho em folha.\\p"
\t.string "Leva estas Pok\u00e9bolas tamb\u00e9m para\\n"
\t.string "capturar Pok\u00e9mon no caminho.$"

CidadeArceus_DayCare_Text_MaeMandaEscola:
\t.string "M\u00c3E: Agora atravessa o matagal no\\n"
\t.string "meio do bairro e vai at\u00e9 a Escola.\\p"
\t.string "Sempre que precisar curar sua equipe,\\n"
\t.string "passa aqui no Day Care!$"

CidadeArceus_DayCare_Text_MaeCuraAntes:
\t.string "M\u00c3E: Oi! Deixa eu cuidar da sua\\n"
\t.string "equipe aqui no Day Care.$"

CidadeArceus_DayCare_Text_MaeCuraDepois:
\t.string "M\u00c3E: Prontinho! Todos descansados.\\n"
\t.string "Boa sorte l\u00e1 na Escola!$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_rel, scripts)


def patch_escola(
    allowed_chars: set[str],
    features: dict[str, object],
    layouts_by_id: dict[str, dict],
) -> None:
    """
    Escola do Bairro (MAP_RUSTBORO_CITY_POKEMON_SCHOOL):
    - Porta volta para warp 2 (porta da Escola em Jardim Magikarpas)
    - Rafael, Professora e colegas na sala de aula
    """
    map_rel = "data/maps/RustboroCity_PokemonSchool/map.json"
    inc_rel = "data/maps/RustboroCity_PokemonSchool/scripts.inc"

    mdata = json.loads(read_text(map_rel))
    for we in mdata.get("warp_events", []):
        we["dest_map"] = "MAP_LITTLEROOT_TOWN"
        we["dest_warp_id"] = "2"

    reachable, w, h = get_reachable_floor_tiles(mdata, layouts_by_id)
    # Escolhe 3 posicoes livres garantidas dentro da sala de aula
    pref_rafael = (4, 5)
    pref_prof = (5, 2)
    pref_aluno = (2, 6)

    def pick_or_fallback(pref: tuple[int, int], used: set[tuple[int, int]]) -> tuple[int, int]:
        if not reachable or (pref in reachable and pref not in used):
            used.add(pref)
            return pref
        # Ponto alcancavel mais proximo do preferido
        cands = [p for p in reachable if p not in used]
        if not cands:
            return pref
        best = min(cands, key=lambda p: abs(p[0] - pref[0]) + abs(p[1] - pref[1]))
        used.add(best)
        return best

    used_pts: set[tuple[int, int]] = set()
    # Evita bloquear a porta
    for we in mdata.get("warp_events", []):
        used_pts.add((int(we["x"]), int(we["y"])))
        used_pts.add((int(we["x"]), int(we["y"]) - 1))

    p_rafael = pick_or_fallback(pref_rafael, used_pts)
    p_prof = pick_or_fallback(pref_prof, used_pts)
    p_aluno = pick_or_fallback(pref_aluno, used_pts)
    print(f"[INFO] Escola posicoes validadas: Rafael={p_rafael}, Prof={p_prof}, Aluno={p_aluno}")

    objs = hide_existing_objects(mdata)
    objs.extend(
        [
            make_npc(
                "LOCALID_CA_RAFAEL",
                pick_existing_gfx(["OBJ_EVENT_GFX_RIVAL_BRENDAN_NORMAL", "OBJ_EVENT_GFX_WALLY", "OBJ_EVENT_GFX_BOY_1"]),
                p_rafael[0],
                p_rafael[1],
                "MOVEMENT_TYPE_FACE_DOWN",
                "CidadeArceus_Escola_EventScript_Rafael",
            ),
            make_npc(
                "LOCALID_CA_PROFESSORA",
                pick_existing_gfx(["OBJ_EVENT_GFX_WOMAN_4", "OBJ_EVENT_GFX_WOMAN_2"]),
                p_prof[0],
                p_prof[1],
                "MOVEMENT_TYPE_FACE_DOWN",
                "CidadeArceus_Escola_EventScript_Professora",
            ),
            make_npc(
                "LOCALID_CA_ALUNO",
                pick_existing_gfx(["OBJ_EVENT_GFX_SCHOOL_KID_M", "OBJ_EVENT_GFX_YOUNGSTER"]),
                p_aluno[0],
                p_aluno[1],
                "MOVEMENT_TYPE_FACE_UP",
                "CidadeArceus_Escola_EventScript_Aluno",
            ),
        ]
    )
    mdata["object_events"] = objs
    mdata["coord_events"] = []
    mdata["bg_events"] = []
    mdata["region_map_section"] = "MAPSEC_RUSTBORO_CITY"
    write_text(map_rel, json.dumps(mdata, indent=2) + "\n")

    scripts = read_text(inc_rel)
    if "CidadeArceus_Escola_EventScript_Rafael::" in scripts:
        print("[SKIP] Scripts da Escola ja presentes")
        return

    scripts = replace_map_scripts_table(
        scripts,
        "RustboroCity_PokemonSchool_MapScripts",
        "RustboroCity_PokemonSchool_MapScripts::\n\t.byte 0",
    )
    goto_3 = bool(features["goto_3_args"])

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (ESCOLA DO BAIRRO) ===

CidadeArceus_Escola_EventScript_Rafael::
\tlock
\tfaceplayer
{make_if_ge('VAR_CIDADE_ARCEUS_STORY', '3', 'CidadeArceus_Escola_RafaelDepois', goto_3)}
\tmsgbox CidadeArceus_Escola_Text_RafaelIntro, MSGBOX_DEFAULT
\tsetvar VAR_CIDADE_ARCEUS_STORY, 3
\trelease
\tend

CidadeArceus_Escola_RafaelDepois:
\tmsgbox CidadeArceus_Escola_Text_RafaelDepois, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Escola_EventScript_Professora::
\tmsgbox CidadeArceus_Escola_Text_Professora, MSGBOX_NPC
\tend

CidadeArceus_Escola_EventScript_Aluno::
\tmsgbox CidadeArceus_Escola_Text_Aluno, MSGBOX_NPC
\tend

CidadeArceus_Escola_Text_RafaelIntro:
\t.string "RAFAEL: At\u00e9 que enfim chegou!\\n"
\t.string "Vi que voc\u00ea atravessou o matagal\\l"
\t.string "com seu primeiro Pok\u00e9mon.\\p"
\t.string "O evento de encerramento do ano\\n"
\t.string "letivo vai come\u00e7ar logo mais.\\p"
\t.string "Treina bem a sua equipe nos matos\\n"
\t.string "em volta da Escola. A sa\u00edda para a\\l"
\t.string "Primeira Rota fica logo aqui acima!$"

CidadeArceus_Escola_Text_RafaelDepois:
\t.string "RAFAEL: N\u00e3o perde tempo. Quem quer\\n"
\t.string "chegar no circuito profissional da\\l"
\t.string "Cidade Arceus treina todo dia.$"

CidadeArceus_Escola_Text_Professora:
\t.string "Bem-vindo \u00e0 Escola do Jardim\\n"
\t.string "Magikarpas!\\p"
\t.string "Os matos em volta da Escola s\u00e3o\\n"
\t.string "seguros para alunos iniciantes\\l"
\t.string "treinarem suas primeiras capturas.$"

CidadeArceus_Escola_Text_Aluno:
\t.string "Eu consegui capturar um Pok\u00e9mon no\\n"
\t.string "matagal bem ali fora!$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_rel, scripts)


def main() -> None:
    print("=== Aplicando Pokemon: Cidade Arceus (Marco 1 Definitivo) ===")
    allowed_chars = load_charmap_chars()
    player_id = detect_player_local_id()
    features = detect_script_features()
    print(f"[INFO] Player ID: {player_id}")

    layouts_data = json.loads(read_text("data/layouts/layouts.json"))
    layouts_by_id = {entry["id"]: entry for entry in layouts_data.get("layouts", [])}

    patch_flags_and_battle_config()
    patch_vars()
    patch_new_game()
    patch_birch_intro(allowed_chars)
    patch_mapsec_names(allowed_chars)
    patch_trainer_mae()
    patch_wild_encounters()
    patch_jardim_magikarpas_map(allowed_chars, player_id, features, layouts_data, layouts_by_id)
    patch_casa_protagonista(allowed_chars, player_id, features)
    patch_day_care(allowed_chars, features, layouts_by_id)
    patch_escola(allowed_chars, features, layouts_by_id)

    write_text("data/layouts/layouts.json", json.dumps(layouts_data, indent=2) + "\n")
    print("=== Marco 1 Definitivo aplicado com sucesso! ===")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERRO FATAL] {exc}", file=sys.stderr)
        sys.exit(1)
