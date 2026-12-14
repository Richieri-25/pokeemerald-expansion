#!/usr/bin/env python3
"""
Pokemon: Cidade Arceus - Aplicador Automatico do Marco 1
Alvo: pokeemerald-expansion (v1.18.0, branch master)

O que este script aplica automaticamente antes da compilacao no GitHub Actions:
1. Flags persistentes (NO_WHITEOUT, ALWAYS_HIDE, HIDE_MOM_2F) + include/config/battle.h
2. Variaveis persistentes (INTRO_STATE = 0x4083, STARTER = 0x4091)
3. Inicio limpo em src/new_game.c (sem caminhao/relogio, direto no Quarto 2F)
4. Quatro treinadores do Rival Rafael (Elekid, Magby, Togepi com Pound, Budew)
5. Adaptacao completa dos 4 mapas do Marco 1:
   - Quarto 2F (Cena 1: Mae + pista sutil do passado)
   - Sala 1F (Cena 2: trava na porta + Pai com escolha dos 4 bebes Nv. 5)
   - Jardim Magikarpas / Rua Timburr (Cena 3: bairro + NPCs + bloqueio norte)
   - Escola (Cena 4: Rival Rafael + batalha Nv. 5 sem whiteout + cura + gancho)
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent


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
    """Extrai caracteres individuais suportados em charmap.txt."""
    text = read_text("charmap.txt")
    chars: set[str] = set()
    for match in re.finditer(r"'([^'\\])'\s*=", text):
        chars.add(match.group(1))
    for code in range(32, 127):
        chars.add(chr(code))
    return chars


def sanitize_gba_text(text: str, allowed_chars: set[str]) -> str:
    """Garante que nenhum caractere fora do charmap.txt quebre o preproc."""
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
    """Detecta se o repositorio usa LOCALID_PLAYER ou OBJ_EVENT_ID_PLAYER."""
    ev_objs = read_text("include/constants/event_objects.h")
    if re.search(r"#define\s+LOCALID_PLAYER\b", ev_objs):
        return "LOCALID_PLAYER"
    if re.search(r"#define\s+OBJ_EVENT_ID_PLAYER\b", ev_objs):
        return "OBJ_EVENT_ID_PLAYER"
    return "0xFF"


def has_heal_location(name: str) -> bool:
    p = ROOT / "include/constants/heal_locations.h"
    if not p.exists():
        return False
    return bool(re.search(rf"\b{re.escape(name)}\b", p.read_text(encoding="utf-8")))


def detect_script_features() -> dict[str, object]:
    """Inspeciona asm/macros/event.inc e headers para evitar divergencias de versao."""
    event_inc = read_text("asm/macros/event.inc")

    m_goto = re.search(r"^\s*\.macro\s+goto_if_eq\b([^\n]*)", event_inc, re.MULTILINE)
    goto_args = [a.strip() for a in m_goto.group(1).split(",") if a.strip()] if m_goto else []
    goto_3_args = len(goto_args) >= 3

    has_dyn_push = bool(re.search(r"^\s*\.macro\s+dynmultipush\b", event_inc, re.MULTILINE))
    m_dyn_mc = re.search(r"^\s*\.macro\s+dynmultichoice\b([^\n]*)", event_inc, re.MULTILINE)
    dyn_mc_args: list[str] | None = None
    if has_dyn_push and m_dyn_mc:
        raw_args = [
            a.strip().split(":")[0].split("=")[0].strip()
            for a in m_dyn_mc.group(1).split(",")
            if a.strip()
        ]
        sm_path = ROOT / "include/constants/script_menu.h"
        script_menu_h = sm_path.read_text(encoding="utf-8") if sm_path.exists() else ""
        if "DYN_MULTICHOICE_CB_NONE" in script_menu_h and raw_args:
            dyn_mc_args = raw_args

    has_setmonmove = bool(re.search(r"^\s*\.macro\s+setmonmove\b", event_inc, re.MULTILINE))

    if not re.search(r"^\s*\.macro\s+trainerbattle_no_intro\b", event_inc, re.MULTILINE):
        raise RuntimeError("Macro trainerbattle_no_intro nao encontrada em asm/macros/event.inc")

    print(
        f"[INFO] Features detectadas: goto_3_args={goto_3_args}, "
        f"dynmultichoice={dyn_mc_args}, setmonmove={has_setmonmove}"
    )
    return {
        "goto_3_args": goto_3_args,
        "dyn_mc_args": dyn_mc_args,
        "has_setmonmove": has_setmonmove,
    }


def make_if_eq(var_name: str, val: str, label: str, goto_3_args: bool) -> str:
    if goto_3_args:
        return f"\tgoto_if_eq {var_name}, {val}, {label}"
    return f"\tcompare {var_name}, {val}\n\tgoto_if_eq {label}"


def make_if_ge(var_name: str, val: str, label: str, goto_3_args: bool) -> str:
    if goto_3_args:
        return f"\tgoto_if_ge {var_name}, {val}, {label}"
    return f"\tcompare {var_name}, {val}\n\tgoto_if_ge {label}"


def patch_flags_and_battle_config() -> None:
    flags_text = read_text("include/constants/flags.h")
    if "FLAG_CIDADE_ARCEUS_NO_WHITEOUT" in flags_text:
        print("[SKIP] Flags Cidade Arceus ja presentes em include/constants/flags.h")
        m_hex = re.search(r"#define\s+FLAG_CIDADE_ARCEUS_NO_WHITEOUT\s+(0x[0-9A-Fa-f]+)", flags_text)
        no_whiteout_hex = m_hex.group(1) if m_hex else "FLAG_CIDADE_ARCEUS_NO_WHITEOUT"
    else:
        unused = re.findall(
            r"^(#define\s+(FLAG_UNUSED_0x[0-9A-Fa-f]+)\s+(0x[0-9A-Fa-f]+).*)$",
            flags_text,
            re.MULTILINE,
        )
        if len(unused) < 3:
            raise RuntimeError("Nao encontrei 3 flags FLAG_UNUSED_0x... livres em include/constants/flags.h")

        (_, _, hex1), (_, _, hex2), (line3, _, hex3) = unused[0], unused[1], unused[2]
        no_whiteout_hex = hex1
        addition = (
            f"{line3}\n"
            f"\n// Pokemon: Cidade Arceus (Marco 1)\n"
            f"#define FLAG_CIDADE_ARCEUS_NO_WHITEOUT {hex1}\n"
            f"#define FLAG_CIDADE_ARCEUS_ALWAYS_HIDE {hex2}\n"
            f"#define FLAG_CIDADE_ARCEUS_HIDE_MOM_2F {hex3}"
        )
        flags_text = flags_text.replace(line3, addition, 1)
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
    if "VAR_CIDADE_ARCEUS_INTRO_STATE" in vars_text:
        print("[SKIP] Vars Cidade Arceus ja presentes em include/constants/vars.h")
        return

    m1 = re.search(r"^(#define\s+\w+\s+0x4083\b.*)$", vars_text, re.MULTILINE)
    m2 = re.search(r"^(#define\s+\w+\s+0x4091\b.*)$", vars_text, re.MULTILINE)
    if not m1 or not m2:
        raise RuntimeError("Nao encontrei as variaveis 0x4083 e 0x4091 em include/constants/vars.h")

    vars_text = vars_text.replace(
        m1.group(1),
        f"{m1.group(1)}\n#define VAR_CIDADE_ARCEUS_INTRO_STATE 0x4083",
        1,
    )
    vars_text = vars_text.replace(
        m2.group(1),
        f"{m2.group(1)}\n#define VAR_CIDADE_ARCEUS_STARTER     0x4091",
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
        raise RuntimeError("Nao encontrei o SetWarpDestination de MAP_INSIDE_OF_TRUCK em src/new_game.c")
    text = text.replace(old_warp, new_warp, 1)

    old_reset = "RunScriptImmediately(EventScript_ResetAllMapFlags);"
    new_reset = (
        "RunScriptImmediately(EventScript_ResetAllMapFlags);\n"
        "    if (!IS_FRLG)\n"
        "    {\n"
        "        FlagSet(FLAG_CIDADE_ARCEUS_ALWAYS_HIDE);\n"
        "        FlagSet(FLAG_SYS_B_DASH);\n"
        "    }"
    )
    if old_reset not in text:
        raise RuntimeError("Nao encontrei EventScript_ResetAllMapFlags em src/new_game.c")
    text = text.replace(old_reset, new_reset, 1)

    write_text("src/new_game.c", text)


def patch_trainers() -> None:
    opp_text = read_text("include/constants/opponents.h")
    if "TRAINER_RAFAEL_ELEKID" not in opp_text:
        m_count = re.search(r"^(#define\s+TRAINERS_COUNT_EMERALD\s+)(\d+)\b", opp_text, re.MULTILINE)
        if not m_count:
            raise RuntimeError("Nao encontrei TRAINERS_COUNT_EMERALD em include/constants/opponents.h")
        base_id = int(m_count.group(2))
        new_count = base_id + 4
        m_max = re.search(r"#define\s+MAX_TRAINERS_COUNT_EMERALD\s+(\d+)\b", opp_text)
        if m_max and new_count > int(m_max.group(1)):
            raise RuntimeError(f"Limite MAX_TRAINERS_COUNT_EMERALD excedido ({new_count} > {m_max.group(1)})")

        new_defs = (
            f"#define TRAINER_RAFAEL_ELEKID               {base_id}\n"
            f"#define TRAINER_RAFAEL_MAGBY                {base_id + 1}\n"
            f"#define TRAINER_RAFAEL_TOGEPI               {base_id + 2}\n"
            f"#define TRAINER_RAFAEL_BUDEW                {base_id + 3}\n\n"
            f"{m_count.group(1)}{new_count}"
        )
        opp_text = opp_text[: m_count.start()] + new_defs + opp_text[m_count.end() :]
        write_text("include/constants/opponents.h", opp_text)

    party_text = read_text("src/data/trainers.party")
    if "=== TRAINER_RAFAEL_ELEKID ===" in party_text:
        print("[SKIP] Treinadores do Rafael ja existem em src/data/trainers.party")
        return

    ref_candidates = [
        "TRAINER_BRENDAN_ROUTE_103_TREECKO",
        "TRAINER_WALLY_MAUVILLE",
        "TRAINER_CALVIN_1",
        "TRAINER_SAWYER_1",
    ]
    cls_val, pic_val, music_val, ai_val = "Hiker", "Hiker", "Hiker", "Basic Trainer"
    for cand in ref_candidates:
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
                print(f"[INFO] Template do Rival extraido de {cand}: Class={cls_val}, Pic={pic_val}, Music={music_val}")
                break

    rafael_specs = [
        ("TRAINER_RAFAEL_ELEKID", "Elekid", ["Quick Attack", "Leer"]),
        ("TRAINER_RAFAEL_MAGBY", "Magby", ["Ember", "Leer"]),
        ("TRAINER_RAFAEL_TOGEPI", "Togepi", ["Pound", "Growl"]),
        ("TRAINER_RAFAEL_BUDEW", "Budew", ["Absorb", "Growth"]),
    ]

    blocks = ["\n"]
    for tid, species, moves in rafael_specs:
        moves_str = "\n".join(f"- {mv}" for mv in moves)
        blocks.append(
            f"=== {tid} ===\n"
            f"Name: RAFAEL\n"
            f"Class: {cls_val}\n"
            f"Pic: {pic_val}\n"
            f"Gender: Male\n"
            f"Music: {music_val}\n"
            f"Double Battle: No\n"
            f"AI: {ai_val}\n\n"
            f"{species}\n"
            f"Level: 5\n"
            f"IVs: 15 HP / 15 Atk / 15 Def / 15 SpA / 15 SpD / 15 Spe\n"
            f"{moves_str}\n"
        )

    party_text = party_text.rstrip() + "\n" + "\n".join(blocks)
    write_text("src/data/trainers.party", party_text)


def replace_map_scripts_table(scripts_text: str, map_scripts_label: str, new_table: str) -> str:
    pattern = re.compile(
        rf"^{re.escape(map_scripts_label)}::[\s\S]*?^\s*\.byte\s+0\s*$",
        re.MULTILINE,
    )
    if not pattern.search(scripts_text):
        raise RuntimeError(f"Tabela '{map_scripts_label}::' nao encontrada no scripts.inc")
    return pattern.sub(new_table.strip(), scripts_text, count=1)


def hide_existing_objects(map_data: dict) -> list[dict]:
    """Esconde NPCs/objetos originais de Hoenn preservando todos os local_id."""
    objs = map_data.get("object_events", [])
    cleaned = []
    for obj in objs:
        if str(obj.get("local_id", "")).startswith("LOCALID_CA_"):
            continue
        obj_copy = dict(obj)
        obj_copy["flag"] = "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE"
        cleaned.append(obj_copy)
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


def patch_quarto_2f(allowed_chars: set[str], player_id: str) -> None:
    map_path = "data/maps/LittlerootTown_BrendansHouse_2F/map.json"
    inc_path = "data/maps/LittlerootTown_BrendansHouse_2F/scripts.inc"

    data = json.loads(read_text(map_path))
    objs = hide_existing_objects(data)
    objs.append(
        make_npc(
            "LOCALID_CA_MOM_2F",
            "OBJ_EVENT_GFX_MOM",
            4,
            3,
            "MOVEMENT_TYPE_FACE_DOWN",
            "CidadeArceus_Quarto_EventScript_MaeFala",
            flag="FLAG_CIDADE_ARCEUS_HIDE_MOM_2F",
        )
    )
    data["object_events"] = objs
    data["coord_events"] = []
    data["bg_events"] = []
    write_text(map_path, json.dumps(data, indent=2) + "\n")

    scripts = read_text(inc_path)
    if "CidadeArceus_Quarto_Cena1::" in scripts:
        print("[SKIP] Scripts do Quarto 2F ja presentes")
        return

    new_table = """
