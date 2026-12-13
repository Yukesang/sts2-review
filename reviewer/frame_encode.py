#!/usr/bin/env python3
"""frame_encode: 从重建状态构建 SpireNet OBS frame（二进制）。

支持 N_TABLES=32（16 基础表 + 16 空 trailer）。trailer 即引擎计算量
（FORECAST/CALC/STRUCT_REF/PUB_V2/CALC5/CALC6），对局外决策基本为空，先全置空近似。
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from . import config  # noqa: F401  # 把 vendored server 加进 sys.path
from spire.schema import (
    HEADER_LEN, GLOBAL_LEN, N_TABLES, DIR_STRIDE, WORD, DATA_OFFSET, N_COLS,
    H, FRAME_MAGIC, MsgType, Result,
    FORECAST_TABLE, FORECAST_N_COLS, CALC_TABLES, CALC_N_COLS,
    STRUCT_REF_TABLE, STRUCT_REF_N_COLS, PUB_V2_TABLES, PUB_V2_N_COLS,
    CALC5_TABLES, CALC5_N_COLS, CALC6_TABLES, CALC6_N_COLS,
)

# 16 个 trailer 的 (table_id, n_cols)，顺序与 parse_frame 一致（N_TABLES=32）
_TRAILER_SPEC = (
    [(FORECAST_TABLE, FORECAST_N_COLS)]
    + list(zip(CALC_TABLES, CALC_N_COLS))
    + [(STRUCT_REF_TABLE, STRUCT_REF_N_COLS)]
    + list(zip(PUB_V2_TABLES, PUB_V2_N_COLS))
    + list(zip(CALC5_TABLES, CALC5_N_COLS))
    + list(zip(CALC6_TABLES, CALC6_N_COLS))
)


def _build_tables(gvals, base_tables, trailers):
    """返回 (words, total_bytes)。trailers: 每个 (table_id, n_cols, rows_or_None)。"""
    gvals = [int(x) for x in gvals]
    if len(gvals) < GLOBAL_LEN:
        gvals += [0] * (GLOBAL_LEN - len(gvals))
    gvals = gvals[:GLOBAL_LEN]

    base_rows = [0 if t is None else len(t) for t in base_tables]
    n_actions = base_rows[15]
    n_tab = N_TABLES + len(trailers)

    # 基础目录
    dir_words = []
    off = DATA_OFFSET
    for i in range(N_TABLES):
        nc = N_COLS[i]
        dir_words.extend([i, base_rows[i], nc, off, 0])
        off += base_rows[i] * nc * WORD

    # trailer 链
    trail_dir = []
    trail_data = []
    for tid, nc, rows in trailers:
        n = 0 if rows is None else len(rows)
        entry_off = off
        data_off = entry_off + DIR_STRIDE * WORD
        trail_dir.extend([tid, n, nc, data_off, 0])
        if rows is not None:
            for r in rows:
                trail_data.extend(int(x) for x in r)
        off = data_off + n * nc * WORD
    total_bytes = off

    header = [0] * HEADER_LEN
    header[H.MAGIC] = FRAME_MAGIC
    header[H.SCHEMA_VERSION] = 1
    header[H.MSG_TYPE] = int(MsgType.OBS)
    header[H.VOCAB_HASH] = 0
    header[H.CATALOG_HASH] = 0
    header[H.FRAME_BYTES] = total_bytes
    header[H.N_TABLES] = n_tab
    header[H.GLOBAL_LEN] = GLOBAL_LEN
    header[H.N_ACTIONS] = n_actions

    words = list(header) + gvals + dir_words
    for t in base_tables:
        if t is not None:
            for r in t:
                words.extend(int(x) for x in r)
    words += trail_dir + trail_data
    return words, total_bytes


def _s32(x: int) -> int:
    """uint32 → 有符号 int32（vocab_hash/catalog_hash 等需要）。"""
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x >= 0x80000000 else x


def build_frame(gvals, tables, *, vocab_hash, catalog_hash, episode_id=0, step_id=0,
                empty_trailers=True, dir_hashes=None):
    """tables: 16 个基础表（None=空）。empty_trailers=True 时补 16 个空 trailer（N_TABLES=32）。"""
    trailers = [(*spec, None) for spec in _TRAILER_SPEC] if empty_trailers else []
    words, total = _build_tables(gvals, tables, trailers)
    words[H.VOCAB_HASH] = _s32(int(vocab_hash))
    words[H.CATALOG_HASH] = _s32(int(catalog_hash))
    words[H.EPISODE_ID] = int(episode_id)
    words[H.STEP_ID] = int(step_id)
    return struct.pack(f"<{len(words)}i", *words)
