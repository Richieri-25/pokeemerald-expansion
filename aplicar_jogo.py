#!/usr/bin/env python3
"""
Pokemon: Cidade Arceus - Blockout Exploravel Completo (14 Locais)
Alvo: pokeemerald-expansion (v1.18.0, branch master)

Gera toda a planta oficial de Cidade Arceus em um canvas continuo (132x98),
fatia nos 14 mapas conectados (tamanhos variaveis por bairro), atualiza nomes
e musicas, adapta a abertura para portugues e ativa o modo exploracao sem
colisao (com trava segura apenas na borda externa do mundo).
"""

from __future__ import annotations

import json
import re
import struct
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Chave mestre: True = anda livre por cima de tudo para explorar o mapa;
# False = volta a respeitar colisao normal quando formos colocar historia/eventos.
MODO_EXPLORACAO_SEM_COLISAO = True

WORLD_W = 132
WORLD_H = 98

# Os 14 locais oficiais da planta de Cidade Arceus, com tamanhos variaveis por bairro
# e encaixe matematico exato (zero sobreposicao, zero buracos).
# Cada tupla: (id_interno, map_folder, map_const, mapsec, nome_popup, x, y, w, h, map_type, music_candidates)
AREAS = [
    ("mata", "Route101", "MAP_ROUTE101", "MAPSEC_ROUTE_101",
     "MATA DE TREVENANT", 0, 14, 28, 34, "MAP_TYPE_ROUTE",
     ["MUS_PETALBURG_WOODS", "MUS_ROUTE101"]),
    ("magikarpas", "LittlerootTown", "MAP_LITTLEROOT_TOWN", "MAPSEC_LITTLEROOT_TOWN",
     "JARDIM MAGIKARPAS", 0, 48, 28, 24, "MAP_TYPE_TOWN",
     ["MUS_VERDANTURF", "MUS_OLDALE", "MUS_LITTLEROOT"]),
    ("corrego", "Route102", "MAP_ROUTE102", "MAPSEC_ROUTE_102",
     "C\u00d3RREGO POLIWHIRL", 0, 72, 28, 26, "MAP_TYPE_ROUTE",
     ["MUS_ROUTE104", "MUS_ROUTE101"]),
    ("lagoa", "Route103", "MAP_ROUTE103", "MAPSEC_ROUTE_103",
     "LAGOA DOS PSYDUCKS", 28, 0, 36, 28, "MAP_TYPE_ROUTE",
     ["MUS_ROUTE119", "MUS_ROUTE104", "MUS_LILYCOVE"]),
    ("eloy", "PetalburgCity", "MAP_PETALBURG_CITY", "MAPSEC_PETALBURG_CITY",
     "JARDIM ELOY CHESPIN", 28, 28, 28, 22, "MAP_TYPE_TOWN",
     ["MUS_PETALBURG", "MUS_OLDALE"]),
    ("kecleon", "OldaleTown", "MAP_OLDALE_TOWN", "MAPSEC_OLDALE_TOWN",
     "VILA S\u00c3O KECLEON", 28, 50, 28, 22, "MAP_TYPE_TOWN",
     ["MUS_OLDALE", "MUS_PETALBURG"]),
    ("magmaria", "LavaridgeTown", "MAP_LAVARIDGE_TOWN", "MAPSEC_LAVARIDGE_TOWN",
     "DISTRITO MAGMARIA", 28, 72, 36, 26, "MAP_TYPE_CITY",
     ["MUS_MT_CHIMNEY", "MUS_LAVARIDGE", "MUS_RUSTBORO"]),
    ("parque", "FortreeCity", "MAP_FORTREE_CITY", "MAPSEC_FORTREE_CITY",
     "PARQUE CENTISKORCH", 64, 0, 40, 28, "MAP_TYPE_TOWN",
     ["MUS_FORTREE", "MUS_VERDANTURF"]),
    ("centro", "RustboroCity", "MAP_RUSTBORO_CITY", "MAPSEC_RUSTBORO_CITY",
     "CENTRO", 56, 28, 40, 44, "MAP_TYPE_CITY",
     ["MUS_RUSTBORO", "MUS_LILYCOVE"]),
    ("voltorb", "MauvilleCity", "MAP_MAUVILLE_CITY", "MAPSEC_MAUVILLE_CITY",
     "DISTRITO VOLTORB", 64, 72, 32, 26, "MAP_TYPE_CITY",
     ["MUS_MAUVILLE", "MUS_RUSTBORO"]),
    ("serra", "FallarborTown", "MAP_FALLARBOR_TOWN", "MAPSEC_FALLARBOR_TOWN",
     "SERRA DO CELEBI", 104, 0, 28, 28, "MAP_TYPE_ROUTE",
     ["MUS_FALLARBOR", "MUS_ROUTE113", "MUS_ROUTE110"]),
    ("malota", "VerdanturfTown", "MAP_VERDANTURF_TOWN", "MAPSEC_VERDANTURF_TOWN",
     "MALOTA DE ALOLA", 96, 28, 36, 22, "MAP_TYPE_TOWN",
     ["MUS_LILYCOVE", "MUS_VERDANTURF"]),
    ("ralts", "DewfordTown", "MAP_DEWFORD_TOWN", "MAPSEC_DEWFORD_TOWN",
     "VILA RALTS", 96, 50, 36, 22, "MAP_TYPE_TOWN",
     ["MUS_DEWFORD", "MUS_SLATEPORT", "MUS_RUSTBORO"]),
    ("machamp", "SlateportCity", "MAP_SLATEPORT_CITY", "MAPSEC_SLATEPORT_CITY",
     "VILA MACHAMP", 96, 72, 36, 26, "MAP_TYPE_CITY",
     ["MUS_SLATEPORT", "MUS_MAUVILLE"]),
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


def load_available_songs() -> set[str]:
    p = ROOT / "include/constants/songs.h"
    if not p.exists():
        return set()
    return set(re.findall(r"#define\s+(MUS_\w+)\b", p.read_text(encoding="utf-8")))


def pick_song(candidates: list[str], available: set[str]) -> str:
    if not available:
        return candidates[0]
    for c in candidates:
        if c in available:
            return c
    return "MUS_RUSTBORO" if "MUS_RUSTBORO" in available else candidates[0]


def parse_metatile_behaviors() -> dict[str, int]:
    p = ROOT / "include/constants/metatile_behaviors.h"
    behaviors: dict[str, int] = {}
    if not p.exists():
        return behaviors
    for m in re.finditer(r"#define\s+(MB_\w+)\s+(0x[0-9A-Fa-f]+|\d+)", p.read_text(encoding="utf-8")):
        behaviors[m.group(1)] = int(m.group(2), 0)
    return behaviors


def load_metatile_attr_behaviors(rel_path: str) -> list[int]:
    p = ROOT / rel_path
    if not p.exists():
        return []
    raw = p.read_bytes()
    if len(raw) == 0:
        return []
    # Auto-detecta formato 16-bit (vanilla) vs 32-bit (expansion estendido)
    if len(raw) % 4 == 0 and len(raw) >= 2048:
        stride = 4
        fmt = "<I"
    else:
        stride = 2
        fmt = "<H"
    count = len(raw) // stride
    return [(struct.unpack_from(fmt, raw, idx * stride)[0] & 0xFF) for idx in range(count)]


def read_bin_grid(rel_path: str, w: int, h: int) -> list[list[int]]:
    raw = (ROOT / rel_path).read_bytes()
    expected = w * h * 2
    if len(raw) < expected:
        raise RuntimeError(f"map.bin menor que o esperado em {rel_path}: {len(raw)} < {expected}")
    vals = struct.unpack(f"<{w * h}H", raw[:expected])
    return [list(vals[y * w : (y + 1) * w]) for y in range(h)]


def extract_palette_and_stamps(layouts_by_id: dict[str, dict]) -> dict[str, object]:
    """
    Le os map.bin originais do proprio repositorio (antes de sobrescreve-los)
    para extrair metatiles 100% autenticos e predios completos de Game Freak.
    """
    mb = parse_metatile_behaviors()
    mb_normal = mb.get("MB_NORMAL", 0x00)
    mb_tall_grass = mb.get("MB_TALL_GRASS", 0x02)
    mb_water_set = {
        mb.get("MB_POND_WATER", 0x10),
        mb.get("MB_OCEAN_WATER", 0x15),
        mb.get("MB_DEEP_WATER", 0x12),
    }
    mb_bridge_set = {
        mb.get("MB_BRIDGE_OVER_OCEAN", 0x70),
        mb.get("MB_BRIDGE_OVER_POND_LOW", 0x71),
        mb.get("MB_BRIDGE_OVER_POND_MED", 0x72),
        mb.get("MB_BRIDGE_OVER_POND_HIGH", 0x73),
    }

    prim_bhv = load_metatile_attr_behaviors("data/tilesets/primary/general/metatile_attributes.bin")
    sec_bhv = load_metatile_attr_behaviors("data/tilesets/secondary/rustboro/metatile_attributes.bin")

    def get_bhv(mt_id: int) -> int:
        if mt_id < 512:
            return prim_bhv[mt_id] if mt_id < len(prim_bhv) else mb_normal
        idx = mt_id - 512
        return sec_bhv[idx] if idx < len(sec_bhv) else mb_normal

    def load_layout_grid(layout_id: str) -> list[list[int]] | None:
        entry = layouts_by_id.get(layout_id)
        if not entry:
            return None
        bp = entry.get("blockdata_filepath")
        if not bp or not (ROOT / bp).exists():
            return None
        return read_bin_grid(bp, int(entry["width"]), int(entry["height"]))

    g_littleroot = load_layout_grid("LAYOUT_LITTLEROOT_TOWN")
    g_route101 = load_layout_grid("LAYOUT_ROUTE101")
    g_petalburg = load_layout_grid("LAYOUT_PETALBURG_CITY")
    g_rustboro = load_layout_grid("LAYOUT_RUSTBORO_CITY")
    g_route112 = load_layout_grid("LAYOUT_ROUTE112") or load_layout_grid("LAYOUT_ROUTE111")
    g_route119 = load_layout_grid("LAYOUT_ROUTE119") or load_layout_grid("LAYOUT_ROUTE120")

    def count_tiles(grid: list[list[int]] | None, pred) -> Counter:
        c: Counter = Counter()
        if not grid:
            return c
        for row in grid:
            for cell in row:
                mt = cell & 0x03FF
                col = (cell >> 10) & 0x3
                if pred(mt, col):
                    c[mt] += 1
        return c

    # 1. Grama comum (primary, normal, passavel)
    c_grass = count_tiles(g_route101 or g_littleroot, lambda mt, col: mt < 512 and col == 0 and get_bhv(mt) == mb_normal)
    t_grass = c_grass.most_common(1)[0][0] if c_grass else 0x001

    # 2. Grama alta (selvagem)
    c_tall = count_tiles(g_route101, lambda mt, col: mt < 512 and get_bhv(mt) == mb_tall_grass)
    t_tall_grass = c_tall.most_common(1)[0][0] if c_tall else 0x00D

    # 3. Agua (lagoa / corrego)
    c_water = count_tiles(g_petalburg, lambda mt, col: mt < 512 and get_bhv(mt) in mb_water_set)
    if not c_water:
        c_water = count_tiles(g_route119, lambda mt, col: mt < 512 and get_bhv(mt) in mb_water_set)
    t_water = c_water.most_common(1)[0][0] if c_water else 0x170

    # 4. Arvore 2x2 da floresta (canto 0,0 de LittlerootTown)
    if g_littleroot and len(g_littleroot) >= 2 and len(g_littleroot[0]) >= 2:
        t_tree_2x2 = [
            [g_littleroot[0][0] & 0x03FF, g_littleroot[0][1] & 0x03FF],
            [g_littleroot[1][0] & 0x03FF, g_littleroot[1][1] & 0x03FF],
        ]
    else:
        t_tree_2x2 = [[0x012, 0x013], [0x01A, 0x01B]]
    tree_ids = {t_tree_2x2[0][0], t_tree_2x2[0][1], t_tree_2x2[1][0], t_tree_2x2[1][1]}

    # 5. Trilha de terra / parque (2o tile primary normal mais comum em Littleroot)
    c_path = count_tiles(
        g_littleroot,
        lambda mt, col: mt < 512 and col == 0 and get_bhv(mt) == mb_normal and mt != t_grass,
    )
    t_path = c_path.most_common(1)[0][0] if c_path else t_grass

    # 6. Asfalto urbano e calcada (tiles secondary passaveis de RustboroCity)
    c_road = count_tiles(g_rustboro, lambda mt, col: mt >= 512 and col == 0 and get_bhv(mt) == mb_normal)
    road_common = c_road.most_common(4)
    t_road = road_common[0][0] if road_common else t_path
    t_sidewalk = road_common[1][0] if len(road_common) > 1 else t_road
    t_plaza = road_common[2][0] if len(road_common) > 2 else t_sidewalk

    # 7. Rocha / montanha (primary bloqueado que nao e arvore nem agua)
    c_rock = count_tiles(
        g_route112 or g_rustboro,
        lambda mt, col: mt < 512 and col != 0 and mt not in tree_ids and get_bhv(mt) not in mb_water_set and mt != 0,
    )
    t_rock = c_rock.most_common(1)[0][0] if c_rock else t_tree_2x2[0][0]

    # 8. Ponte de madeira
    c_bridge = count_tiles(g_route119, lambda mt, col: mt < 512 and get_bhv(mt) in mb_bridge_set)
    t_bridge = c_bridge.most_common(1)[0][0] if c_bridge else t_path

    # 9. Extracao automatica de predios completos de RustboroCity/map.bin pelos warps!
    stamps: dict[str, list[list[int]]] = {}
    rustboro_map_path = ROOT / "data/maps/RustboroCity/map.json"
    bg_tiles = {t_grass, t_path, t_road, t_sidewalk, t_plaza, t_tall_grass}

    def cut_building(grid: list[list[int]], dx: int, dy: int, max_w: int = 8, max_h: int = 6) -> list[list[int]] | None:
        gh, gw = len(grid), len(grid[0])
        if not (0 <= dx < gw and 0 <= dy < gh):
            return None

        def is_bldg(x: int, y: int) -> bool:
            if not (0 <= x < gw and 0 <= y < gh):
                return False
            mt = grid[y][x] & 0x03FF
            return mt not in bg_tiles and mt not in tree_ids and get_bhv(mt) not in mb_water_set

        # Expande esquerda/direita na linha da porta ou logo acima
        lx = dx
        while lx > 0 and (dx - (lx - 1)) < max_w and (is_bldg(lx - 1, dy) or is_bldg(lx - 1, dy - 1)):
            lx -= 1
        rx = dx
        while rx + 1 < gw and ((rx + 1) - lx + 1) <= max_w and (is_bldg(rx + 1, dy) or is_bldg(rx + 1, dy - 1)):
            rx += 1

        # Expande para cima enquanto houver telhado/fachada na largura do predio
        ty = dy
        while ty > 0 and (dy - (ty - 1) + 1) <= max_h:
            if any(is_bldg(x, ty - 1) for x in range(lx, rx + 1)):
                ty -= 1
            else:
                break

        bw = rx - lx + 1
        bh = dy - ty + 1
        if bw < 3 or bh < 3:
            return None
        return [[grid[y][x] & 0x03FF for x in range(lx, rx + 1)] for y in range(ty, dy + 1)]

    if g_rustboro and rustboro_map_path.exists():
        rmap = json.loads(rustboro_map_path.read_text(encoding="utf-8"))
        warp_targets = {
            "pokecenter": ("POKEMON_CENTER", 5, 5),
            "pokemart": ("MART", 4, 4),
            "school": ("SCHOOL", 6, 5),
            "tower": ("DEVON_CORP", 8, 6),
            "flat": ("FLAT1_1F", 6, 5),
            "house": ("HOUSE1", 5, 4),
            "house2": ("HOUSE2", 5, 4),
            "gym": ("GYM", 7, 5),
        }
        for w_ev in rmap.get("warp_events", []):
            dest = str(w_ev.get("dest_map", ""))
            wx, wy = int(w_ev["x"]), int(w_ev["y"])
            for key, (needle, mw, mh) in warp_targets.items():
                if key not in stamps and needle in dest:
                    st = cut_building(g_rustboro, wx, wy, max_w=mw, max_h=mh)
                    if st:
                        stamps[key] = st

    # Fallback para casa/predio caso algum warp nao tenha sido encontrado
    fallback_house = [[t_sidewalk] * 4 for _ in range(3)]
    for k in ["pokecenter", "pokemart", "school", "tower", "flat", "house", "house2", "gym"]:
        if k not in stamps:
            stamps[k] = stamps.get("house") or stamps.get("flat") or fallback_house

    print(
        f"[INFO] Tiles extraidos: grass=0x{t_grass:03X}, tall=0x{t_tall_grass:03X}, "
        f"water=0x{t_water:03X}, path=0x{t_path:03X}, road=0x{t_road:03X}, "
        f"sidewalk=0x{t_sidewalk:03X}, rock=0x{t_rock:03X}, bridge=0x{t_bridge:03X}"
    )
    print("[INFO] Predios extraidos: " + ", ".join(f"{k}({len(v[0])}x{len(v)})" for k, v in stamps.items()))

    return {
        "grass": t_grass,
        "tall_grass": t_tall_grass,
        "water": t_water,
        "tree": t_tree_2x2,
        "path": t_path,
        "road": t_road,
        "sidewalk": t_sidewalk,
        "plaza": t_plaza,
        "rock": t_rock,
        "bridge": t_bridge,
        "stamps": stamps,
    }


def build_world_canvas(pal: dict[str, object]) -> tuple[list[list[int]], list[list[bool]]]:
    """
    Pinta toda a Cidade Arceus (132x98) em um canvas continuo seguindo a planta
    oficial: bairros, avenidas continuas, Centro, area industrial, Estacao,
    Lagoa dos Psyducks, Parque Centiskorch, Mata de Trevenant, Corrego Poliwhirl
    e Serra do Celebi.
    Retorna (tile_grid, solid_grid).
    """
    t_grass: int = pal["grass"]
    t_tall: int = pal["tall_grass"]
    t_water: int = pal["water"]
    t_tree: list[list[int]] = pal["tree"]
    t_path: int = pal["path"]
    t_road: int = pal["road"]
    t_side: int = pal["sidewalk"]
    t_plaza: int = pal["plaza"]
    t_rock: int = pal["rock"]
    t_bridge: int = pal["bridge"]
    stamps: dict[str, list[list[int]]] = pal["stamps"]

    grid = [[t_grass for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    solid = [[False for _ in range(WORLD_W)] for _ in range(WORLD_H)]

    def set_tile(x: int, y: int, mt: int, is_solid: bool = False) -> None:
        if 0 <= x < WORLD_W and 0 <= y < WORLD_H:
            grid[y][x] = mt
            solid[y][x] = is_solid

    def fill_rect(x0: int, y0: int, x1: int, y1: int, mt: int, is_solid: bool = False) -> None:
        for y in range(max(0, y0), min(WORLD_H, y1)):
            for x in range(max(0, x0), min(WORLD_W, x1)):
                grid[y][x] = mt
                solid[y][x] = is_solid

    def fill_trees(x0: int, y0: int, x1: int, y1: int) -> None:
        for y in range(max(0, y0), min(WORLD_H, y1)):
            for x in range(max(0, x0), min(WORLD_W, x1)):
                grid[y][x] = t_tree[y % 2][x % 2]
                solid[y][x] = True

    def place_stamp(name: str, x0: int, y0: int) -> None:
        st = stamps[name]
        for dy, row in enumerate(st):
            for dx, mt in enumerate(row):
                set_tile(x0 + dx, y0 + dy, mt, is_solid=True)

    def draw_road_h(x0: int, x1: int, y: int, width: int = 3) -> None:
        fill_rect(x0, y - 1, x1, y + width + 1, t_side, False)
        fill_rect(x0, y, x1, y + width, t_road, False)

    def draw_road_v(x: int, y0: int, y1: int, width: int = 3) -> None:
        fill_rect(x - 1, y0, x + width + 1, y1, t_side, False)
        fill_rect(x, y0, x + width, y1, t_road, False)

    # =========================================================================
    # 1. BASE NATURAL (Norte e Oeste)
    # =========================================================================
    # Mata de Trevenant (0..28, 14..48) - floresta densa com trilhas e clareiras
    fill_trees(0, 14, 28, 48)
    fill_rect(10, 16, 15, 48, t_path, False)
    fill_rect(14, 20, 28, 25, t_path, False)
    fill_rect(14, 34, 28, 39, t_path, False)
    fill_rect(4, 22, 10, 31, t_tall, False)
    fill_rect(16, 26, 24, 33, t_tall, False)
    fill_rect(4, 36, 10, 44, t_tall, False)

    # Lagoa dos Psyducks (28..64, 0..28) - grande lago azul + pier + margem verde
    fill_trees(28, 0, 64, 4)
    fill_rect(31, 4, 56, 20, t_water, True)
    fill_rect(34, 3, 52, 22, t_water, True)
    # Pier de madeira avancando na lagoa
    fill_rect(48, 13, 57, 16, t_bridge, False)
    # Margem sul com grama alta e trilha
    fill_rect(28, 22, 64, 25, t_path, False)
    fill_rect(31, 20, 39, 22, t_tall, False)
    fill_rect(57, 8, 63, 18, t_tall, False)

    # Parque Centiskorch (64..104, 0..28) - parque verde + trilhas + arena + lago leste
    fill_trees(64, 0, 104, 3)
    fill_rect(64, 3, 104, 28, t_grass, False)
    # Trilha panoramica do parque
    fill_rect(64, 22, 104, 25, t_path, False)
    fill_rect(74, 9, 77, 28, t_path, False)
    fill_rect(88, 9, 91, 25, t_path, False)
    fill_rect(74, 9, 92, 12, t_path, False)
    # Areas de grama alta no parque
    fill_rect(66, 6, 73, 18, t_tall, False)
    fill_rect(78, 14, 87, 20, t_tall, False)
    # Riacho/cachoeira no lado leste do parque
    fill_rect(97, 3, 101, 28, t_water, True)
    fill_rect(96, 22, 102, 25, t_bridge, False)
    # Estruturas do Parque (Pavilhao + Arena do Parque Centiskorch)
    place_stamp("house2", 69, 4)
    place_stamp("gym", 83, 3)

    # Serra do Celebi (104..132, 0..28) - montanha, arvores, trilha em zigue-zague e santuario
    fill_trees(104, 0, 132, 28)
    fill_rect(106, 2, 130, 12, t_rock, True)
    # Trilha em zigue-zague subindo a serra
    fill_rect(104, 22, 122, 25, t_path, False)
    fill_rect(118, 15, 122, 25, t_path, False)
    fill_rect(110, 15, 122, 18, t_path, False)
    fill_rect(110, 9, 114, 18, t_path, False)
    fill_rect(110, 9, 124, 12, t_path, False)
    # Clareiras selvagens da serra
    fill_rect(106, 18, 117, 22, t_tall, False)
    fill_rect(122, 13, 129, 21, t_tall, False)
    # Portal / Santuario no topo da Serra do Celebi
    place_stamp("gym", 116, 3)

    # Corrego Poliwhirl (0..28, 72..98) - corrego sinuoso + arvores + pontes + grama alta
    fill_trees(0, 72, 28, 98)
    fill_rect(4, 72, 27, 94, t_grass, False)
    # Curso de agua do corrego
    fill_rect(6, 72, 11, 82, t_water, True)
    fill_rect(8, 80, 15, 88, t_water, True)
    fill_rect(11, 86, 17, 98, t_water, True)
    # Trilhas e ponte cruzando o corrego
    fill_rect(12, 72, 16, 78, t_path, False)
    fill_rect(5, 77, 28, 80, t_path, False)
    fill_rect(6, 77, 12, 80, t_bridge, False)
    fill_rect(17, 81, 25, 92, t_tall, False)
    fill_rect(2, 84, 8, 92, t_tall, False)

    # =========================================================================
    # 2. MALHA VIARIA CONTINUA (Avenidas ligando toda Cidade Arceus)
    # =========================================================================
    # Avenida Oeste-Leste Norte (y=29..31): Eloy Chespin -> Centro -> Malota
    draw_road_h(28, 128, 29, width=3)
    # Avenida Oeste-Leste Central (y=58..60): Magikarpas (Rua Timburr) -> Sao Kecleon -> Centro -> Vila Ralts
    draw_road_h(4, 128, 58, width=3)
    # Avenida Oeste-Leste Sul (y=74..76): Magmaria -> Voltorb -> Vila Machamp
    draw_road_h(28, 128, 74, width=3)
    # Avenida Perimetral Sul (y=91..93): Magmaria -> Voltorb -> Machamp
    draw_road_h(28, 128, 91, width=3)

    # Avenida Norte-Sul Oeste (x=29..31): Lagoa -> Eloy Chespin -> Sao Kecleon -> Magmaria
    draw_road_v(29, 22, 94, width=3)
    # Avenida Norte-Sul Central (x=74..76): Parque -> Centro -> Voltorb (eixo principal!)
    draw_road_v(74, 22, 94, width=3)
    # Avenida Norte-Sul Leste-Centro (x=97..99): Parque -> Malota -> Vila Ralts -> Machamp
    draw_road_v(97, 22, 94, width=3)
    # Rua Timburr vertical em Magikarpas (x=12..14): Mata -> Magikarpas -> Corrego
    draw_road_v(12, 46, 74, width=3)
    # Avenida Leste de Vila Ralts/Machamp (x=123..125)
    draw_road_v(123, 29, 94, width=3)

    # =========================================================================
    # 3. BAIRROS RESIDENCIAIS E CENTRO
    # =========================================================================
    # Jardim Magikarpas (0..28, 48..72) - bairro inicial (Rua Timburr)
    fill_trees(0, 48, 3, 72)
    place_stamp("house", 5, 51)     # Casa do Protagonista!
    place_stamp("house2", 18, 51)
    place_stamp("house", 5, 64)
    place_stamp("house2", 18, 64)
    # Pequena faixa verde na entrada leste de Magikarpas
    fill_rect(23, 50, 27, 56, t_tall, False)

    # Jardim Eloy Chespin (28..56, 28..50) - bairro residencial arborizado
    place_stamp("house", 35, 34)
    place_stamp("house2", 43, 34)
    place_stamp("house2", 35, 42)
    place_stamp("house", 43, 42)
    fill_rect(50, 35, 54, 46, t_tall, False)

    # Vila Sao Kecleon (28..56, 50..72) - bairro de ligacao + ESCOLA!
    place_stamp("school", 35, 51)   # Escola de Cidade Arceus!
    place_stamp("house", 44, 51)
    place_stamp("house2", 35, 64)
    place_stamp("house", 44, 64)

    # CENTRO (56..96, 28..72) - Nucleo urbano, predios altos, PokeCenter no miolo
    fill_rect(58, 33, 94, 70, t_plaza, False)
    # Re-desenha avenidas principais cortando a praca do Centro
    draw_road_h(56, 96, 58, width=3)
    draw_road_v(74, 28, 72, width=3)
    draw_road_h(56, 96, 29, width=3)
    # Praca central do Pokemon Center (bem no coracao do mapa!)
    fill_rect(67, 46, 84, 56, t_side, False)
    place_stamp("pokecenter", 73, 48)
    place_stamp("pokemart", 64, 48)
    # Torres e edificios corporativos no Centro
    place_stamp("tower", 60, 35)
    place_stamp("tower", 81, 35)
    place_stamp("flat", 60, 63)
    place_stamp("flat", 82, 63)
    place_stamp("gym", 85, 48)      # Estadio / Arena do Centro!

    # Malota de Alola (96..132, 28..50) - bairro residencial com piscinas/jardins
    place_stamp("house2", 103, 34)
    place_stamp("house", 112, 34)
    place_stamp("house", 103, 42)
    place_stamp("house2", 112, 42)
    # Piscinas / espelhos d'agua caracteristicos de Malota de Alola
    fill_rect(104, 39, 108, 41, t_water, True)
    fill_rect(114, 39, 118, 41, t_water, True)

    # Vila Ralts (96..132, 50..72) - bairro residencial + ESTACAO FERROVIARIA no leste!
    place_stamp("house", 102, 51)
    place_stamp("house2", 109, 51)
    place_stamp("house2", 102, 64)
    place_stamp("house", 109, 64)
    # Estacao Ferroviaria (lado leste de Vila Ralts) + trilhos seguindo norte/sul
    fill_rect(126, 50, 129, 72, t_path, False)  # Leito da linha ferrea
    place_stamp("tower", 116, 51)               # Predio da Estacao!

    # =========================================================================
    # 4. FAIXA INDUSTRIAL SUL (Magmaria, Voltorb, Vila Machamp)
    # =========================================================================
    # Distrito Magmaria (28..64, 72..98) - siderurgicas / galpoes pesados
    fill_rect(33, 78, 62, 90, t_plaza, False)
    place_stamp("tower", 35, 80)
    place_stamp("tower", 45, 80)
    place_stamp("flat", 55, 80)

    # Distrito Voltorb (64..96, 72..98) - usina eletrica e sede da empresa
    fill_rect(66, 78, 94, 90, t_plaza, False)
    draw_road_v(74, 72, 96, width=3)
    place_stamp("tower", 66, 80)
    place_stamp("tower", 80, 80)
    place_stamp("gym", 88, 80)

    # Vila Machamp (96..132, 72..98) - logistica, galpoes e centro esportivo
    fill_rect(101, 78, 122, 90, t_plaza, False)
    place_stamp("flat", 102, 80)
    place_stamp("gym", 110, 80)
    place_stamp("flat", 117, 80)
    # Riacho passando sob ponte na beira da Vila Machamp
    fill_rect(126, 72, 130, 98, t_water, True)
    fill_rect(125, 74, 131, 77, t_bridge, False)
    fill_rect(125, 91, 131, 94, t_bridge, False)

    return grid, solid


def compute_world_membership() -> list[list[str | None]]:
    owner: list[list[str | None]] = [[None for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    for area in AREAS:
        aid, _, _, _, _, ax, ay, aw, ah, _, _ = area
        for y in range(ay, ay + ah):
            for x in range(ax, ax + aw):
                if owner[y][x] is not None:
                    raise RuntimeError(f"Sobreposicao detectada em ({x},{y}): {owner[y][x]} vs {aid}")
                owner[y][x] = aid
    return owner


def compute_connections() -> dict[str, list[dict]]:
    conns: dict[str, list[dict]] = {a[0]: [] for a in AREAS}
    for i, a in enumerate(AREAS):
        aid, _, amap, _, _, ax, ay, aw, ah, _, _ = a
        for j, b in enumerate(AREAS):
            if i == j:
                continue
            bid, _, bmap, _, _, bx, by, bw, bh, _, _ = b
            # B a leste de A
            if bx == ax + aw and max(ay, by) < min(ay + ah, by + bh):
                conns[aid].append({"map": bmap, "offset": by - ay, "direction": "right"})
            # B a oeste de A
            elif ax == bx + bw and max(ay, by) < min(ay + ah, by + bh):
                conns[aid].append({"map": bmap, "offset": by - ay, "direction": "left"})
            # B ao sul de A
            elif by == ay + ah and max(ax, bx) < min(ax + aw, bx + bw):
                conns[aid].append({"map": bmap, "offset": bx - ax, "direction": "down"})
            # B ao norte de A
            elif ay == by + bh and max(ax, bx) < min(ax + aw, bx + bw):
                conns[aid].append({"map": bmap, "offset": bx - ax, "direction": "up"})
    return conns


def patch_flags() -> None:
    flags_text = read_text("include/constants/flags.h")
    if "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE" in flags_text:
        print("[SKIP] Flags Cidade Arceus ja presentes em include/constants/flags.h")
        return

    unused = re.findall(
        r"^(#define\s+(FLAG_UNUSED_0x[0-9A-Fa-f]+)\s+(0x[0-9A-Fa-f]+).*)$",
        flags_text,
        re.MULTILINE,
    )
    if len(unused) < 2:
        raise RuntimeError("Nao encontrei 2 flags FLAG_UNUSED_0x... livres em include/constants/flags.h")

    (_, _, hex1), (line2, _, hex2) = unused[0], unused[1]
    addition = (
        f"{line2}\n"
        f"\n// Pokemon: Cidade Arceus (Exploracao Mapa Completo)\n"
        f"#define FLAG_CIDADE_ARCEUS_NO_WHITEOUT {hex1}\n"
        f"#define FLAG_CIDADE_ARCEUS_ALWAYS_HIDE {hex2}"
    )
    flags_text = flags_text.replace(line2, addition, 1)
    write_text("include/constants/flags.h", flags_text)


def patch_noclip_collision() -> None:
    """
    Aplica wrapper limpo em GetCollisionAtCoords (src/event_object_movement.c)
    permitindo andar sobre qualquer tile durante o modo exploracao, mantendo
    trava de seguranca apenas na borda externa do mundo (elevation == 15).
    """
    if not MODO_EXPLORACAO_SEM_COLISAO:
        print("[INFO] MODO_EXPLORACAO_SEM_COLISAO=False; colisao normal mantida.")
        return

    rel = "src/event_object_movement.c"
    text = read_text(rel)
    if "GetCollisionAtCoords_Orig" in text:
        print(f"[SKIP] Modo exploracao sem colisao ja aplicado em {rel}")
        return

    m = re.search(
        r"^(?P<ret>(?:enum\s+\w+|u8|u16|u32|s32|int)\s+)GetCollisionAtCoords\s*\((?P<params>[^)]*)\)\s*\{",
        text,
        re.MULTILINE,
    )
    if not m:
        raise RuntimeError("Nao encontrei definicao de GetCollisionAtCoords em src/event_object_movement.c")

    # Encontra a chave de fechamento balanceada da funcao
    brace_start = m.end() - 1
    depth = 0
    end_idx = -1
    i = brace_start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            cl = text.find("*/", i + 2)
            i = n if cl == -1 else cl + 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end_idx = i + 1
                break
        i += 1

    if end_idx == -1:
        raise RuntimeError("Nao foi possivel localizar o fim de GetCollisionAtCoords")

    ret_type = m.group("ret").strip()
    params_raw = m.group("params").strip()
    # Extrai nomes dos parametros (ultimo identificador de cada parametro)
    param_names: list[str] = []
    for part in params_raw.split(","):
        tokens = re.findall(r"[A-Za-z_]\w*", part)
        if tokens:
            param_names.append(tokens[-1])

    if len(param_names) < 4:
        raise RuntimeError(f"Assinatura inesperada de GetCollisionAtCoords: ({params_raw})")

    p_obj, p_x, p_y = param_names[0], param_names[1], param_names[2]
    args_call = ", ".join(param_names)

    orig_fn = text[m.start() : end_idx]
    renamed_fn = orig_fn.replace("GetCollisionAtCoords(", "GetCollisionAtCoords_Orig(", 1)
    if not renamed_fn.lstrip().startswith("static "):
        renamed_fn = "static " + renamed_fn

    wrapper = (
        f"\n\n{ret_type} GetCollisionAtCoords({params_raw})\n"
        "{\n"
        f"    {ret_type} col = GetCollisionAtCoords_Orig({args_call});\n"
        f"    if ({p_obj}->isPlayer && col != COLLISION_OUTSIDE_RANGE && MapGridGetElevationAt({p_x}, {p_y}) != 15)\n"
        "        return COLLISION_NONE;\n"
        "    return col;\n"
        "}\n"
    )

    text = text[: m.start()] + renamed_fn + wrapper + text[end_idx:]
    if '#include "fieldmap.h"' not in text and '#include "global.h"' in text:
        text = text.replace('#include "global.h"', '#include "global.h"\n#include "fieldmap.h"', 1)
    write_text(rel, text)


def patch_new_game() -> None:
    text = read_text("src/new_game.c")
    if "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE" in text:
        print("[SKIP] src/new_game.c ja atualizado")
        return

    if '#include "event_data.h"' not in text:
        text = text.replace('#include "global.h"', '#include "global.h"\n#include "event_data.h"', 1)
    if '#include "constants/flags.h"' not in text:
        text = text.replace('#include "global.h"', '#include "global.h"\n#include "constants/flags.h"', 1)

    has_bike = False
    item_h = ROOT / "include/item.h"
    items_const = ROOT / "include/constants/items.h"
    if item_h.exists() and items_const.exists():
        if "AddBagItem" in item_h.read_text(encoding="utf-8") and "ITEM_MACH_BIKE" in items_const.read_text(encoding="utf-8"):
            has_bike = True
            if '#include "item.h"' not in text:
                text = text.replace('#include "global.h"', '#include "global.h"\n#include "item.h"', 1)
            if '#include "constants/items.h"' not in text:
                text = text.replace('#include "global.h"', '#include "global.h"\n#include "constants/items.h"', 1)

    # Nasce direto na Rua Timburr (Jardim Magikarpas, coordenada local x=13, y=11 -> global x=13, y=59)
    old_warp = "SetWarpDestination(MAP_GROUP(MAP_INSIDE_OF_TRUCK), MAP_NUM(MAP_INSIDE_OF_TRUCK), WARP_ID_NONE, -1, -1);"
    new_warp = "SetWarpDestination(MAP_GROUP(MAP_LITTLEROOT_TOWN), MAP_NUM(MAP_LITTLEROOT_TOWN), WARP_ID_NONE, 13, 11);"
    if old_warp not in text:
        raise RuntimeError("Nao encontrei SetWarpDestination de MAP_INSIDE_OF_TRUCK em src/new_game.c")
    text = text.replace(old_warp, new_warp, 1)

    bike_line = "        AddBagItem(ITEM_MACH_BIKE, 1);\n" if has_bike else ""
    old_reset = "RunScriptImmediately(EventScript_ResetAllMapFlags);"
    new_reset = (
        "RunScriptImmediately(EventScript_ResetAllMapFlags);\n"
        "    if (!IS_FRLG)\n"
        "    {\n"
        "        FlagSet(FLAG_CIDADE_ARCEUS_ALWAYS_HIDE);\n"
        "        FlagSet(FLAG_SYS_B_DASH);\n"
        f"{bike_line}"
        "    }"
    )
    if old_reset not in text:
        raise RuntimeError("Nao encontrei EventScript_ResetAllMapFlags em src/new_game.c")
    text = text.replace(old_reset, new_reset, 1)
    write_text("src/new_game.c", text)


def patch_birch_intro_text(allowed_chars: set[str]) -> None:
    """Troca os textos da abertura do Prof. Birch para Cidade Arceus em portugues."""
    rel = "data/text/birch_speech.inc"
    if not (ROOT / rel).exists():
        print(f"[SKIP] {rel} nao encontrado")
        return

    text = read_text(rel)
    replacements = {
        "gText_Birch_Welcome": (
            'Oi! Bem-vindo ao mundo de\\n'
            'Pok\u00e9mon: CIDADE ARCEUS!\\p'
            'Este \u00e9 o mapa completo de explora\u00e7\u00e3o\\n'
            'livre da cidade (14 locais).\\p'
        ),
        "gText_Birch_Pokemon": (
            'Aqui, humanos e Pok\u00e9mon vivem e\\n'
            'trabalham lado a lado nos bairros.\\p'
        ),
        "gText_Birch_MainSpeech": (
            'Explore livremente o Jardim Magikarpas,\\n'
            'o Centro, os distritos industriais\\l'
            'e toda a regi\u00e3o natural ao norte!\\p'
            'Segure B para correr ou abra a Mochila\\n'
            'para usar a Bicicleta.\\p'
        ),
        "gText_Birch_AndYouAre": "Antes de sair, quem \u00e9 voc\u00ea?$",
        "gText_Birch_BoyOrGirl": "Voc\u00ea \u00e9 garoto ou garota?$",
        "gText_Birch_WhatsYourName": "Qual \u00e9 o seu nome?$",
        "gText_Birch_SoItsPlayer": "Ent\u00e3o \u00e9 {PLAYER}?$",
        "gText_Birch_YourePlayer": (
            'Certo, {PLAYER}!\\n'
            'Modo explora\u00e7\u00e3o livre ativado.\\p'
        ),
        "gText_Birch_AreYouReady": (
            'A Cidade Arceus inteira est\u00e1 aberta.\\n'
            'Boa caminhada!\\p'
        ),
    }

    changed = False
    for label, new_str in replacements.items():
        clean_str = sanitize_gba_text(new_str, allowed_chars)
        if not clean_str.endswith("$"):
            clean_str += "$"
        # Mantem compatibilidade com formato .string "..." em multiplas linhas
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
    """Atualiza os nomes dos 14 MAPSEC para exibir os nomes reais no popup do mapa."""
    name_by_sec = {a[3]: sanitize_gba_text(a[4], allowed_chars) for a in AREAS}

    json_rel = "src/data/region_map/region_map_sections.json"
    if (ROOT / json_rel).exists():
        data = json.loads(read_text(json_rel))
        sections = data.get("map_sections", [])
        updated = 0
        for sec in sections:
            ms_id = sec.get("id") or sec.get("map_section")
            if ms_id in name_by_sec and "name" in sec:
                sec["name"] = name_by_sec[ms_id]
                updated += 1
        if updated > 0:
            write_text(json_rel, json.dumps(data, indent=2) + "\n")
            print(f"[INFO] {updated} nomes de bairros atualizados em {json_rel}")
            return

    hdr_rel = "src/data/region_map/region_map_entries.h"
    if (ROOT / hdr_rel).exists():
        text = read_text(hdr_rel)
        updated = 0
        for ms_id, new_name in name_by_sec.items():
            # Atualiza sMapName_... ou .name = _("...") associado ao MAPSEC
            pat_inline = re.compile(
                rf"(\[{re.escape(ms_id)}\]\s*=\s*\{{[\s\S]*?\.name\s*=\s*_\(\")([^\"]*)(\"\))",
                re.MULTILINE,
            )
            if pat_inline.search(text):
                text = pat_inline.sub(lambda m, s=new_name: f"{m.group(1)}{s}{m.group(3)}", text, count=1)
                updated += 1
            else:
                pat_var = re.compile(
                    rf"\[{re.escape(ms_id)}\]\s*=\s*\{{[\s\S]*?\.name\s*=\s*(\w+)",
                    re.MULTILINE,
                )
                mv = pat_var.search(text)
                if mv:
                    var_name = mv.group(1)
                    pat_def = re.compile(
                        rf"(static\s+const\s+u8\s+{re.escape(var_name)}\[\]\s*=\s*_\(\")([^\"]*)(\"\);)"
                    )
                    if pat_def.search(text):
                        text = pat_def.sub(lambda m, s=new_name: f"{m.group(1)}{s}{m.group(3)}", text, count=1)
                        updated += 1
        if updated > 0:
            write_text(hdr_rel, text)
            print(f"[INFO] {updated} nomes de bairros atualizados em {hdr_rel}")


def replace_map_scripts_table(scripts_text: str, map_scripts_label: str) -> str:
    pattern = re.compile(
        rf"^{re.escape(map_scripts_label)}::[\s\S]*?^\s*\.byte\s+0\s*$",
        re.MULTILINE,
    )
    if not pattern.search(scripts_text):
        raise RuntimeError(f"Tabela '{map_scripts_label}::' nao encontrada no scripts.inc")
    return pattern.sub(f"{map_scripts_label}::\n\t.byte 0", scripts_text, count=1)


def apply_14_maps(
    world_grid: list[list[int]],
    world_solid: list[list[bool]],
    owner: list[list[str | None]],
    pal: dict[str, object],
    layouts_data: dict,
    layouts_by_id: dict[str, dict],
) -> None:
    songs = load_available_songs()
    conns = compute_connections()
    t_tree: list[list[int]] = pal["tree"]

    # Border padrao: 2x2 arvores com elevation=15 e collision=1 (impede sair do mundo)
    border_words = [
        (t_tree[0][0] & 0x03FF) | 0x0400 | 0xF000,
        (t_tree[0][1] & 0x03FF) | 0x0400 | 0xF000,
        (t_tree[1][0] & 0x03FF) | 0x0400 | 0xF000,
        (t_tree[1][1] & 0x03FF) | 0x0400 | 0xF000,
    ]

    for area in AREAS:
        aid, folder, map_const, mapsec, popup_name, ax, ay, aw, ah, map_type, song_cands = area
        map_json_rel = f"data/maps/{folder}/map.json"
        scripts_rel = f"data/maps/{folder}/scripts.inc"

        mdata = json.loads(read_text(map_json_rel))
        layout_id = mdata["layout"]
        if layout_id not in layouts_by_id:
            raise RuntimeError(f"Layout {layout_id} nao encontrado em data/layouts/layouts.json")

        lentry = layouts_by_id[layout_id]
        lentry["width"] = aw
        lentry["height"] = ah
        lentry["primary_tileset"] = "gTileset_General"
        lentry["secondary_tileset"] = "gTileset_Rustboro"

        # Gera map.bin fatiado do canvas global
        words: list[int] = []
        for ly in range(ah):
            gy = ay + ly
            for lx in range(aw):
                gx = ax + lx
                mt = world_grid[gy][gx] & 0x03FF
                # Verifica se este tile esta na borda EXTERNA do mundo (sem vizinho)
                is_outer_rim = False
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = gx + dx, gy + dy
                    if nx < 0 or ny < 0 or nx >= WORLD_W or ny >= WORLD_H or owner[ny][nx] is None:
                        is_outer_rim = True
                        break

                if is_outer_rim:
                    # Parede externa do mundo: trava segura mesmo no modo sem colisao
                    word = (t_tree[gy % 2][gx % 2] & 0x03FF) | 0x0400 | 0xF000
                else:
                    col_bit = 0x0000 if MODO_EXPLORACAO_SEM_COLISAO else (0x0400 if world_solid[gy][gx] else 0x0000)
                    word = mt | col_bit | 0x3000
                words.append(word)

        block_path = ROOT / lentry["blockdata_filepath"]
        block_path.write_bytes(struct.pack(f"<{len(words)}H", *words))

        # Atualiza border.bin respeitando border_width * border_height se existir
        bw = int(lentry.get("border_width", 2))
        bh = int(lentry.get("border_height", 2))
        b_words = [border_words[(y % 2) * 2 + (x % 2)] for y in range(bh) for x in range(bw)]
        border_path = ROOT / lentry["border_filepath"]
        border_path.write_bytes(struct.pack(f"<{len(b_words)}H", *b_words))

        # Atualiza map.json preservando local_ids (escondidos) e definindo novas conexoes
        mdata["music"] = pick_song(song_cands, songs)
        mdata["region_map_section"] = mapsec
        mdata["show_map_name"] = True
        mdata["map_type"] = map_type
        mdata["allow_cycling"] = True
        mdata["allow_running"] = True
        mdata["connections"] = conns[aid]

        hidden_objs = []
        for obj in mdata.get("object_events", []):
            oc = dict(obj)
            oc["flag"] = "FLAG_CIDADE_ARCEUS_ALWAYS_HIDE"
            oc["x"] = 0
            oc["y"] = 0
            hidden_objs.append(oc)
        mdata["object_events"] = hidden_objs
        mdata["warp_events"] = []
        mdata["coord_events"] = []
        mdata["bg_events"] = []
        write_text(map_json_rel, json.dumps(mdata, indent=2) + "\n")

        # Neutraliza tabela MapScripts para nenhum evento antigo de Hoenn disparar
        scripts_text = read_text(scripts_rel)
        scripts_text = replace_map_scripts_table(scripts_text, f"{folder}_MapScripts")
        write_text(scripts_rel, scripts_text)

    write_text("data/layouts/layouts.json", json.dumps(layouts_data, indent=2) + "\n")


def main() -> None:
    print("=== Aplicando Pokemon: Cidade Arceus (Mapa Completo - 14 Locais) ===")
    allowed_chars = load_charmap_chars()
    owner = compute_world_membership()

    layouts_data = json.loads(read_text("data/layouts/layouts.json"))
    layouts_by_id = {entry["id"]: entry for entry in layouts_data.get("layouts", [])}

    # Extrai tiles e predios dos map.bin originais ANTES de reescrever os 14 mapas
    pal = extract_palette_and_stamps(layouts_by_id)
    world_grid, world_solid = build_world_canvas(pal)

    patch_flags()
    patch_noclip_collision()
    patch_new_game()
    patch_birch_intro_text(allowed_chars)
    patch_mapsec_names(allowed_chars)
    apply_14_maps(world_grid, world_solid, owner, pal, layouts_data, layouts_by_id)

    print("=== Mapa completo de Cidade Arceus aplicado com sucesso! ===")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERRO FATAL] {exc}", file=sys.stderr)
        sys.exit(1)