LittlerootTown_BrendansHouse_2F_MapScripts::
\tmap_script MAP_SCRIPT_ON_FRAME_TABLE, CidadeArceus_Quarto_OnFrame
\t.byte 0
"""
    scripts = replace_map_scripts_table(scripts, "LittlerootTown_BrendansHouse_2F_MapScripts", new_table)

    respawn_line = (
        "\tsetrespawn HEAL_LOCATION_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F\n"
        if has_heal_location("HEAL_LOCATION_LITTLEROOT_TOWN_BRENDANS_HOUSE_2F")
        else ""
    )

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (QUARTO 2F) ===

CidadeArceus_Quarto_OnFrame:
\tmap_script_2 VAR_CIDADE_ARCEUS_INTRO_STATE, 0, CidadeArceus_Quarto_Cena1
\t.2byte 0

CidadeArceus_Quarto_Cena1::
\tlockall
{respawn_line}\tapplymovement {player_id}, CidadeArceus_Quarto_Movement_FaceUp
\twaitmovement 0
\tmsgbox CidadeArceus_Quarto_Text_MaeAcorda, MSGBOX_DEFAULT
\tclosemessage
\tfadescreen FADE_TO_BLACK
\tremoveobject LOCALID_CA_MOM_2F
\tsetflag FLAG_CIDADE_ARCEUS_HIDE_MOM_2F
\tfadescreen FADE_FROM_BLACK
\tsetvar VAR_CIDADE_ARCEUS_INTRO_STATE, 1
\treleaseall
\tend

CidadeArceus_Quarto_EventScript_MaeFala::
\tmsgbox CidadeArceus_Quarto_Text_MaeCurta, MSGBOX_NPC
\tend

CidadeArceus_Quarto_Movement_FaceUp:
\tface_up
\tstep_end

CidadeArceus_Quarto_Text_MaeAcorda:
\t.string "MAE: Bom dia, dorminhoco!\\n"
\t.string "Finalmente chegaram as f\u00e9rias.\\p"
\t.string "Voce nem conseguiu dormir direito\\n"
\t.string "pensando no circuito competitivo, n\u00e9?\\p"
\t.string "Eu fico orgulhosa de ver voce\\n"
\t.string "sonhando alto assim...\\p"
\t.string "S\u00f3 toma cuidado quando crescer nesse\\n"
\t.string "meio. Nos bastidores, grandes marcas\\l"
\t.string "e patrocinadores nem sempre jogam\\l"
\t.string "limpo...\\p"
\t.string "...Desculpa, bobagem minha! Hoje \u00e9\\n"
\t.string "um dia especial para voce.\\p"
\t.string "Desce l\u00e1 para a sala. Seu PAI est\u00e1\\n"
\t.string "esperando com uma surpresa.$"

CidadeArceus_Quarto_Text_MaeCurta:
\t.string "MAE: Desce l\u00e1 para a sala,\\n"
\t.string "seu PAI est\u00e1 te esperando.$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_path, scripts)


def build_starter_menu_script(features: dict[str, object]) -> str:
    goto_3 = bool(features["goto_3_args"])
    dyn_args = features["dyn_mc_args"]

    if isinstance(dyn_args, list):
        arg_map = {
            "left": "0",
            "top": "0",
            "ignorebpress": "TRUE",
            "ignore_b_press": "TRUE",
            "maxbeforescroll": "4",
            "max_before_scroll": "4",
            "shouldsort": "FALSE",
            "should_sort": "FALSE",
            "initial": "0",
            "initialselected": "0",
            "initial_selected": "0",
            "callbacks": "DYN_MULTICHOICE_CB_NONE",
            "callback": "DYN_MULTICHOICE_CB_NONE",
        }
        mapped = [arg_map.get(a.lower()) for a in dyn_args]
        if all(v is not None for v in mapped):
            call_args = ", ".join(str(v) for v in mapped)
            return (
                "CidadeArceus_Sala_EscolherMenu:\n"
                "\tmsgbox CidadeArceus_Sala_Text_EscolhaQual, MSGBOX_DEFAULT\n"
                "\tdynmultipush CidadeArceus_Sala_Text_OptElekid, 0\n"
                "\tdynmultipush CidadeArceus_Sala_Text_OptMagby, 1\n"
                "\tdynmultipush CidadeArceus_Sala_Text_OptTogepi, 2\n"
                "\tdynmultipush CidadeArceus_Sala_Text_OptBudew, 3\n"
                f"\tdynmultichoice {call_args}\n"
                f"{make_if_eq('VAR_RESULT', '0', 'CidadeArceus_Sala_ConfirmaElekid', goto_3)}\n"
                f"{make_if_eq('VAR_RESULT', '1', 'CidadeArceus_Sala_ConfirmaMagby', goto_3)}\n"
                f"{make_if_eq('VAR_RESULT', '2', 'CidadeArceus_Sala_ConfirmaTogepi', goto_3)}\n"
                "\tgoto CidadeArceus_Sala_ConfirmaBudew\n"
            )

    return (
        "CidadeArceus_Sala_EscolherMenu:\n"
        "\tmsgbox CidadeArceus_Sala_Text_PerguntaElekid, MSGBOX_YESNO\n"
        f"{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarElekid', goto_3)}\n"
        "\tmsgbox CidadeArceus_Sala_Text_PerguntaMagby, MSGBOX_YESNO\n"
        f"{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarMagby', goto_3)}\n"
        "\tmsgbox CidadeArceus_Sala_Text_PerguntaTogepi, MSGBOX_YESNO\n"
        f"{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarTogepi', goto_3)}\n"
        "\tmsgbox CidadeArceus_Sala_Text_PerguntaBudew, MSGBOX_YESNO\n"
        f"{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarBudew', goto_3)}\n"
        "\tgoto CidadeArceus_Sala_EscolherMenu\n"
    )


def patch_sala_1f(allowed_chars: set[str], player_id: str, features: dict[str, object]) -> None:
    map_path = "data/maps/LittlerootTown_BrendansHouse_1F/map.json"
    inc_path = "data/maps/LittlerootTown_BrendansHouse_1F/scripts.inc"

    data = json.loads(read_text(map_path))
    objs = hide_existing_objects(data)
    objs.append(
        make_npc(
            "LOCALID_CA_MOM_1F",
            "OBJ_EVENT_GFX_MOM",
            2,
            6,
            "MOVEMENT_TYPE_FACE_RIGHT",
            "CidadeArceus_Sala_EventScript_Mae",
        )
    )
    objs.append(
        make_npc(
            "LOCALID_CA_DAD_1F",
            "OBJ_EVENT_GFX_NORMAN",
            5,
            6,
            "MOVEMENT_TYPE_FACE_RIGHT",
            "CidadeArceus_Sala_EventScript_Pai",
        )
    )
    data["object_events"] = objs
    data["coord_events"] = [
        {
            "type": "trigger",
            "x": 8,
            "y": 8,
            "elevation": 0,
            "var": "VAR_CIDADE_ARCEUS_INTRO_STATE",
            "var_value": "1",
            "script": "CidadeArceus_Sala_EventScript_TravaPorta",
        },
        {
            "type": "trigger",
            "x": 9,
            "y": 8,
            "elevation": 0,
            "var": "VAR_CIDADE_ARCEUS_INTRO_STATE",
            "var_value": "1",
            "script": "CidadeArceus_Sala_EventScript_TravaPorta",
        },
    ]
    write_text(map_path, json.dumps(data, indent=2) + "\n")

    scripts = read_text(inc_path)
    if "CidadeArceus_Sala_EventScript_Pai::" in scripts:
        print("[SKIP] Scripts da Sala 1F ja presentes")
        return

    new_table = """
