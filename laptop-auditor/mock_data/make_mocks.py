#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_mocks.py - builds fake-but-realistic 'raw' command outputs so the audit
logic can be tested without a real laptop (and in GitHub Actions).

Scenarios:
  genuine_new       original new Dell, everything healthy
  used_ok           honest used laptop, normal wear
  repaired_fraud    board swapped, battery dead, old SSD sold as new, weak charger
  desktop_ok          assembled white-box desktop, SSD + HDD, BIOS placeholders (normal there)
  desktop_fraud       desktop sold as new: worn SSD, dying HDD, overheating, PSU smell
  desktop_no_battery  almost no data at all (must not crash)

Run:  python3 mock_data/make_mocks.py     -> writes mock_data/<scenario>/raw.json + manual.json
"""
import copy
import datetime
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def make_edid(vendor="BOE", year=2022, week=14, name="NE140FHM-N61"):
    """Build a valid 128-byte EDID block as hex."""
    b = bytearray(128)
    b[0:8] = bytes.fromhex("00ffffffffffff00")
    letters = [ord(c) - 64 for c in vendor]
    mid = (letters[0] << 10) | (letters[1] << 5) | letters[2]
    b[8], b[9] = mid >> 8, mid & 0xFF
    b[16], b[17] = week, year - 1990
    b[18], b[19] = 1, 4
    timing = bytearray(18)          # detailed timing descriptor = native 1920x1080
    timing[0], timing[1] = 0x14, 0x37
    timing[2], timing[4] = 0x80, 0x70
    timing[5], timing[7] = 0x38, 0x40
    b[54:72] = timing
    desc = bytearray(18)
    desc[3] = 0xFC
    desc[5:18] = (name + "\n").ljust(13).encode()[:13]
    b[72:90] = desc
    b[127] = (256 - sum(b[:127]) % 256) % 256
    return bytes(b).hex()


def dmi_system(manu, prod, serial, uuid="4c4c4544-0058-4b10-8033-b7c04f335132"):
    return ("# dmidecode 3.5\nHandle 0x0001, DMI type 1, 27 bytes\nSystem Information\n"
            "\tManufacturer: %s\n\tProduct Name: %s\n\tVersion: Not Specified\n\tSerial Number: %s\n"
            "\tUUID: %s\n\tWake-up Type: Power Switch\n\tSKU Number: 09E7\n\tFamily: Latitude\n"
            % (manu, prod, serial, uuid))


def dmi_bios(vendor, version, date):
    return ("Handle 0x0000, DMI type 0, 26 bytes\nBIOS Information\n\tVendor: %s\n\tVersion: %s\n"
            "\tRelease Date: %s\n\tROM Size: 32 MB\n" % (vendor, version, date))


def dmi_board(manu, prod, serial):
    return ("Handle 0x0002, DMI type 2, 15 bytes\nBase Board Information\n\tManufacturer: %s\n"
            "\tProduct Name: %s\n\tVersion: A00\n\tSerial Number: %s\n" % (manu, prod, serial))


def dmi_memory(sticks):
    out = "Handle 0x0010, DMI type 16, 23 bytes\nPhysical Memory Array\n\tMaximum Capacity: 64 GB\n\n"
    for i, (size, typ, speed, manu, serial, part) in enumerate(sticks):
        out += ("Handle 0x00%02x, DMI type 17, 40 bytes\nMemory Device\n\tSize: %s\n\tLocator: DIMM%d\n"
                "\tType: %s\n\tSpeed: %s\n\tManufacturer: %s\n\tSerial Number: %s\n\tPart Number: %s\n\n"
                % (0x20 + i, size, i, typ, speed, manu, serial, part))
    return out


def chassis(kind, serial="7XK3PQ3"):
    return ("Handle 0x0003, DMI type 3, 22 bytes\nChassis Information\n\tManufacturer: Dell Inc.\n\tType: %s\n"
            "\tSerial Number: %s\n" % (kind, serial))


def sata_smart(model, hours, cycles, realloc=0, pending=0, serial="WD-WX12A34567"):
    return ("Device Model:     %s\nSerial Number:    %s\nRotation Rate:    7200 rpm\n"
            "ID# ATTRIBUTE_NAME          FLAG     VALUE WORST THRESH TYPE      UPDATED  WHEN_FAILED RAW_VALUE\n"
            "  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       %d\n"
            "  9 Power_On_Hours          0x0032   090   090   000    Old_age   Always       -       %d\n"
            " 12 Power_Cycle_Count       0x0032   099   099   000    Old_age   Always       -       %d\n"
            "197 Current_Pending_Sector  0x0032   100   100   000    Old_age   Always       -       %d\n"
            % (model, serial, realloc, hours, cycles, pending))


def lscpu(model="11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz", cores=4, threads=8, maxmhz="4400.0000", l3="8 MiB (1 instance)"):
    return ("Architecture:                       x86_64\nCPU(s):                             %d\n"
            "Model name:                         %s\nThread(s) per core:                 2\n"
            "Core(s) per socket:                 %d\nSocket(s):                          1\n"
            "CPU max MHz:                        %s\nL2 cache:                           5 MiB (4 instances)\n"
            "L3 cache:                           %s\n" % (threads, model, cores, maxmhz, l3))


def nvme_smart(hours, cycles, pct, unsafe, tb, media=0, model="SK hynix PC711 NVMe 512GB", serial="NJ0AN12345678",
               spare=100):
    return ("smartctl 7.4 2023-08-01 r5530 [x86_64-linux-6.8.0] (local build)\n"
            "=== START OF INFORMATION SECTION ===\nModel Number:                       %s\n"
            "Serial Number:                      %s\nFirmware Version:                   41001B0\n"
            "NVMe Version:                       1.3\n\n=== START OF SMART DATA SECTION ===\n"
            "SMART overall-health self-assessment test result: PASSED\n\nSMART/Health Information (NVMe Log 0x02)\n"
            "Critical Warning:                   0x00\nTemperature:                        38 Celsius\n"
            "Available Spare:                    %d%%\nAvailable Spare Threshold:          10%%\n"
            "Percentage Used:                    %d%%\n"
            "Data Units Read:                    1,234,567 [632 GB]\nData Units Written:                 %d [%s TB]\n"
            "Power Cycles:                       %d\nPower On Hours:                     {hours:,}\n"
            "Unsafe Shutdowns:                   %d\nMedia and Data Integrity Errors:    %d\n"
            % (model, serial, spare, pct, int(tb * 1e12 / 512000), tb, cycles, unsafe, media)).replace("{hours:,}", "{:,}".format(hours))


def upower(health_full, design, cycles, serial="3841", model="DELL 7FRMT", vendor="SMP"):
    return ("Device: /org/freedesktop/UPower/devices/line_power_AC\n  native-path:          AC\n  online:               yes\n\n"
            "Device: /org/freedesktop/UPower/devices/battery_BAT0\n  native-path:          BAT0\n  vendor:               %s\n"
            "  model:                %s\n  serial:               %s\n  state:                charging\n"
            "  energy:               30 Wh\n  energy-full:          %.1f Wh\n  energy-full-design:   %.1f Wh\n"
            "  charge-cycles:        %d\n  capacity:             %.1f%%\n  technology:           lithium-ion\n"
            % (vendor, model, serial, health_full, design, cycles, health_full / design * 100))


def sensors(temp, fan=2500):
    return ("coretemp-isa-0000\nAdapter: ISA adapter\nPackage id 0:  +%.1f°C  (high = +100.0°C, crit = +100.0°C)\n"
            "Core 0:        +%.1f°C  (high = +100.0°C, crit = +100.0°C)\nCore 1:        +%.1f°C  (high = +100.0°C, crit = +100.0°C)\n\n"
            "dell_smm-virtual-0\nAdapter: Virtual device\nfan1:        %d RPM\n" % (temp, temp - 2, temp - 3, fan))


BASE = {
    "collected_at": "2026-12-12T10:00:00",
    "dmi_system": dmi_system("Dell Inc.", "Latitude 5420", "7XK3PQ3"),
    "dmi_bios": dmi_bios("Dell Inc.", "1.24.0", "03/14/2024"),
    "dmi_board": dmi_board("Dell Inc.", "0K3CM7", ".7XK3PQ3.CNFCW0034A0123."),
    "dmi_chassis": chassis("Notebook"),
    "extra_smart": [],
    "dmi_memory": dmi_memory([("8 GB", "DDR4", "3200 MT/s", "Samsung", "A1B2C3D4", "M471A1K43DB1-CWE"),
                              ("8 GB", "DDR4", "3200 MT/s", "Samsung", "A1B2C3D5", "M471A1K43DB1-CWE")]),
    "lscpu": lscpu(),
    "cpuinfo_model": "model name\t: 11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz",
    "meminfo_kb": 15700000,
    "lspci_vga": "00:02.0 VGA compatible controller [0300]: Intel Corporation TigerLake-LP GT2 [Iris Xe Graphics] [8086:9a49] (rev 01)",
    "glxinfo": "OpenGL vendor string: Intel\nOpenGL renderer string: Mesa Intel(R) Xe Graphics (TGL GT2)",
    "disk_dev": "/dev/nvme0n1",
    "smart": nvme_smart(12, 20, 0, 3, 1.2),
    "nvme_smart": "",
    "lsblk": "nvme0n1 SK_hynix_PC711 NJ0AN12345678 476.9G 0",
    "upower": upower(50.5, 53.0, 8),
    "battery_uevent": "",
    "ac_uevent": "POWER_SUPPLY_NAME=AC\nPOWER_SUPPLY_ONLINE=1\n",
    "edid_hex": {"card0-eDP-1": make_edid("BOE", 2023, 40, "NE140FHM-N61")},
    "xrandr": "eDP-1 connected primary 1920x1080+0+0",
    "lsusb": "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub",
    "lsusb_t": "/:  Bus 02.Port 1: Dev 1, Class=root_hub, Driver=xhci_hcd/4p, 10000M\n/:  Bus 01.Port 1: Dev 1, Class=root_hub, Driver=xhci_hcd/12p, 480M\n",
    "lspci_all": "00:14.0 USB controller [0c03]: Intel Corporation Tiger Lake-LP USB 3.2 Gen 2x1 xHCI Host Controller\n"
                 "00:14.3 Network controller [0280]: Intel Corporation Wi-Fi 6 AX201 [8086:a0f0] (rev 20)\n",
    "rfkill": "0: phy0: Wireless LAN\n\tSoft blocked: no\n\tHard blocked: no\n",
    "wifi_mbps": 85.3,
    "msdm_key": "NPPR9-FWDCX-D2C8J-H872K-2YT43",
    "os_install_epoch": int(datetime.datetime(2024, 4, 2).timestamp()),
    "disk_read_mbps": 2400.0,
    "ramtest": "Loop 1/1:\n  Stuck Address       : ok\n  Random Value        : ok\nDone.\n",
    "sensors_before": sensors(41),
    "mhz_before": 800.0,
    "selftest": "Num  Test_Description  Status                  Remaining  LifeTime(hours)\n# 1  Short offline      Completed without error       00%       12         -\n",
    "efi": True,
    "secureboot": "SecureBoot enabled",
    "tpm": True,
    "os_profiles": 0,                      # sealed new laptop: Windows set-up never completed
    "os_profile_epoch": None,
    "os_minidumps": 0,
    "stress_secs": 90,
    "sensors_after": sensors(78),
    "mhz_after": 3600.0,
}

MANUAL_CLEAN = {"answers": {"q%d" % i: False for i in range(1, 8)}, "claimed_condition": "new",
                "claimed_year": 2024, "asking_price": 150000, "base_price": 145000,
                "charger_watt": 65, "required_watt": 65, "sticker_serial": "7XK3PQ3"}


def build(scenario):
    """Return (raw, manual) for a scenario name."""
    raw, manual = copy.deepcopy(BASE), copy.deepcopy(MANUAL_CLEAN)
    if scenario == "genuine_new":
        pass
    elif scenario == "used_ok":
        raw["smart"] = nvme_smart(1800, 540, 6, 22, 18.5)
        raw["upower"] = upower(44.0, 53.0, 190)
        raw["os_install_epoch"] = int(datetime.datetime(2025, 9, 1).timestamp())
        raw["dmi_bios"] = dmi_bios("Dell Inc.", "1.20.0", "05/10/2023")
        raw["sensors_after"] = sensors(84)
        manual.update({"claimed_condition": "used", "claimed_year": 2023, "asking_price": 95000, "base_price": 110000})
        manual["answers"]["q1"] = True
    elif scenario == "repaired_fraud":
        raw["dmi_system"] = dmi_system("To Be Filled By O.E.M.", "Latitude 5420", "To be filled by O.E.M.", "00000000-0000-0000-0000-000000000000")
        raw["dmi_board"] = dmi_board("Default string", "Default string", "Default string")
        raw["dmi_bios"] = dmi_bios("American Megatrends", "5.12", "11/02/2019")
        raw["smart"] = nvme_smart(4120, 612, 41, 233, 88.0)
        raw["upower"] = upower(33.0, 53.0, 612)
        raw["edid_hex"] = {"card0-eDP-1": make_edid("XYZ", 2025, 9, "GENERIC LCD")}
        raw["sensors_after"] = sensors(97, fan=0)
        raw["mhz_after"] = 1500.0
        raw["msdm_key"] = ""
        raw["os_install_epoch"] = int(datetime.datetime(2026, 12, 10).timestamp())
        raw["glxinfo"] = "OpenGL vendor string: NVIDIA Corporation\nOpenGL renderer string: NVIDIA GeForce MX450/PCIe/SSE2"
        raw["ramtest"] = "Loop 1/1:\n  Random Value        : FAILURE: 0x5a != 0x5b at offset 0x1234\n"
        raw["smart"] = nvme_smart(4120, 612, 41, 233, 88.0, spare=8)
        raw["selftest"] = "# 1  Short offline      Completed: read failure       90%      4120         123456\n"
        raw["tpm"] = False
        raw["os_profiles"], raw["os_minidumps"] = 2, 7
        raw["upower"] = raw["upower"].replace("state:                charging", "state:                discharging")
        raw["dmi_chassis"] = chassis("Notebook", "ZZ99999")
        raw["dmi_memory"] = dmi_memory([("8 GB", "DDR4", "3200 MT/s", "Samsung", "A1", "M471A1K43DB1-CWE"),
                                        ("4 GB", "DDR4", "2400 MT/s", "Unknown", "00000000", "Unknown")])
        raw["meminfo_kb"] = 8000000
        manual.update({"claimed_condition": "new", "claimed_year": 2024, "asking_price": 160000, "base_price": 145000,
                       "charger_watt": 45, "required_watt": 65, "sticker_serial": "7XK3PQ3"})
        for q in ("q1", "q3", "q4", "q7"):
            manual["answers"][q] = True
    elif scenario in ("desktop_ok", "desktop_fraud"):
        # white-box (assembled) desktop: BIOS placeholders are NORMAL here
        raw["dmi_chassis"] = chassis("Desktop")
        raw["dmi_system"] = dmi_system("To Be Filled By O.E.M.", "To Be Filled By O.E.M.", "To Be Filled By O.E.M.",
                                       "03000200-0400-0500-0006-000700080009")
        raw["dmi_board"] = dmi_board("ASUSTeK COMPUTER INC.", "PRIME B450M-A", "190512345678")
        raw["dmi_bios"] = dmi_bios("American Megatrends Inc.", "4602", "02/10/2021")
        raw["lscpu"] = lscpu("AMD Ryzen 5 3600 6-Core Processor", cores=6, threads=12, maxmhz="4208.0000",
                             l3="32 MiB (2 instances)")
        raw["cpuinfo_model"] = "model name\t: AMD Ryzen 5 3600 6-Core Processor"
        raw["lspci_vga"] = "0a:00.0 VGA compatible controller [0300]: NVIDIA Corporation TU117 [GeForce GTX 1650] [10de:1f82]"
        raw["glxinfo"] = "OpenGL vendor string: NVIDIA Corporation\nOpenGL renderer string: NVIDIA GeForce GTX 1650/PCIe/SSE2"
        raw["upower"], raw["battery_uevent"], raw["ac_uevent"] = "", "", ""
        raw["secureboot"], raw["tpm"] = "SecureBoot disabled", False
        raw["os_profiles"], raw["os_minidumps"] = 1, 0
        raw["edid_hex"] = {}
        raw["smart"] = nvme_smart(2100, 410, 8, 30, 25.0, model="WD Blue SN550 500GB")
        raw["extra_smart"] = [{"dev": "/dev/sda", "smart": sata_smart("WDC WD10EZEX-08WN4A0", 9000, 1200), "nvme": ""}]
        raw["msdm_key"] = ""
        raw["os_install_epoch"] = int(datetime.datetime(2025, 3, 5).timestamp())
        raw["sensors_after"] = sensors(72, fan=1400)
        manual = {"mode": "desktop", "answers": {"q%d" % i: False for i in range(1, 8)}, "claimed_condition": "used",
                  "claimed_year": 2021, "asking_price": 60000, "base_price": 65000}
        if scenario == "desktop_fraud":
            manual.update(claimed_condition="new", claimed_year=2024, asking_price=90000, base_price=85000)
            raw["sensors_after"] = sensors(96, fan=0)
            raw["mhz_after"] = 1300.0
            raw["extra_smart"] = [{"dev": "/dev/sda", "smart": sata_smart("WDC WD10EZEX-08WN4A0", 31000, 4000, 160, 8),
                                   "nvme": ""}]
            manual["answers"]["q3"] = True
    elif scenario == "desktop_no_battery":
        raw["dmi_chassis"] = chassis("Other")
        raw["upower"], raw["battery_uevent"], raw["ac_uevent"] = "", "", ""
        raw["edid_hex"] = {}
        for k in ("selftest", "secureboot"):
            raw[k] = ""
        for k in ("efi", "tpm", "os_profiles", "os_profile_epoch", "os_minidumps"):
            raw.pop(k, None)
        raw["smart"], raw["nvme_smart"] = "", ""
        raw["sensors_after"], raw["sensors_before"] = "", ""
        raw["msdm_key"] = ""
        raw["os_install_epoch"] = None
        for k in ("disk_read_mbps", "ramtest", "mhz_after"):
            raw[k] = None if k != "ramtest" else ""
        manual = {}
    else:
        raise ValueError("unknown scenario " + scenario)
    return raw, manual


SCENARIOS = ["genuine_new", "used_ok", "repaired_fraud", "desktop_ok", "desktop_fraud", "desktop_no_battery"]


def write_all():
    for name in SCENARIOS:
        raw, manual = build(name)
        d = os.path.join(HERE, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "raw.json"), "w", encoding="utf-8") as fh:
            json.dump(raw, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(d, "manual.json"), "w", encoding="utf-8") as fh:
            json.dump(manual, fh, ensure_ascii=False, indent=1)
        print("wrote", d)


if __name__ == "__main__":
    write_all()
