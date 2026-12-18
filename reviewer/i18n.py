"""命令行消息的双语输出。

默认同时显示中文和英文：单行消息用 " / " 连接，多行消息上下排列。
"""
from __future__ import annotations


def t(zh: str, en: str) -> str:
    if "\n" in zh or "\n" in en:
        return f"{zh}\n{en}"
    if zh[:1].isspace() or en[:1].isspace():
        lead = zh[: len(zh) - len(zh.lstrip())] or en[: len(en) - len(en.lstrip())]
        return f"{lead}{zh.lstrip()} / {en.lstrip()}"
    return f"{zh} / {en}"