LittlerootTown_BrendansHouse_1F_MapScripts::
\t.byte 0
"""
    scripts = replace_map_scripts_table(scripts, "LittlerootTown_BrendansHouse_1F_MapScripts", new_table)

    goto_3 = bool(features["goto_3_args"])
    has_setmonmove = bool(features["has_setmonmove"])
    togepi_give = (
        "\tgivemon SPECIES_TOGEPI, 5\n\tsetmonmove 0, 0, MOVE_POUND\n\tsetmonmove 0, 1, MOVE_GROWL"
        if has_setmonmove
        else "\tgivemon SPECIES_TOGEPI, 5, move1=MOVE_POUND, move2=MOVE_GROWL"
    )
    menu_block = build_starter_menu_script(features)

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (SALA 1F) ===

CidadeArceus_Sala_EventScript_TravaPorta::
\tlockall
\tmsgbox CidadeArceus_Sala_Text_TravaPorta, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement {player_id}, CidadeArceus_Sala_Movement_WalkUp
\twaitmovement 0
\treleaseall
\tend

CidadeArceus_Sala_EventScript_Mae::
\tlock
\tfaceplayer
{make_if_ge('VAR_CIDADE_ARCEUS_INTRO_STATE', '2', 'CidadeArceus_Sala_MaeCura', goto_3)}
\tmsgbox CidadeArceus_Sala_Text_MaeFalaComPai, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_MaeCura:
\tmsgbox CidadeArceus_Sala_Text_MaeCuraAntes, MSGBOX_DEFAULT
\tclosemessage
\tfadescreen FADE_TO_BLACK
\tplayfanfare MUS_HEAL
\twaitfanfare
\tspecial HealPlayerParty
\tfadescreen FADE_FROM_BLACK
\tmsgbox CidadeArceus_Sala_Text_MaeCuraDepois, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_EventScript_Pai::
\tlock
\tfaceplayer
{make_if_ge('VAR_CIDADE_ARCEUS_INTRO_STATE', '2', 'CidadeArceus_Sala_PaiDepois', goto_3)}
\tmsgbox CidadeArceus_Sala_Text_PaiIntro, MSGBOX_DEFAULT
{menu_block}

CidadeArceus_Sala_ConfirmaElekid:
\tmsgbox CidadeArceus_Sala_Text_PerguntaElekid, MSGBOX_YESNO
{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarElekid', goto_3)}
\tgoto CidadeArceus_Sala_EscolherMenu

CidadeArceus_Sala_ConfirmaMagby:
\tmsgbox CidadeArceus_Sala_Text_PerguntaMagby, MSGBOX_YESNO
{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarMagby', goto_3)}
\tgoto CidadeArceus_Sala_EscolherMenu

CidadeArceus_Sala_ConfirmaTogepi:
\tmsgbox CidadeArceus_Sala_Text_PerguntaTogepi, MSGBOX_YESNO
{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarTogepi', goto_3)}
\tgoto CidadeArceus_Sala_EscolherMenu

CidadeArceus_Sala_ConfirmaBudew:
\tmsgbox CidadeArceus_Sala_Text_PerguntaBudew, MSGBOX_YESNO
{make_if_eq('VAR_RESULT', 'YES', 'CidadeArceus_Sala_DarBudew', goto_3)}
\tgoto CidadeArceus_Sala_EscolherMenu

CidadeArceus_Sala_DarElekid:
\tgivemon SPECIES_ELEKID, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 1
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_Sala_Text_RecebeuElekid
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_Sala_FinalizarEscolha

CidadeArceus_Sala_DarMagby:
\tgivemon SPECIES_MAGBY, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 2
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_Sala_Text_RecebeuMagby
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_Sala_FinalizarEscolha

CidadeArceus_Sala_DarTogepi:
{togepi_give}
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 3
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_Sala_Text_RecebeuTogepi
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_Sala_FinalizarEscolha

CidadeArceus_Sala_DarBudew:
\tgivemon SPECIES_BUDEW, 5
\tsetvar VAR_CIDADE_ARCEUS_STARTER, 4
\tplayfanfare MUS_OBTAIN_ITEM
\tmessage CidadeArceus_Sala_Text_RecebeuBudew
\twaitfanfare
\twaitmessage
\tgoto CidadeArceus_Sala_FinalizarEscolha

CidadeArceus_Sala_FinalizarEscolha:
\tsetflag FLAG_SYS_POKEMON_GET
\tsetvar VAR_CIDADE_ARCEUS_INTRO_STATE, 2
\tmsgbox CidadeArceus_Sala_Text_PaiPosEscolha, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_PaiDepois:
\tmsgbox CidadeArceus_Sala_Text_PaiDicaEscola, MSGBOX_DEFAULT
\trelease
\tend

CidadeArceus_Sala_Movement_WalkUp:
\twalk_up
\tstep_end

CidadeArceus_Sala_Text_TravaPorta:
\t.string "PAI: Ei, calma! Fala comigo aqui na\\n"
\t.string "sala antes de sair para a Rua Timburr.$"

CidadeArceus_Sala_Text_MaeFalaComPai:
\t.string "MAE: Vai falar com seu PAI ali na\\n"
\t.string "mesa. Ele separou algo para voce.$"

CidadeArceus_Sala_Text_MaeCuraAntes:
\t.string "MAE: Deixa eu dar uma olhada no seu\\n"
\t.string "Pok\u00e9mon para ele descansar um pouco.$"

CidadeArceus_Sala_Text_MaeCuraDepois:
\t.string "MAE: Prontinho! Ele est\u00e1 zerado\\n"
\t.string "e pronto para outra.$"

CidadeArceus_Sala_Text_PaiIntro:
\t.string "PAI: E a\u00ed, tudo pronto? Eu nunca\\n"
\t.string "entrei no circuito oficial, mas passo\\l"
\t.string "o dia inteiro lidando com Pok\u00e9mon no\\l"
\t.string "trabalho.\\p"
\t.string "Consegui a guarda de quatro filhotes\\n"
\t.string "bem cuidados e com muito potencial\\l"
\t.string "para evoluir.\\p"
\t.string "Voce fez 15 anos e quer levar o\\n"
\t.string "competitivo a s\u00e9rio. Escolhe um deles\\l"
\t.string "para ser seu primeiro parceiro.$"

CidadeArceus_Sala_Text_EscolhaQual:
\t.string "PAI: Qual dos quatro voce quer?$"

CidadeArceus_Sala_Text_OptElekid:
\t.string "ELEKID (El\u00e9trico)$"

CidadeArceus_Sala_Text_OptMagby:
\t.string "MAGBY (Fogo)$"

CidadeArceus_Sala_Text_OptTogepi:
\t.string "TOGEPI (Fada)$"

CidadeArceus_Sala_Text_OptBudew:
\t.string "BUDEW (Planta)$"

CidadeArceus_Sala_Text_PerguntaElekid:
\t.string "PAI: Quer escolher o ELEKID?\\n"
\t.string "El\u00e9trico, r\u00e1pido e cheio de energia.$"

CidadeArceus_Sala_Text_PerguntaMagby:
\t.string "PAI: Quer escolher o MAGBY?\\n"
\t.string "Fogo puro, \u00f3timo no ataque.$"

CidadeArceus_Sala_Text_PerguntaTogepi:
\t.string "PAI: Quer escolher o TOGEPI?\\n"
\t.string "Pequeno agora, mas vira um gigante.$"

CidadeArceus_Sala_Text_PerguntaBudew:
\t.string "PAI: Quer escolher o BUDEW?\\n"
\t.string "Planta e Veneno, bem estrat\u00e9gico.$"

CidadeArceus_Sala_Text_RecebeuElekid:
\t.string "Voce recebeu ELEKID do seu PAI!$"

CidadeArceus_Sala_Text_RecebeuMagby:
\t.string "Voce recebeu MAGBY do seu PAI!$"

CidadeArceus_Sala_Text_RecebeuTogepi:
\t.string "Voce recebeu TOGEPI do seu PAI!$"

CidadeArceus_Sala_Text_RecebeuBudew:
\t.string "Voce recebeu BUDEW do seu PAI!$"

CidadeArceus_Sala_Text_PaiPosEscolha:
\t.string "PAI: Otima escolha! Cuida bem dele\\n"
\t.string "e j\u00e1 testa o ritmo l\u00e1 fora.\\p"
\t.string "D\u00e1 um pulo na Escola aqui no Jardim\\n"
\t.string "Magikarpas. O pessoal est\u00e1 se\\l"
\t.string "reunindo l\u00e1 antes do encerramento\\l"
\t.string "do ano letivo.$"

CidadeArceus_Sala_Text_PaiDicaEscola:
\t.string "PAI: A Escola fica logo descendo a\\n"
\t.string "Rua Timburr. Passa l\u00e1 para encontrar\\l"
\t.string "o pessoal!$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_path, scripts)


def patch_jardim_magikarpas(allowed_chars: set[str], player_id: str) -> None:
    map_path = "data/maps/LittlerootTown/map.json"
    inc_path = "data/maps/LittlerootTown/scripts.inc"

    data = json.loads(read_text(map_path))
    objs = hide_existing_objects(data)
    objs.extend(
        [
            make_npc(
                "LOCALID_CA_MORADORA",
                "OBJ_EVENT_GFX_TWIN",
                16,
                10,
                "MOVEMENT_TYPE_WANDER_AROUND",
                "CidadeArceus_Bairro_EventScript_Moradora",
                rx=1,
                ry=2,
            ),
            make_npc(
                "LOCALID_CA_TRABALHADOR",
                "OBJ_EVENT_GFX_FAT_MAN",
                12,
                13,
                "MOVEMENT_TYPE_WANDER_AROUND",
                "CidadeArceus_Bairro_EventScript_Trabalhador",
                rx=2,
                ry=1,
            ),
            make_npc(
                "LOCALID_CA_ESTUDANTE",
                "OBJ_EVENT_GFX_BOY_2",
                14,
                17,
                "MOVEMENT_TYPE_WANDER_AROUND",
                "CidadeArceus_Bairro_EventScript_Estudante",
                rx=2,
                ry=1,
            ),
        ]
    )
    data["object_events"] = objs
    data["coord_events"] = [
        {
            "type": "trigger",
            "x": 10,
            "y": 1,
            "elevation": 3,
            "var": "VAR_TEMP_0",
            "var_value": "0",
            "script": "CidadeArceus_Bairro_EventScript_BloqueioNorte",
        },
        {
            "type": "trigger",
            "x": 11,
            "y": 1,
            "elevation": 3,
            "var": "VAR_TEMP_0",
            "var_value": "0",
            "script": "CidadeArceus_Bairro_EventScript_BloqueioNorte",
        },
    ]

    new_bgs = []
    for bg in data.get("bg_events", []):
        bg_copy = dict(bg)
        if bg_copy.get("type") == "sign":
            bg_copy["script"] = "CidadeArceus_Bairro_EventScript_Placa"
        new_bgs.append(bg_copy)
    data["bg_events"] = new_bgs
    write_text(map_path, json.dumps(data, indent=2) + "\n")

    scripts = read_text(inc_path)
    if "CidadeArceus_Bairro_EventScript_BloqueioNorte::" in scripts:
        print("[SKIP] Scripts do Jardim Magikarpas ja presentes")
        return

    new_table = """
