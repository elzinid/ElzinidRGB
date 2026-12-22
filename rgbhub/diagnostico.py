"""Relatório de aparelhos que a pessoa copia e manda para quem dá suporte.

Só modelos e códigos USB: sem nome de usuário, números de série ou arquivos.
"""
import os
import winreg

import hid
from serial.tools.list_ports import comports

from . import keyboard
from .teclados import MODELOS


def _placa():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
            return " ".join(str(winreg.QueryValueEx(k, n)[0]) for n in ("BaseBoardManufacturer", "BaseBoardProduct"))
    except OSError:
        return "?"


def montar(devices, erro="", fitas=0):
    pawn = os.path.isdir(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "PawnIO"))
    l = ["ElzinidRGB - relatório de aparelhos", f"Placa-mãe: {_placa()}",
         f"Driver PawnIO: {'sim' if pawn else 'não'}", "", "LUZES QUE O OPENRGB ACHOU"]
    if erro:
        l.append(f"  erro: {erro}")
    for d in devices:
        l.append(f"  {d.name} [{d.type.name}]")
        l += [f"    zona {z.name}: {len(z.leds)} LEDs, {z.type.name}" for z in d.zones]
        l.append("    modos: " + ", ".join(m.name for m in d.modes))
    if not devices and not erro:
        l.append("  nenhuma")
    l += ["", "TECLADOS DA FAMÍLIA AKKO"]
    kb = keyboard._candidatos()
    l += [f"  3151:{pid:04X} id {i}: {MODELOS.get(i, 'modelo ainda não incluído')}" for _, pid, i in kb] or ["  nenhum"]
    l += ["", f"FITAS BLUETOOTH ADICIONADAS: {fitas}", "", "APARELHOS USB"]
    usb = {}
    for d in hid.enumerate():
        if d["vendor_id"]:
            nome = " ".join(x for x in (d["manufacturer_string"], d["product_string"]) if x)
            chave = (d["vendor_id"], d["product_id"])
            usb[chave] = max(usb.get(chave, ""), nome, key=len)
    l += [f"  {v:04X}:{p:04X} {n}" for (v, p), n in sorted(usb.items())]
    l += [f"  {c.vid:04X}:{c.pid:04X} porta serial" for c in comports() if c.vid]
    return "\n".join(l)
