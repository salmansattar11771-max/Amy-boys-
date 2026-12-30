#!/usr/bin/env python3
"""python3 ventoy_memtest.py <memtest.iso> <Ventoy USB folder>   copies the ISO and adds a menu name."""
import json, os, shutil, sys

ALIAS = "RAM TEST (pre-OS memtest)"


def install(iso, usb):
    if not os.path.isfile(iso) or not iso.lower().endswith((".iso", ".img", ".efi")):
        raise ValueError("ISO file nahi mili")
    if not os.path.isdir(usb):
        raise ValueError("USB folder nahi mila")
    cfg_path = os.path.join(usb, "ventoy", "ventoy.json")
    cfg = {}
    if os.path.exists(cfg_path):
        with open(cfg_path, encoding="utf-8-sig") as fh:
            cfg = json.load(fh)          # broken JSON raises: never overwrite the user's config
    name = os.path.basename(iso)
    dest = os.path.join(usb, name)
    if not os.path.exists(dest):
        if shutil.disk_usage(usb).free < os.path.getsize(iso):
            raise ValueError("USB me jagah nahi")
        shutil.copyfile(iso, dest)
    menu = [m for m in cfg.get("menu_alias", []) if m.get("image") != "/" + name]
    cfg["menu_alias"] = menu + [{"image": "/" + name, "alias": ALIAS}]
    os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)
    return cfg_path


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        print("Ho gaya: %s" % install(sys.argv[1], sys.argv[2]))
    except (ValueError, OSError) as exc:
        sys.exit("Nahi hua: %s" % exc)