LittlerootTown_MapScripts::
\t.byte 0
"""
    scripts = replace_map_scripts_table(scripts, "LittlerootTown_MapScripts", new_table)

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (JARDIM MAGIKARPAS / RUA TIMBURR) ===

CidadeArceus_Bairro_EventScript_BloqueioNorte::
\tlockall
\tmsgbox CidadeArceus_Bairro_Text_BloqueioNorte, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement {player_id}, CidadeArceus_Bairro_Movement_WalkDown
\twaitmovement 0
\treleaseall
\tend

CidadeArceus_Bairro_EventScript_Moradora::
\tmsgbox CidadeArceus_Bairro_Text_Moradora, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_Trabalhador::
\tmsgbox CidadeArceus_Bairro_Text_Trabalhador, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_Estudante::
\tmsgbox CidadeArceus_Bairro_Text_Estudante, MSGBOX_NPC
\tend

CidadeArceus_Bairro_EventScript_Placa::
\tmsgbox CidadeArceus_Bairro_Text_Placa, MSGBOX_SIGN
\tend

CidadeArceus_Bairro_Movement_WalkDown:
\twalk_down
\tstep_end

CidadeArceus_Bairro_Text_BloqueioNorte:
\t.string "A avenida para o Centro da Cidade\\n"
\t.string "Arceus ainda est\u00e1 fechada nesta\\l"
\t.string "etapa. Passa na Escola aqui no\\l"
\t.string "Jardim Magikarpas primeiro!$"

CidadeArceus_Bairro_Text_Moradora:
\t.string "A Rua Timburr fica bem mais calma\\n"
\t.string "quando come\u00e7am as f\u00e9rias da escola.\\p"
\t.string "Vi o Rafael indo para o pr\u00e9dio da\\n"
\t.string "Escola ali embaixo faz pouco tempo.$"

CidadeArceus_Bairro_Text_Trabalhador:
\t.string "Aqui no Jardim Magikarpas quase todo\\n"
\t.string "mundo trabalha lado a lado com\\l"
\t.string "Pok\u00e9mon: oficina, obra, entregas...\\p"
\t.string "O pessoal da Cidade Arceus leva\\n"
\t.string "batalha competitiva muito a s\u00e9rio.$"

CidadeArceus_Bairro_Text_Estudante:
\t.string "Ei! O pr\u00e9dio da Escola fica logo ali\\n"
\t.string "\u00e0 esquerda.\\p"
\t.string "O Rafael disse que queria testar o\\n"
\t.string "primeiro Pok\u00e9mon dele contra voce!$"

CidadeArceus_Bairro_Text_Placa:
\t.string "JARDIM MAGIKARPAS - RUA TIMBURR\\n"
\t.string "Ao sul: Escola do Bairro.$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_path, scripts)


def patch_escola(allowed_chars: set[str], features: dict[str, object]) -> None:
    map_path = "data/maps/LittlerootTown_ProfessorBirchsLab/map.json"
    inc_path = "data/maps/LittlerootTown_ProfessorBirchsLab/scripts.inc"

    data = json.loads(read_text(map_path))
    objs = hide_existing_objects(data)
    objs.extend(
        [
            make_npc(
                "LOCALID_CA_RAFAEL",
                "OBJ_EVENT_GFX_RIVAL_BRENDAN_NORMAL",
                6,
                10,
                "MOVEMENT_TYPE_FACE_DOWN",
                "CidadeArceus_Escola_EventScript_RafaelFala",
            ),
            make_npc(
                "LOCALID_CA_COORDENADOR",
                "OBJ_EVENT_GFX_SCIENTIST_1",
                9,
                8,
                "MOVEMENT_TYPE_FACE_LEFT",
                "CidadeArceus_Escola_EventScript_Coordenador",
            ),
        ]
    )
    data["object_events"] = objs
    data["coord_events"] = []
    data["bg_events"] = []
    write_text(map_path, json.dumps(data, indent=2) + "\n")

    scripts = read_text(inc_path)
    if "CidadeArceus_Escola_CenaRival::" in scripts:
        print("[SKIP] Scripts da Escola ja presentes")
        return

    new_table = """
LittlerootTown_ProfessorBirchsLab_MapScripts::
\tmap_script MAP_SCRIPT_ON_FRAME_TABLE, CidadeArceus_Escola_OnFrame
\t.byte 0
"""
    scripts = replace_map_scripts_table(scripts, "LittlerootTown_ProfessorBirchsLab_MapScripts", new_table)

    goto_3 = bool(features["goto_3_args"])

    extra = f"""

@ === POKEMON: CIDADE ARCEUS - MARCO 1 (ESCOLA / PRIMEIRA BATALHA) ===

CidadeArceus_Escola_OnFrame:
\tmap_script_2 VAR_CIDADE_ARCEUS_INTRO_STATE, 2, CidadeArceus_Escola_CenaRival
\t.2byte 0

CidadeArceus_Escola_CenaRival::
\tlockall
\tapplymovement LOCALID_CA_RAFAEL, CidadeArceus_Escola_Movement_Aproximar
\twaitmovement 0
\tmsgbox CidadeArceus_Escola_Text_RafaelPreBatalha, MSGBOX_DEFAULT
\tclosemessage
\tsetflag FLAG_CIDADE_ARCEUS_NO_WHITEOUT
{make_if_eq('VAR_CIDADE_ARCEUS_STARTER', '1', 'CidadeArceus_Escola_LutaMagby', goto_3)}
{make_if_eq('VAR_CIDADE_ARCEUS_STARTER', '2', 'CidadeArceus_Escola_LutaBudew', goto_3)}
{make_if_eq('VAR_CIDADE_ARCEUS_STARTER', '3', 'CidadeArceus_Escola_LutaElekid', goto_3)}
\tgoto CidadeArceus_Escola_LutaTogepi

CidadeArceus_Escola_LutaMagby:
\ttrainerbattle_no_intro TRAINER_RAFAEL_MAGBY, CidadeArceus_Escola_Text_RafaelDerrota
\tgoto CidadeArceus_Escola_PosBatalha

CidadeArceus_Escola_LutaBudew:
\ttrainerbattle_no_intro TRAINER_RAFAEL_BUDEW, CidadeArceus_Escola_Text_RafaelDerrota
\tgoto CidadeArceus_Escola_PosBatalha

CidadeArceus_Escola_LutaElekid:
\ttrainerbattle_no_intro TRAINER_RAFAEL_ELEKID, CidadeArceus_Escola_Text_RafaelDerrota
\tgoto CidadeArceus_Escola_PosBatalha

CidadeArceus_Escola_LutaTogepi:
\ttrainerbattle_no_intro TRAINER_RAFAEL_TOGEPI, CidadeArceus_Escola_Text_RafaelDerrota
\tgoto CidadeArceus_Escola_PosBatalha

CidadeArceus_Escola_PosBatalha:
\tclearflag FLAG_CIDADE_ARCEUS_NO_WHITEOUT
\tspecial HealPlayerParty
\tmsgbox CidadeArceus_Escola_Text_RafaelPosBatalha, MSGBOX_DEFAULT
\tclosemessage
\tapplymovement LOCALID_CA_RAFAEL, CidadeArceus_Escola_Movement_Afastar
\twaitmovement 0
\tsetvar VAR_CIDADE_ARCEUS_INTRO_STATE, 3
\treleaseall
\tend

CidadeArceus_Escola_EventScript_RafaelFala::
\tmsgbox CidadeArceus_Escola_Text_RafaelDepois, MSGBOX_NPC
\tend

CidadeArceus_Escola_EventScript_Coordenador::
\tmsgbox CidadeArceus_Escola_Text_Coordenador, MSGBOX_NPC
\tend

CidadeArceus_Escola_Movement_Aproximar:
\twalk_down
\tstep_end

CidadeArceus_Escola_Movement_Afastar:
\twalk_up
\twalk_right
\tface_down
\tstep_end

CidadeArceus_Escola_Text_RafaelPreBatalha:
\t.string "RAFAEL: Voce demorou. Fiquei sabendo\\n"
\t.string "que recebeu seu primeiro Pok\u00e9mon hoje.\\p"
\t.string "Se a gente quer mesmo entrar no\\n"
\t.string "circuito profissional da Cidade Arceus,\\l"
\t.string "nao d\u00e1 para perder tempo.\\p"
\t.string "Eu tamb\u00e9m j\u00e1 estou com o meu parceiro\\n"
\t.string "pronto. Vamos fazer uma batalha s\u00e9ria\\l"
\t.string "agora para medir o n\u00edvel!$"

CidadeArceus_Escola_Text_RafaelDerrota:
\t.string "Interessante... Voce tem boa leitura\\n"
\t.string "de batalha para um come\u00e7o.$"

CidadeArceus_Escola_Text_RafaelPosBatalha:
\t.string "RAFAEL: Bom teste. Curei nossos\\n"
\t.string "Pok\u00e9mon para ningu\u00e9m sair desgastado.\\p"
\t.string "Deu para ver exatamente o que preciso\\n"
\t.string "ajustar na minha estrat\u00e9gia.\\p"
\t.string "O evento comunit\u00e1rio de encerramento\\n"
\t.string "da escola j\u00e1 est\u00e1 quase pronto.\\l"
\t.string "Continua treinando. A gente se ve l\u00e1!$"

CidadeArceus_Escola_Text_RafaelDepois:
\t.string "RAFAEL: Vou revisar meus dados antes\\n"
\t.string "do evento de encerramento da escola.\\l"
\t.string "Quem quer virar profissional nao\\l"
\t.string "improvisa.$"

CidadeArceus_Escola_Text_Coordenador:
\t.string "Bem-vindo \u00e0 Escola do Jardim\\n"
\t.string "Magikarpas!\\p"
\t.string "Estamos organizando o evento\\n"
\t.string "comunit\u00e1rio de encerramento do ano.\\l"
\t.string "Logo mais ele estar\u00e1 aberto!$"
"""
    scripts = scripts.rstrip() + "\n" + sanitize_gba_text(extra, allowed_chars)
    write_text(inc_path, scripts)


def main() -> None:
    print("=== Aplicando Pokemon: Cidade Arceus (Marco 1) ===")
    allowed_chars = load_charmap_chars()
    player_id = detect_player_local_id()
    features = detect_script_features()
    print(f"[INFO] Player ID detectado: {player_id}")

    patch_flags_and_battle_config()
    patch_vars()
    patch_new_game()
    patch_trainers()
    patch_quarto_2f(allowed_chars, player_id)
    patch_sala_1f(allowed_chars, player_id, features)
    patch_jardim_magikarpas(allowed_chars, player_id)
    patch_escola(allowed_chars, features)

    print("=== Marco 1 aplicado com sucesso! ===")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERRO FATAL] {exc}", file=sys.stderr)
        sys.exit(1)
